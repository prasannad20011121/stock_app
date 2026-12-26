"""Keeps live prices for the stocks being looked at, when the user has added an Upstox key."""
import logging
import threading
import time

from .. import config, db
from ..providers import upstox
from . import alerts

log = logging.getLogger("live")
EVERY = 5  # seconds
KEEP = 60  # a stock stays live this long after a page last asked for it

_lock = threading.Lock()
_prices: dict[str, dict] = {}
_wanted: dict[str, float] = {}
state = {"error": None, "ok_at": None}


def enabled() -> bool:
    return bool(config.UPSTOX_TOKEN)


def get(symbols: list[str]) -> dict:
    now = time.monotonic()
    with _lock:
        for s in symbols:
            _wanted[s] = now
        fresh = {s: {"price": p["price"], "change_pct": p["change_pct"]} for s in symbols
                 if (p := _prices.get(s)) and now - p["at"] < 30}
    return {"enabled": enabled(), "market_open": config.market_is_open(), "error": state["error"], "prices": fresh}


def poll() -> None:
    """One round of live prices."""
    cutoff = time.monotonic() - KEEP
    with _lock:
        for s in [s for s, at in _wanted.items() if at < cutoff]:
            del _wanted[s]
        wanted = set(_wanted)
    with db.session() as con:
        wanted |= {r[0] for r in con.execute("SELECT symbol FROM watchlist")}
        wanted |= {r[0] for r in con.execute("SELECT DISTINCT symbol FROM alerts WHERE enabled=1 AND symbol IS NOT NULL")}
        if not wanted:
            return
        marks = ",".join("?" * len(wanted))
        isins = {r[0]: r[1] for r in con.execute(f"SELECT symbol, isin FROM stocks WHERE symbol IN ({marks})", list(wanted))}
    found = upstox.prices(isins)
    now = time.monotonic()
    with _lock:
        for s, p in found.items():
            _prices[s] = {**p, "at": now}
    alerts.check_prices({s: p["price"] for s, p in found.items()})


def loop(stop: threading.Event) -> None:
    saved = 0.0
    while not stop.is_set():
        pause = EVERY
        if enabled() and config.market_is_open():
            try:
                poll()
                state.update(error=None, ok_at=config.now_ist().isoformat())
                if time.monotonic() - saved > 60:
                    with db.session() as con:
                        db.mark_source(con, "live")
                    saved = time.monotonic()
            except Exception as e:
                state["error"] = str(e) if isinstance(e, upstox.BadToken) else "Live prices are not reachable right now"
                log.warning("live prices: %r", e)
                with db.session() as con:
                    db.mark_source(con, "live", error=state["error"])
                pause = 600 if isinstance(e, upstox.BadToken) else 30
        stop.wait(pause)
