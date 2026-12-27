"""Fills the database: stock list, price history, daily files, financials. Safe to stop and restart."""
import logging
import time
from datetime import date, datetime, timedelta

from .. import config, db
from ..analysis.industries import UNKNOWN, translate
from ..analysis.repair import apply_breaks, find_breaks
from ..providers import nse, nse_events, yahoo
from . import accounts, events

log = logging.getLogger("ingest")
GAP = 0.05  # an opening price this far from the previous close may be a split, so history is reloaded
GAP_SMALL = 0.09  # smaller companies often open 5% away on a normal day
REST_DAYS = 14  # results of smaller companies are read again after this many days
DELIVERY_DAYS = 45  # calendar days of daily files read on first setup, for delivery averages

# What the update job is doing right now, shown on the Data status page.
progress = {"running": False, "step": "", "done": 0, "total": 0, "error": None}


def step(text: str, total: int = 0) -> None:
    progress.update(step=text, done=0, total=total)
    log.info("%s%s", text, f" ({total})" if total else "")


def refresh_universe() -> None:
    """The Nifty 500 first, then every other share on NSE's main board."""
    step("Reading NSE's lists of stocks")
    core, top = nse.index_members(500), {m["symbol"] for m in nse.index_members(50)}
    stocks = {m["symbol"]: {**m, "top": int(m["symbol"] in top), "core": 1, "series": "EQ"} for m in core}
    if config.ALL_STOCKS:
        known = {m["symbol"]: m["industry"] for m in nse.index_members(750)}
        for m in nse.all_listed():
            if m["symbol"] in stocks:
                stocks[m["symbol"]]["series"] = m["series"]
            else:
                stocks[m["symbol"]] = {**m, "industry": known.get(m["symbol"], UNKNOWN), "top": 0, "core": 0}
    with db.session() as con:
        con.execute("UPDATE stocks SET active=0")
        con.executemany(
            "INSERT INTO stocks(symbol,name,industry,isin,in_nifty50,active,in_nifty500,series) VALUES(:symbol,:name,:industry,:isin,:top,1,:core,:series) "
            "ON CONFLICT(symbol) DO UPDATE SET name=excluded.name, isin=excluded.isin, in_nifty50=excluded.in_nifty50, active=1, "
            "in_nifty500=excluded.in_nifty500, series=excluded.series, "
            f"industry=CASE WHEN excluded.industry='{UNKNOWN}' THEN stocks.industry ELSE excluded.industry END", list(stocks.values()))
        db.set_setting(con, "universe_at", config.now_ist().date().isoformat())
        db.set_setting(con, "universe_all", config.ALL_STOCKS)


def active_symbols(con, core: bool | None = None) -> list[str]:
    """core=True gives only the Nifty 500, core=False only the rest."""
    where = "" if core is None else f" AND in_nifty500={int(core)}"
    return [r[0] for r in con.execute(f"SELECT symbol FROM stocks WHERE active=1{where} ORDER BY in_nifty50 DESC, in_nifty500 DESC, symbol")]


def save_history(con, symbol: str, bars: list[tuple], splits: list[tuple]) -> None:
    now = config.now_ist()
    if now.time() < config.NSE_READY:  # today's bar is still moving
        bars = [b for b in bars if b[0] != now.date().isoformat()]
    con.executemany(
        "INSERT INTO prices(symbol,date,open,high,low,close,volume) VALUES(?,?,?,?,?,?,?) ON CONFLICT(symbol,date) "
        "DO UPDATE SET open=excluded.open, high=excluded.high, low=excluded.low, close=excluded.close, volume=excluded.volume",
        [(symbol, *b) for b in bars])
    con.executemany("INSERT INTO splits(symbol,date,ratio) VALUES(?,?,?) ON CONFLICT(symbol,date) DO UPDATE SET "
                    "ratio=excluded.ratio WHERE checked=0", [(symbol, *s) for s in splits])
    if not symbol.startswith("^"):
        repair(con, symbol, fresh=len(bars) > 1000)


