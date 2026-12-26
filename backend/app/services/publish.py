"""Uploads an encrypted copy of the latest results, which the small Streamlit page shows.

There are two files: a small one for the lists, and a larger one (price lines, company results, last backtest) that the
page reads only when it needs it. They go to their own branch on GitHub, always as a single commit, so the repository
does not grow every day. The commit is made in a temporary folder: your project's files, branches and history are not touched.
Prices from during the day are never included, because Upstox does not allow them to be shown to other people.
"""
import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import config, db
from ..analysis.indication import LEVELS
from . import ingest, scoring, screener

log = logging.getLogger("publish")
BRANCH = "streamlit-data"
FILE, DETAILS = "latest.bin", "details.bin"
YEAR = 250  # trading days in the price line
LINES = {"OperatingRevenue": "Sales", "EBIT": "Profit before interest and tax", "NetIncome": "Net profit", "OperatingCashFlow": "Cash from business",
         "FreeCashFlow": "Free cash flow", "TotalAssets": "Total assets", "StockholdersEquity": "Equity", "TotalDebt": "Debt"}
FOLDER = config.ROOT / "streamlit_app"
ABOUT = "Encrypted results for the online page. This branch is replaced after every update.\n"

# name here: name in the uploaded file
KEEP = {"symbol": "symbol", "name": "name", "industry": "industry", "in_nifty50": "nifty50", "in_nifty500": "nifty500", "thin": "thin", "price": "price", "change_pct": "change",
        "quality": "quality", "valuation": "valuation", "momentum": "momentum", "overall": "score", "indication": "indication",
        "for": "for", "against": "against", "pe": "pe", "pb": "pb", "roe": "roe", "roce": "roce", "debt_equity": "debt", "market_cap": "value",
        "peer_pe": "peer_pe", "peer_pb": "peer_pb", "peer_roe": "peer_roe", "peer_roce": "peer_roce", "peer_debt_equity": "peer_debt",
        "low52": "low", "high52": "high", "rsi": "rsi", "lender": "lender", "loss": "loss", "results_date": "results", "results_old": "old", "spark": "line"}


class NotReady(Exception):
    pass


def enabled() -> bool:
    return bool(config.STREAMLIT_PASSWORD) and FOLDER.exists()


def _short(x):
    if isinstance(x, float):
        return round(x, 6) if abs(x) < 10 else round(x, 3)
    return [_short(v) for v in x] if isinstance(x, list) else x


def results(con) -> dict:
    """Everything the online page shows."""
    stocks = scoring.snapshots(con)
    if not stocks:
        raise NotReady("There are no results to upload yet. Let the first load finish.")
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM scores ORDER BY date")]
    past: dict[str, list] = {}
    for r in con.execute("SELECT symbol, date, indication FROM scores ORDER BY date"):
        past.setdefault(r[0], []).append((r[1], r[2]))
    out = []
    for m in stocks:
        row = {new: _short(m.get(old)) for old, new in KEEP.items()}
        seen = past.get(m["symbol"], [])
        since = m["date"]
        for day, level in reversed(seen):
            if level != m["indication"]:
                break
            since = day
        row["facts"] = [_short(screener.field_value(m, k)) for k in screener.FIELDS]  # for the page's own screener, in the units people see
        row.update(since=since, since_start=bool(seen) and since == seen[0][0], was=seen[-2][1] if len(seen) > 1 else None)
        out.append(row)
    markets = []
    for code, name in ((config.NIFTY50, "Nifty 50"), (config.NIFTY500, "Nifty 500")):
        line = con.execute("SELECT date, close FROM prices WHERE symbol=? ORDER BY date DESC LIMIT 64", (code,)).fetchall()[::-1]
        if len(line) > 1:
            markets.append({"name": name, "value": round(line[-1][1], 2), "change": round((line[-1][1] / line[-2][1] - 1) * 100, 2),
                            "line": [[r[0], round(r[1], 2)] for r in line]})
    return {"version": 1, "date": max(m["date"] for m in stocks), "before": days[-2] if len(days) > 1 else None, "made": config.now_ist().isoformat(timespec="minutes"),
            "levels": LEVELS, "weights": db.get_setting(con, "weights", config.DEFAULT_WEIGHTS), "markets": markets, "stocks": out,
            "fields": [{"key": k, "label": f[0], "group": f[1], "unit": f[2]} for k, f in screener.FIELDS.items()],
            "presets": [{"name": p["name"], "rules": [_plain(r) for r in p["rules"]]} for p in screener.PRESETS]}


def _plain(rule: dict) -> dict:
    """The page compares facts with numbers only, so "price above its 200-day average" becomes "above it by more than 0%"."""
    if isinstance(rule["value"], str):
        return {"field": {"sma50": "above_50", "sma200": "above_200"}[rule["value"]], "op": rule["op"], "value": 0}
    return rule


