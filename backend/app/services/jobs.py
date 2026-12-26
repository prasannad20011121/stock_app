"""The background update: runs at start-up, every evening, and when the user presses Update now."""
import logging
import threading
import time
from datetime import date, datetime, timedelta

from .. import config, db
from ..providers import yahoo
from . import alerts, ingest, publish, scoring

log = logging.getLogger("jobs")
_busy = threading.Lock()
RETRY = 15 * 60  # seconds between tries while waiting for today's file


def update() -> bool:
    """Bring everything up to date. Returns False if an update is already running."""
    if not _busy.acquire(blocking=False):
        return False
    ingest.progress.update(running=True, error=None)
    try:
        with db.session() as con:
            read = db.get_setting(con, "universe_at")
        if not read or (config.now_ist().date() - date.fromisoformat(read)).days >= 7:
            ingest.refresh_universe()
        with db.session() as con:
            missing = ingest.due(con, "history", None)
        ingest.refresh_indices()
        ingest.load_history(missing)
        new_days = ingest.catch_up_daily()
        with db.session() as con:
            stale = ingest.due(con, "financials", 7)
            never = db.value(con, "SELECT COUNT(*) FROM snapshots") == 0
        if stale and not never:
            _score(new_days)  # show new prices first; company results take a few minutes
            new_days = 0
        ingest.load_financials(stale)
        ingest.check_splits()
        _score(new_days)
        ingest.step("")
    except Exception as e:
        log.exception("update failed")
        text = str(e) if isinstance(e, yahoo.RateLimited) else f"The update stopped: {type(e).__name__}. It will try again."
        ingest.progress["error"] = text
        with db.session() as con:
            db.mark_source(con, "daily" if "nse" in repr(e).lower() else "history", error=text)
    finally:
        ingest.progress["running"] = False
        _busy.release()
    return True


def _score(new_days: int) -> None:
    ingest.step("Working out scores")
    scoring.recompute()
    if new_days:
        alerts.check_indications()
        with db.session() as con:
            closes = {m["symbol"]: m["price"] for m in scoring.snapshots(con) if m["price"]}
        alerts.check_prices(closes)


def start_update() -> bool:
    if _busy.locked():
        return False
    threading.Thread(target=update, name="update", daemon=True).start()
    return True


def behind() -> bool:
    """True when a newer daily file should exist, or something was never loaded."""
    now = config.now_ist()
    with db.session() as con:
        last = db.get_setting(con, "nse_last")
        if not last or not db.value(con, "SELECT COUNT(*) FROM snapshots"):
            return True
        seen = max(last, db.get_setting(con, "nse_checked", last))
        old = ingest.due(con, "financials", 7)
    expected = now.date() if now.time() >= config.NSE_READY else now.date() - timedelta(days=1)
    while expected.weekday() >= 5:
        expected -= timedelta(days=1)
    return seen < expected.isoformat() or len(old) > 25


def loop(stop: threading.Event) -> None:
    tried = uploaded = -RETRY
    while not stop.is_set():
        if not _busy.locked() and time.monotonic() - tried >= RETRY and behind():
            tried = time.monotonic()
            update()
        if not _busy.locked() and time.monotonic() - uploaded >= RETRY and publish.needed():
            uploaded = time.monotonic()
            publish.publish()
        stop.wait(30)