def repair(con, symbol: str, fresh: bool = False) -> None:
    """Remove false jumps caused by demergers and missed splits. Safe to run again: once fixed, a gap is gone."""
    bars = db.rows(con, "SELECT date, open, high, low, close, volume FROM prices WHERE symbol=? ORDER BY date", (symbol,))
    splits = db.rows(con, "SELECT date, ratio FROM splits WHERE symbol=?", (symbol,))
    breaks = find_breaks(bars, splits)
    if fresh:
        con.execute("DELETE FROM repairs WHERE symbol=?", (symbol,))
    if breaks:
        con.executemany("UPDATE prices SET open=:open, high=:high, low=:low, close=:close, volume=:volume WHERE symbol=:symbol AND date=:date",
                        [{**b, "symbol": symbol} for b in apply_breaks(bars, breaks)])
        con.executemany("INSERT OR REPLACE INTO repairs VALUES(?,?,?,?)", [(symbol, bars[i]["date"], f, why) for i, f, why in breaks])


def _note(con, symbol, kind, error=None) -> None:
    now = config.now_ist().isoformat()
    if error is None:
        con.execute("INSERT INTO fetches(symbol,kind,ok_at,error,tried_at) VALUES(?,?,?,NULL,?) ON CONFLICT(symbol,kind) DO UPDATE SET "
                    "ok_at=excluded.ok_at, error=NULL, tried_at=excluded.tried_at", (symbol, kind, now, now))
    else:
        con.execute("INSERT INTO fetches(symbol,kind,ok_at,error,tried_at) VALUES(?,?,NULL,?,?) ON CONFLICT(symbol,kind) DO UPDATE SET "
                    "error=excluded.error, tried_at=excluded.tried_at", (symbol, kind, str(error)[:200], now))


def _one(symbol: str, kind: str, work) -> bool:
    """Fetch one thing for one stock. A problem with one stock must not stop the others."""
    try:
        found = work(symbol)
        with db.session() as con:
            _note(con, symbol, kind, None if found else f"no {kind} found")
        return bool(found)
    except yahoo.RateLimited:
        raise
    except Exception as e:
        log.warning("%s %s: %r", kind, symbol, e)
        with db.session() as con:
            _note(con, symbol, kind, repr(e))
        return False


def _history(symbol: str) -> bool:
    bars, splits = yahoo.history(symbol)
    with db.session() as con:
        save_history(con, symbol, bars, splits)
    return bool(bars)


def _financials(symbol: str) -> bool:
    everything = yahoo.results(symbol)
    points = yahoo.in_rupees(everything, yahoo.exchange_rate)
    if points:
        with db.session() as con:
            accounts.save(con, symbol, everything)
            con.execute("DELETE FROM financials WHERE symbol=?", (symbol,))
            con.executemany("INSERT OR REPLACE INTO financials VALUES(?,?,?,?,?)", [(symbol, *p) for p in points])
    return bool(points)


def _business(symbol: str) -> bool:
    """The exact line of business, used to find similar companies. It also gives an industry when NSE has none."""
    sector, business = yahoo.industry(symbol)
    with db.session() as con:
        con.execute("UPDATE stocks SET business=? WHERE symbol=?", (business, symbol))
        con.execute("UPDATE stocks SET industry=? WHERE symbol=? AND industry=?", (translate(sector, business), symbol, UNKNOWN))
    return bool(business)


def _load(symbols: list[str], kind: str, work, label: str) -> int:
    if not symbols:
        return 0
    step(label, len(symbols))
    loaded = 0
    for symbol in symbols:
        loaded += _one(symbol, kind, work)
        progress["done"] += 1
    with db.session() as con:
        db.mark_source(con, kind)
    return loaded


def load_history(symbols: list[str], label="Loading 10 years of prices") -> int:
    return _load(symbols, "history", _history, label)


def load_financials(symbols: list[str]) -> int:
    return _load(symbols, "financials", _financials, "Loading company results")


def rest_due(con) -> dict[str, set[str]]:
    """What is still missing or old: everything for stocks outside the Nifty 500, and the line of business for all."""
    blank = {r[0] for r in con.execute("SELECT symbol FROM stocks WHERE active=1 AND business IS NULL")}
    need = {"business": set(due(con, "business", None)) & blank}
    if config.ALL_STOCKS:
        need.update(history=set(due(con, "history", None, core=False)), financials=set(due(con, "financials", REST_DAYS, core=False)))
    return {k: v for k, v in need.items() if v}


