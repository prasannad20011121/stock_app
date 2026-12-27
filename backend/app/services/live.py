"""Prices during the day, for the stocks being looked at or followed. Kept in memory only.

With an Upstox key they are live. Without one, they come from NSE's own free server, 1 to 3 minutes behind."""
import logging
import threading
import time
from datetime import datetime

from .. import config, db
from ..providers import nse_live, upstox
from . import alerts

log = logging.getLogger("live")
EVERY = {"upstox": 5, "nse": 60}  # seconds between requests for the same stock
MOST = 30  # stocks followed at once through NSE, to keep the load on its free server small
KEEP = 75  # a stock is followed this long after a page last asked for it
RETRY_KEY = 600

_lock = threading.Lock()
_prices: dict[str, dict] = {}
_wanted: dict[str, float] = {}
_asked: dict[str, float] = {}
state = {"error": None, "holiday": None, "key_failed": None}


def source() -> str | None:
    failed = state["key_failed"]
    if config.UPSTOX_TOKEN and (failed is None or time.monotonic() - failed > RETRY_KEY):
        return "upstox"
    return "nse" if config.NSE_LIVE else None


def enabled() -> bool:
    return source() is not None


def _open_today(moment: datetime) -> bool:
    return config.market_is_open(moment) and state["holiday"] != moment.date()


def get(symbols: list[str]) -> dict:
    """What the pages show. After the market closes, today's last prices stay until the evening update brings the
    official closing prices."""
    now, clock, using = config.now_ist(), time.monotonic(), source()
    trading = _open_today(now)
    with _lock:
        for s in symbols:
            _wanted[s] = clock
        kept = {s: p for s in symbols if (p := _prices.get(s)) and p["time"][:10] == now.date().isoformat()}
    if not trading and kept:
        with db.session() as con:
            if (db.get_setting(con, "nse_last") or "") >= now.date().isoformat():
                kept = {}
    limit = 30 if using == "upstox" else 240
    shown = {s: {k: p[k] for k in ("price", "change_pct", "time")} for s, p in kept.items() if not trading or clock - p["at"] < limit}
    return {"enabled": using is not None, "source": using, "market_open": trading, "error": state["error"], "prices": shown}


def _due(using: str) -> list[str]:
    """Stocks whose turn it is: first the ones on screen, then those with alerts, then the portfolio, then the watchlist."""
    clock = time.monotonic()
    with _lock:
        for s in [s for s, at in _wanted.items() if clock - at > KEEP]:
            del _wanted[s]
        order = list(_wanted)
    with db.session() as con:
        order += [r[0] for r in con.execute("SELECT DISTINCT symbol FROM alerts WHERE enabled=1 AND symbol IS NOT NULL")]
        order += [r[0] for r in con.execute("SELECT symbol FROM holdings ORDER BY quantity*price DESC")]
        order += [r[0] for r in con.execute("SELECT symbol FROM watchlist ORDER BY added_at")]
        known = {r[0] for r in con.execute("SELECT symbol FROM stocks WHERE active=1")}
    order = [s for s in dict.fromkeys(order) if s in known]
    if using == "nse":
        order = order[:MOST]
    return [s for s in order if clock - _asked.get(s, -1e9) >= EVERY[using]]


def poll() -> int:
    """One round of prices. Returns how many stocks were asked for."""
    using = source()
    due = _due(using) if using else []
    if not due:
        return 0
    now = config.now_ist()
    for s in due:
        _asked[s] = time.monotonic()
    if using == "upstox":
        marks = ",".join("?" * len(due))
        with db.session() as con:
            isins = {r[0]: r[1] for r in con.execute(f"SELECT symbol, isin FROM stocks WHERE symbol IN ({marks})", due)}
        found = {s: {**p, "time": now.isoformat()} for s, p in upstox.prices(isins).items()}
    else:
        answers = nse_live.prices(due)
        found = {s: p for s, p in answers.items() if p["time"][:10] == now.date().isoformat()}
        # NSE answered, but nothing has traded today well after opening time: a holiday
        if answers and not found and now.time() >= config.HOLIDAY_SURE:
            state["holiday"] = now.date()
    clock = time.monotonic()
    with _lock:
        for s, p in found.items():
            _prices[s] = {**p, "at": clock}
    alerts.check_prices({s: p["price"] for s, p in found.items()})
    return len(due)


def loop(stop: threading.Event) -> None:
    saved = 0.0
    while not stop.is_set():
        pause, now = 3, config.now_ist()
        using = source()
        if using and now.weekday() < 5 and config.MARKET_OPEN <= now.time() <= config.LAST_PRICES and state["holiday"] != now.date():
            try:
                asked = poll()
                if using == "upstox" or state["key_failed"] is None:
                    state["error"] = None
                if using == "upstox":
                    state["key_failed"] = None
                if asked and time.monotonic() - saved > 60:
                    with db.session() as con:
                        db.mark_source(con, "live", note=using)
                    saved = time.monotonic()
            except upstox.BadToken as e:
                state.update(error=str(e), key_failed=time.monotonic())  # NSE takes over until the key is tried again
                log.warning("%s", e)
                with db.session() as con:
                    db.mark_source(con, "live", error=state["error"])
            except Exception as e:
                state["error"] = "Prices during the day are not reachable right now"
                log.warning("prices from %s: %r", using, e)
                with db.session() as con:
                    db.mark_source(con, "live", error=state["error"])
                pause = 60
        stop.wait(pause)