def details(con) -> dict:
    """A year of closing prices, company results in ₹ crore, and the last backtest."""
    days = [r[0] for r in con.execute("SELECT date FROM prices WHERE symbol=? ORDER BY date DESC LIMIT ?", (config.NIFTY500, YEAR))][::-1]
    at = {d: i for i, d in enumerate(days)}
    prices: dict[str, list] = {}
    if days:
        for symbol, day, close in con.execute("SELECT p.symbol, p.date, p.close FROM stocks s CROSS JOIN prices p ON p.symbol=s.symbol AND p.date>=? "
                                              "WHERE s.active=1", (days[0],)):
            if day in at:
                prices.setdefault(symbol, [None] * len(days))[at[day]] = float(f"{close:.5g}")
    found: dict[str, dict] = {}
    for symbol, period, day, metric, value in con.execute(
            f"SELECT f.symbol, f.period, f.as_of, f.metric, f.value FROM financials f JOIN stocks s ON s.symbol=f.symbol AND s.active=1 "
            f"WHERE f.metric IN ({','.join('?' * len(LINES))}) ORDER BY f.as_of", list(LINES)):
        found.setdefault(symbol, {}).setdefault(period, {}).setdefault(day, {})[LINES[metric]] = round(value / 1e7, 2)
    results_ = {}
    for symbol, periods in found.items():
        results_[symbol] = {}
        for period, by_day in periods.items():
            keep = list(by_day)[-5:]
            names = [n for n in LINES.values() if any(n in by_day[d] for d in keep)]
            results_[symbol][period] = {"days": keep, **{n: [by_day[d].get(n) for d in keep] for n in names}}
    test = con.execute("SELECT created_at, params, result FROM backtests ORDER BY id DESC LIMIT 1").fetchone()
    last = None
    if test:
        full = json.loads(test[2])
        last = {"made": test[0], "params": json.loads(test[1]), **{k: full[k] for k in ("from", "to", "summary", "years", "curve")}, "trades": full["trades"][:60]}
    return {"version": 1, "days": days, "prices": prices, "results": results_, "backtest": last}


def locked(data: dict) -> bytes:
    if str(FOLDER) not in sys.path:
        sys.path.append(str(FOLDER))
    import sealed
    return sealed.lock(data, config.STREAMLIT_PASSWORD)


def _git(folder: Path, *args: str, data: bytes | None = None, ask: bool = False, **env: str) -> str:
    quiet = {} if ask else {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}  # never pop up a sign-in from the background
    done = subprocess.run(["git", "-C", str(folder), *args], input=data, capture_output=True, timeout=600 if ask else 180,
                          env={**os.environ, **quiet, **env}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise RuntimeError(done.stderr.decode(errors="replace").strip()[-300:] or f"git {args[0]} failed")
    return done.stdout.decode().strip()


def _remove(folder: str) -> None:
    def unlock(work, path, _):  # git marks its files read-only, which Windows will not delete
        os.chmod(path, stat.S_IWRITE)
        work(path)
    shutil.rmtree(folder, onerror=unlock)


def upload(files: dict[str, bytes], day: str, ask: bool = False) -> None:
    here = config.ROOT
    try:
        top = Path(_git(here, "rev-parse", "--show-toplevel"))
    except (OSError, RuntimeError):
        raise NotReady("Git is not set up for this folder, so results cannot be uploaded") from None
    if top.resolve() != here.resolve():  # a folder above might be a repository of its own; never push from that
        raise NotReady("This folder is not its own git repository, so results cannot be uploaded")
    where = _git(here, "remote", "get-url", "origin")
    name, email = _git(here, "config", "user.name"), _git(here, "config", "user.email")
    who = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}
    folder = tempfile.mkdtemp(prefix="stock-upload-")
    try:
        work = Path(folder)
        _git(work, "init", "-q", "--bare")
        tree = "".join(f"100644 blob {_git(work, 'hash-object', '-w', '--stdin', data=content)}\t{file}\n"
                       for file, content in sorted({"README.md": ABOUT.encode(), **files}.items()))
        commit = _git(work, "commit-tree", _git(work, "mktree", data=tree.encode()), "-m", f"Results for {day}", **who)
        _git(work, "push", "--force", where, f"{commit}:refs/heads/{BRANCH}", ask=ask)
    finally:
        _remove(folder)


def _stamp(con) -> list:
    return [db.value(con, "SELECT MAX(date) FROM snapshots"), db.get_setting(con, "weights", config.DEFAULT_WEIGHTS), db.get_setting(con, "formula"),
            db.value(con, "SELECT MAX(id) FROM backtests"), not ingest.rest_due(con)]  # upload once more when the smaller companies have finished loading


def needed() -> bool:
    if not enabled():
        return False
    with db.session() as con:
        stamp = _stamp(con)
        return bool(stamp[0]) and db.get_setting(con, "published") != stamp


def publish(ask: bool = False) -> bool:
    """Upload the newest results. Problems are shown on the Data status page and never stop the app."""
    try:
        with db.session() as con:
            stamp, data, more = _stamp(con), results(con), details(con)
        upload({FILE: locked(data), DETAILS: locked(more)}, data["date"], ask)
    except Exception as e:
        log.warning("online page: %s", e)
        text = str(e) if isinstance(e, (NotReady, ValueError)) else "The results could not be uploaded to GitHub. Run publish.bat to see why."
        with db.session() as con:
            db.mark_source(con, "online", error=text)
        if ask:
            raise
        return False
    with db.session() as con:
        db.set_setting(con, "published", stamp)
        db.mark_source(con, "online", note=data["date"])
    log.info("online page updated with results for %s", data["date"])
    return True