def load_rest(need: dict[str, set[str]], stop) -> int:
    """Fill in smaller companies one by one. stop() is asked after each, so an evening update can go first."""
    with db.session() as con:
        symbols = [s for s in active_symbols(con) if any(s in v for v in need.values())]
    step("Finding similar companies" if set(need) == {"business"} else "Adding the smaller NSE companies", len(symbols))
    work = {"history": _history, "financials": _financials, "business": _business}
    for i, symbol in enumerate(symbols):
        for kind, wanted in need.items():
            if symbol in wanted:
                _one(symbol, kind, work[kind])
        progress["done"] = i + 1
        if stop(i + 1):
            return i + 1
    return len(symbols)


def apply_daily(con, day: str, rows: dict[str, dict], symbols: list[str], small: frozenset | set = frozenset()) -> list[str]:
    """Store one day's file. Returns stocks whose history should be reloaded because of a possible split.
    A row that already exists only gets its delivery figure: older NSE prices are not split-adjusted."""
    suspects = []
    for symbol in symbols:
        r = rows.get(symbol)
        if not r:
            continue
        if con.execute("SELECT 1 FROM prices WHERE symbol=? AND date=?", (symbol, day)).fetchone():
            con.execute("UPDATE prices SET delivery_pct=? WHERE symbol=? AND date=?", (r["delivery_pct"], symbol, day))
            continue
        before = db.value(con, "SELECT close FROM prices WHERE symbol=? AND date<? ORDER BY date DESC LIMIT 1", (symbol, day))
        con.execute("INSERT INTO prices VALUES(?,?,?,?,?,?,?,?)", (
            symbol, day, r["open"] or r["close"], r["high"] or r["close"], r["low"] or r["close"], r["close"],
            r["volume"], r["delivery_pct"]))
        if before and r["open"] and abs(r["open"] / before - 1) > (GAP_SMALL if symbol in small else GAP):
            suspects.append(symbol)
    return suspects


def catch_up_daily() -> int:
    """Read every daily file since the last one we have. Returns the number of new trading days."""
    now = config.now_ist()
    until = now.date() if now.time() >= config.NSE_READY else now.date() - timedelta(days=1)
    with db.session() as con:
        last, symbols, small = db.get_setting(con, "nse_last"), active_symbols(con), set(active_symbols(con, core=False))
    day = date.fromisoformat(last) + timedelta(days=1) if last else until - timedelta(days=DELIVERY_DAYS)
    step("Reading daily price files", max(0, (until - day).days + 1))
    suspects, added = set(), 0
    while day <= until:
        files = nse.daily_file(day)
        for found, rows in sorted((files or {}).items()):
            if last and found <= last:
                continue  # a holiday: NSE repeated an older file
            with db.session() as con:
                suspects.update(apply_daily(con, found, rows, symbols, small))
                db.set_setting(con, "nse_last", found)
            last, added = found, added + 1
        # An answer without new prices means a holiday. Remember it, so we don't keep asking.
        # For today, wait until late evening before deciding that.
        if files is not None and (day < now.date() or now.hour >= 21):
            with db.session() as con:
                db.set_setting(con, "nse_checked", day.isoformat())
        progress["done"] += 1
        day += timedelta(days=1)
    with db.session() as con:
        db.mark_source(con, "daily", note=last)
    if suspects:
        load_history(sorted(suspects), "Checking stocks for splits")
        with db.session() as con:
            for symbol in suspects:
                repair(con, symbol)  # also covers stocks that Yahoo does not have, or has not adjusted yet
    return added


EVENT_DAYS = 60  # how far back to read the first time: results are announced up to about 7 weeks ahead


def reports_due(con) -> bool:
    last, seen = db.get_setting(con, "nse_last"), db.get_setting(con, "reports_read")
    return bool(last) and (not seen or seen < last)


def read_reports() -> None:
    """Read NSE's daily report for every day not read yet: company events, and the official number of shares.
    The app works without it, using Yahoo's share counts."""
    with db.session() as con:
        if not reports_due(con):
            return
        last, seen = date.fromisoformat(db.get_setting(con, "nse_last")), db.get_setting(con, "reports_read")
    day = last - timedelta(days=EVENT_DAYS)
    if seen:
        day = max(day, date.fromisoformat(seen) + timedelta(days=1))
    step("Reading company events", (last - day).days + 1)
    while day <= last:
        try:
            found = nse.report(day)
            if found:
                actions, meetings = nse_events.parse_actions(found["bc"]), nse_events.parse_meetings(found["bm"])
                shares = nse.share_counts(found["mcap"]) if day == last else {}
                with db.session() as con:
                    events.save(con, day.isoformat(), actions, meetings)
                    con.executemany("INSERT OR REPLACE INTO shares VALUES(?,?,?)", [(s, d, n) for s, (d, n) in shares.items()])
        except Exception as e:
            log.warning("daily report of %s: %r", day, e)
            with db.session() as con:
                db.mark_source(con, "events", error=f"NSE's report of {day:%d %b} could not be read ({type(e).__name__})")
            return  # try the same day again later, because the reports must be read in order
        if not found and day == last:
            return  # today's report comes a little later than the prices
        with db.session() as con:
            db.set_setting(con, "reports_read", day.isoformat())
            db.mark_source(con, "events")
        progress["done"] += 1
        day += timedelta(days=1)
        if day <= last:
            time.sleep(config.NSE_DELAY)


