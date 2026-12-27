import json
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from .. import config, db
from ..analysis.indication import LEVELS, NO_DATA
from ..providers import news as news_feed
from ..providers import yahoo
from ..services import accounts, events, intraday, live, peers, portfolio, scoring
from .common import brief, known, previous_indication

router = APIRouter()
PERIODS = {"today": ("change_pct", 1), "week": ("week_pct", 5), "month": ("month_pct", 21)}
RANGES = {"1M": 31, "6M": 183, "1Y": 366, "5Y": 1827, "10Y": 3660}


@router.get("/dashboard")
def dashboard(period: Literal["today", "week", "month"] = "today", stocks: Literal["nifty500", "all"] = "nifty500"):
    everything = stocks == "all"
    column, back = PERIODS[period]
    with db.session() as con:
        stocks = [m for m in scoring.snapshots(con) if everything or m["in_nifty500"]]
        if not stocks:
            return {"ready": False}
        markets = []
        for code, name in ((config.NIFTY50, "Nifty 50"), (config.NIFTY500, "Nifty 500")):
            line = db.rows(con, "SELECT date, close FROM prices WHERE symbol=? ORDER BY date DESC LIMIT 64", (code,))[::-1]
            if len(line) > back:
                markets.append({"name": name, "value": line[-1]["close"], "line": line,
                                "change_pct": (line[-1]["close"] / line[-1 - back]["close"] - 1) * 100})
        days = [r[0] for r in con.execute("SELECT DISTINCT date FROM scores ORDER BY date DESC LIMIT 22")]
        then = days[min(back, len(days) - 1)]
        was = {r["symbol"]: r["indication"] for r in db.rows(con, "SELECT symbol, indication FROM scores WHERE date=?", (then,))}
    rated = [m for m in stocks if m["indication"] != NO_DATA]
    moved = sorted((m for m in stocks if m.get(column) is not None), key=lambda m: -m[column])
    changed = [{"symbol": m["symbol"], "name": m["name"], "was": was[m["symbol"]], "now": m["indication"]} for m in rated
               if was.get(m["symbol"]) not in (None, NO_DATA, m["indication"])]
    size = lambda c: abs(LEVELS.index(c["was"]) - LEVELS.index(c["now"]))
    changed.sort(key=lambda c: (-size(c), LEVELS.index(c["now"]), c["name"]))
    groups: dict[str, list] = {}
    for m in moved:
        groups.setdefault(m["industry"], []).append(m[column])
    # shares that hardly trade can jump on a handful of orders, so they are left out of the biggest movers
    real = [m for m in moved if not m["thin"]]
    mover = lambda m: {"symbol": m["symbol"], "name": m["name"], "price": m["price"], "change_pct": m[column]}
    return {
        "ready": True, "date": max(m["date"] for m in stocks), "markets": markets,
        "up": sum(m[column] > 0 for m in moved), "down": sum(m[column] < 0 for m in moved),
        "same": sum(m[column] == 0 for m in moved), "total": len(stocks),
        "levels": {k: sum(m["indication"] == k for m in rated) for k in LEVELS}, "no_data": len(stocks) - len(rated),
        "top": [brief(m) for m in sorted(rated, key=lambda m: (LEVELS.index(m["indication"]), -m["overall"]))[:4]],
        "changed": changed, "compared_with": then,
        "gainers": [mover(m) for m in real[:5]], "losers": [mover(m) for m in real[::-1][:5]],
        "industries": sorted(({"name": k, "change_pct": sum(v) / len(v), "count": len(v)} for k, v in groups.items()),
                             key=lambda g: -g["change_pct"]),
    }


@router.get("/search")
def search(q: str = Query("", max_length=60)):
    text = q.strip().lower()
    if not text:
        return []
    with db.session() as con:
        stocks = db.rows(con, "SELECT symbol, name, industry, in_nifty500 FROM stocks WHERE active=1")
    hits = [s for s in stocks if text in s["name"].lower() or text in s["symbol"].lower()]
    return sorted(hits, key=lambda s: (s["symbol"].lower() != text, not s["symbol"].lower().startswith(text) and not s["name"].lower().startswith(text), not s["in_nifty500"], s["name"]))[:8]


