"""Uploads an encrypted copy of the latest results, which the small Streamlit page shows.

The file goes to its own branch on GitHub, always as a single commit, so the repository does not grow every day.
Git is told to build the commit directly: your files, your current branch and your unfinished work are not touched.
Live prices are never included, because Upstox does not allow them to be shown to other people.
"""
import logging
import os
import subprocess
import sys
from pathlib import Path

from .. import config, db
from ..analysis.indication import LEVELS
from . import scoring

log = logging.getLogger("publish")
BRANCH = "streamlit-data"
FILE = "latest.bin"
FOLDER = config.ROOT / "streamlit_app"
ABOUT = "Encrypted results for the online page. This branch is replaced after every update.\n"

# name here: name in the uploaded file
KEEP = {"symbol": "symbol", "name": "name", "industry": "industry", "in_nifty50": "nifty50", "price": "price", "change_pct": "change",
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
        row.update(since=since, since_start=bool(seen) and since == seen[0][0], was=seen[-2][1] if len(seen) > 1 else None)
        out.append(row)
    markets = []
    for code, name in ((config.NIFTY50, "Nifty 50"), (config.NIFTY500, "Nifty 500")):
        line = con.execute("SELECT date, close FROM prices WHERE symbol=? ORDER BY date DESC LIMIT 64", (code,)).fetchall()[::-1]
        if len(line) > 1:
            markets.append({"name": name, "value": round(line[-1][1], 2), "change": round((line[-1][1] / line[-2][1] - 1) * 100, 2),
                            "line": [[r[0], round(r[1], 2)] for r in line]})
    return {"version": 1, "date": max(m["date"] for m in stocks), "before": days[-2] if len(days) > 1 else None, "made": config.now_ist().isoformat(timespec="minutes"),
            "levels": LEVELS, "weights": db.get_setting(con, "weights", config.DEFAULT_WEIGHTS), "markets": markets, "stocks": out}


def locked(data: dict) -> bytes:
    if str(FOLDER) not in sys.path:
        sys.path.append(str(FOLDER))
    import sealed
    return sealed.lock(data, config.STREAMLIT_PASSWORD)


def _git(*args: str, data: bytes | None = None, ask: bool = False) -> str:
    quiet = {} if ask else {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}  # never pop up a sign-in from the background
    done = subprocess.run(["git", "-C", str(config.ROOT), *args], input=data, capture_output=True, timeout=600 if ask else 120,
                          env={**os.environ, **quiet}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise RuntimeError(done.stderr.decode(errors="replace").strip()[-300:] or f"git {args[0]} failed")
    return done.stdout.decode().strip()


def upload(blob: bytes, day: str, ask: bool = False) -> None:
    try:
        top = Path(_git("rev-parse", "--show-toplevel"))
    except (OSError, RuntimeError):
        raise NotReady("Git is not set up for this folder, so results cannot be uploaded") from None
    if top.resolve() != config.ROOT.resolve():  # a folder above might be a repository of its own; never push from that
        raise NotReady("This folder is not its own git repository, so results cannot be uploaded")
    tree = "".join(f"100644 blob {_git('hash-object', '-w', '--stdin', data=content)}\t{name}\n"
                   for name, content in (("README.md", ABOUT.encode()), (FILE, blob)))
    commit = _git("commit-tree", _git("mktree", data=tree.encode()), "-m", f"Results for {day}")
    _git("push", "--force", "origin", f"{commit}:refs/heads/{BRANCH}", ask=ask)


def _stamp(con) -> list:
    return [db.value(con, "SELECT MAX(date) FROM snapshots"), db.get_setting(con, "weights", config.DEFAULT_WEIGHTS), db.get_setting(con, "formula")]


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
            stamp, data = _stamp(con), results(con)
        upload(locked(data), data["date"], ask)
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