def check_splits() -> int:
    """Work out the true size of recent splits from NSE's own prices.

    When a company gives a bonus and splits on the same day, Yahoo can record only part of it (Bosch, December
    2026: Yahoo says 5, really 20). A wrong size gives a wrong share count, and so a wrong market value and P/E."""
    with db.session() as con:
        todo = db.rows(con, """SELECT sp.symbol, sp.date FROM splits sp JOIN stocks s ON s.symbol=sp.symbol AND s.active=1
            WHERE sp.checked=0 AND sp.date > COALESCE((SELECT MAX(as_of) FROM financials f WHERE f.symbol=sp.symbol
            AND f.metric='OrdinarySharesNumber'), '9999') ORDER BY sp.date DESC""")
    if todo:
        step("Checking recent splits", len(todo))
    files, fixed = {}, 0
    for x in todo:
        if x["date"] not in files:
            files[x["date"]] = (nse.daily_file(date.fromisoformat(x["date"])) or {}).get(x["date"], {})
        raw = files[x["date"]].get(x["symbol"], {}).get("prev_close")
        progress["done"] += 1
        with db.session() as con:
            before = db.value(con, "SELECT close FROM prices WHERE symbol=? AND date<? ORDER BY date DESC LIMIT 1", (x["symbol"], x["date"]))
            if not raw or not before:
                continue
            ratio = raw / before  # everything the older price was divided by, so take out any later changes
            for later in db.rows(con, "SELECT ratio FROM splits WHERE symbol=? AND date>?", (x["symbol"], x["date"])):
                ratio /= later["ratio"]
            for later in db.rows(con, "SELECT factor FROM repairs WHERE symbol=? AND date>?", (x["symbol"], x["date"])):
                ratio *= later["factor"]
            old = db.value(con, "SELECT ratio FROM splits WHERE symbol=? AND date=?", (x["symbol"], x["date"]))
            fixed += abs(ratio / old - 1) > 0.02
            con.execute("UPDATE splits SET ratio=?, checked=1 WHERE symbol=? AND date=?",
                        (old if abs(ratio / old - 1) <= 0.02 else round(ratio, 4), x["symbol"], x["date"]))
    return fixed


def refresh_indices() -> None:
    step("Reading Nifty values")
    for code in (config.NIFTY50, config.NIFTY500):
        with db.session() as con:
            have = db.value(con, "SELECT COUNT(*) FROM prices WHERE symbol=?", (code,))
        bars, _ = yahoo.history(code, "3mo" if have and have > 1000 else f"{config.HISTORY_YEARS}y")
        with db.session() as con:
            save_history(con, code, bars, [])


def due(con, kind: str, days: int | None, core: bool | None = None) -> list[str]:
    """Active stocks never fetched, or last fetched more than `days` ago. After a failure the Nifty 500 are tried
    again the next day, and smaller companies after two weeks: some of them are simply not on Yahoo."""
    now, out = config.now_ist(), []
    seen = {r["symbol"]: r for r in db.rows(con, "SELECT * FROM fetches WHERE kind=?", (kind,))}
    main = set(active_symbols(con, core=True))
    age = lambda text: now - datetime.fromisoformat(text)
    for symbol in active_symbols(con, core):
        r = seen.get(symbol)
        if r is None or (r["ok_at"] is None and r["tried_at"] is None):
            out.append(symbol)
        elif r["error"] and r["tried_at"]:
            if age(r["tried_at"]) > timedelta(days=1 if symbol in main else REST_DAYS):
                out.append(symbol)
        elif days and age(r["ok_at"]) > timedelta(days=days):
            out.append(symbol)
    return out