@router.get("/stocks/{symbol}")
def stock(symbol: str):
    with db.session() as con:
        symbol = known(con, symbol)
        m = scoring.snapshot(con, symbol)
        if not m:
            raise HTTPException(409, "This stock is still loading. Try again in a few minutes.")
        history = db.rows(con, "SELECT date, overall, indication FROM scores WHERE symbol=? ORDER BY date", (symbol,))
        since = history[-1]["date"] if history else None
        for h in reversed(history):
            if h["indication"] != m["indication"]:
                break
            since = h["date"]
        results: dict[str, dict] = {"A": {}, "Q": {}}
        for r in con.execute("SELECT * FROM financials WHERE symbol=? ORDER BY as_of", (symbol,)):
            results[r["period"]].setdefault(r["as_of"], {"date": r["as_of"]})[r["metric"]] = r["value"]
        owned = next((h for h in portfolio.holdings(con) if h["symbol"] == symbol), None)
        quantity, now = {symbol: owned["quantity"]} if owned else {}, events.today()
        coming, past = events.coming(con, quantity, {symbol}), events.between(con, now - timedelta(days=90), now - timedelta(days=1), {}, {symbol})
        watching = db.one(con, "SELECT note FROM watchlist WHERE symbol=?", (symbol,))
    m.pop("spark", None)
    return {**m, "since": since, "since_is_start": bool(history) and since == history[0]["date"], "history": history,
            "quarters": [q for q in results["Q"].values() if "NetIncome" in q or "OperatingRevenue" in q][-5:], "years": list(results["A"].values())[-5:],
            "events": {"coming": coming, "past": past[-4:][::-1]}, "watching": watching is not None, "owned": {"quantity": owned["quantity"], "price": owned["price"]} if owned else None}


@router.get("/stocks/{symbol}/peers")
def similar(symbol: str):
    with db.session() as con:
        symbol = known(con, symbol)
        if not scoring.snapshot(con, symbol):
            raise HTTPException(409, "This stock is still loading. Try again in a few minutes.")
        return peers.find(con, symbol)


@router.get("/stocks/{symbol}/accounts")
def full_accounts(symbol: str):
    with db.session() as con:
        symbol = known(con, symbol)
    try:
        return accounts.get(symbol)
    except yahoo.RateLimited as e:
        raise HTTPException(503, str(e)) from None


@router.get("/stocks/{symbol}/prices")
def prices(symbol: str, span: Literal["1M", "6M", "1Y", "5Y", "10Y"] = "6M"):
    with db.session() as con:
        symbol = known(con, symbol)
        rows = db.rows(con, "SELECT date, open, high, low, close, volume FROM prices WHERE symbol=? ORDER BY date", (symbol,))
    if not rows:
        return []
    start = (datetime.fromisoformat(rows[-1]["date"]) - timedelta(days=RANGES[span])).date().isoformat()
    total = {50: 0.0, 200: 0.0}
    out = []
    for i, r in enumerate(rows):
        for n in total:
            total[n] += r["close"] - (rows[i - n]["close"] if i >= n else 0)
            r[f"sma{n}"] = round(total[n] / n, 2) if i >= n - 1 else None
        if r["date"] >= start:
            out.append(r)
    return out


@router.get("/stocks/{symbol}/intraday")
def within_day(symbol: str, span: Literal["1D", "1W"] = "1D"):
    with db.session() as con:
        symbol = known(con, symbol)
    try:
        return intraday.get(symbol, span)
    except yahoo.RateLimited as e:
        raise HTTPException(503, str(e)) from None


@router.get("/stocks/{symbol}/news")
def news(symbol: str):
    now = config.now_ist()
    with db.session() as con:
        symbol = known(con, symbol)
        name = db.value(con, "SELECT name FROM stocks WHERE symbol=?", (symbol,))
        saved = db.one(con, "SELECT * FROM news WHERE symbol=?", (symbol,))
    if saved and now - datetime.fromisoformat(saved["fetched_at"]) < timedelta(minutes=30):
        return {"items": json.loads(saved["items"]), "old": False}
    try:
        items = news_feed.search(name)
    except Exception as e:
        with db.session() as con:
            db.mark_source(con, "news", error=f"Could not read the news ({type(e).__name__})")
        return {"items": json.loads(saved["items"]) if saved else [], "old": True}
    with db.session() as con:
        con.execute("INSERT OR REPLACE INTO news VALUES(?,?,?)", (symbol, now.isoformat(), json.dumps(items)))
        db.mark_source(con, "news")
    return {"items": items, "old": False}


@router.get("/live")
def live_prices(symbols: str = Query("", max_length=4000)):
    return live.get([s for s in symbols.upper().split(",") if s][:100])


def watch_rows(con) -> list[dict]:
    out = []
    for w in db.rows(con, "SELECT * FROM watchlist ORDER BY added_at"):
        m = scoring.snapshot(con, w["symbol"])
        if m:
            out.append({**brief(m), "note": w["note"], "was": previous_indication(con, w["symbol"])})
    return out
