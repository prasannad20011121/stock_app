"""The background update: runs at start-up, every evening, and when the user presses Update now."""
import logging
import threading
import time
from datetime import date, datetime, timedelta

from .. import config, db
from ..providers import yahoo
from . import alerts, backup, ingest, portfolio, publish, scoring, track

log = logging.getLogger("jobs")
_busy = threading.Lock()
_looked = {"at": float("-inf")}  # when the daily file was last asked for
_studied = {"at": float("-inf")}  # when the test on past weeks was last tried
_reports = {"at": float("-inf")}  # when NSE's daily reports were last asked for
SAVE_EVERY = 5 * 60  # seconds between looks for changes to back up
RETRY = 15 * 60  # seconds between tries while waiting for today's file


def update() -> bool:
    """Bring everything up to date. Returns False if an update is already running."""
    if not _busy.acquire(blocking=False):
        return False
    ingest.progress.update(running=True, error=None)
    try:
        with db.session() as con:
            read, everything = db.get_setting(con, "universe_at"), db.get_setting(con, "universe_all")
        if not read or everything != config.ALL_STOCKS or (config.now_ist().date() - date.fromisoformat(read)).days >= 7:
            ingest.refresh_universe()
        with db.session() as con:
            missing = ingest.due(con, "history", None, core=True)
        ingest.refresh_indices()
        ingest.load_history(missing)
        new_days = ingest.catch_up_daily()
        _looked["at"] = _reports["at"] = time.monotonic()
        ingest.read_reports()
        with db.session() as con:
            portfolio.credit(con)
        with db.session() as con:
            stale = ingest.due(con, "financials", 7, core=True)
            never = db.value(con, "SELECT COUNT(*) FROM snapshots") == 0
        if stale and not never:
            _score(new_days)  # show new prices first; company results take a few minutes
            new_days = 0
        ingest.load_financials(stale)
        ingest.check_splits()
        _score(new_days)
        _smaller_companies()
        _past_indications()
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


SHOW_EVERY = 300  # smaller companies appear in the app in groups of this many


def _smaller_companies() -> None:
    """Load the stocks outside the Nifty 500, which takes a while the first time. The evening update goes first:
    this stops when a new daily file is due, and carries on afterwards from where it was."""
    while True:
        with db.session() as con:
            need = ingest.rest_due(con)
        if not need:
            break
        prices = set(need) != {"business"}  # finding similar companies does not change any score
        done = ingest.load_rest(need, lambda n: (prices and n % SHOW_EVERY == 0) or (n % 10 == 0 and _prices_first()))
        with db.session() as con:
            db.mark_source(con, "history")
            db.mark_source(con, "financials")
            left = ingest.rest_due(con)
        if prices:
            ingest.check_splits()
            ingest.step("Working out scores")
            scoring.recompute(fill=not left)
        if _prices_first() or not done:
            return


def _past_indications() -> None:
    """Test the rules on past weeks, about once a month. It takes a few minutes, and a problem here is not worth
    stopping the update for."""
    with db.session() as con:
        if ingest.rest_due(con) or not track.due(con):
            return
    _studied["at"] = time.monotonic()
    ingest.step(track.STEP)
    try:
        track.study(lambda done, total: ingest.progress.update(done=done, total=total))
    except Exception:
        log.exception("the test on past weeks failed")


def _prices_first() -> bool:
    """True when it is time to ask NSE for a new daily file again."""
    return time.monotonic() - _looked["at"] >= RETRY and prices_behind()


def _score(new_days: int) -> None:
    ingest.step("Working out scores")
    scoring.recompute()
    if new_days:
        alerts.check_indications()
        with db.session() as con:
            closes = {m["symbol"]: m["price"] for m in scoring.snapshots(con) if m["price"]}
            portfolio.save_day(con)
        alerts.check_prices(closes)


def start_update() -> bool:
    if _busy.locked():
        return False
    threading.Thread(target=update, name="update", daemon=True).start()
    return True


def prices_behind() -> bool:
    """True when a newer daily file should exist."""
    now = config.now_ist()
    with db.session() as con:
        last = db.get_setting(con, "nse_last")
        if not last:
            return True
        seen = max(last, db.get_setting(con, "nse_checked", last))
    expected = now.date() if now.time() >= config.NSE_READY else now.date() - timedelta(days=1)
    while expected.weekday() >= 5:
        expected -= timedelta(days=1)
    return seen < expected.isoformat()


def behind() -> bool:
    """True when there is anything to load."""
    if prices_behind():
        return True
    with db.session() as con:
        if db.get_setting(con, "formula") != scoring.FORMULA:  # a new version of the app: work out every score again
            return True
        if not db.value(con, "SELECT COUNT(*) FROM snapshots") or db.get_setting(con, "universe_all", False) != config.ALL_STOCKS:
            return True
        if ingest.reports_due(con) and time.monotonic() - _reports["at"] >= 3600:
            return True
        if track.due(con) and time.monotonic() - _studied["at"] >= 6 * 3600:
            return True
        return len(ingest.due(con, "financials", 7, core=True)) > 25 or bool(ingest.rest_due(con))


def loop(stop: threading.Event) -> None:
    try:
        with db.session() as con:
            track.keep(con)
    except Exception:
        log.exception("the record could not be saved")
    tried = uploaded = -RETRY
    reminded = saved = float("-inf")
    while not stop.is_set():
        if not _busy.locked() and time.monotonic() - tried >= RETRY and behind():
            tried = time.monotonic()
            update()
        if not _busy.locked() and time.monotonic() - reminded >= RETRY:
            reminded = time.monotonic()
            try:
                alerts.check_events()
            except Exception:
                log.exception("reminders failed")
        if time.monotonic() - saved >= SAVE_EVERY:
            saved = time.monotonic()
            try:
                backup.auto()
            except Exception:
                log.exception("backup failed")
        if not _busy.locked() and time.monotonic() - uploaded >= RETRY and publish.needed():
            uploaded = time.monotonic()
            publish.publish()
        stop.wait(30)
