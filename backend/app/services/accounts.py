"""Keeps each company's full accounts, and lays them out for the Financials tab.

They are kept apart from the figures the scores use, so reading more of them can never change a score."""
import json
import time
from datetime import datetime, timedelta

from .. import config, db
from ..analysis import accounts
from ..providers import yahoo
from . import scoring

ASK_AGAIN = timedelta(days=7)  # when Yahoo had nothing for a company
PRICE_YEARS = (10, 5, 3, 1)
_paid: dict[str, tuple[float, float]] = {}  # symbol: (when Yahoo was asked, ₹ a share in the last 12 months)


def save(con, symbol: str, points: list[tuple]) -> None:
    """points come from yahoo.results. Yahoo drops old periods, so ones saved earlier stay: the history grows with time."""
    currency = yahoo.currency_of(points) or ""
    data: dict[str, dict] = {"A": {}, "Q": {}}
    before = db.one(con, "SELECT currency, data FROM accounts WHERE symbol=?", (symbol,))
    if before and (before["currency"] == currency or not points):
        currency, data = before["currency"], json.loads(before["data"])
    for period, day, metric, value, money in points:
        if currency and money in ("", currency):
            data[period].setdefault(day, {})[metric] = value
    con.execute("INSERT OR REPLACE INTO accounts VALUES(?,?,?,?)", (symbol, config.now_ist().isoformat(), currency, json.dumps(data)))


def read_now(symbol: str) -> None:
    """For a company whose accounts were never read. Someone is waiting, so Yahoo is asked once."""
    try:
        points = yahoo.results(symbol, waiting=True)
    except yahoo.NotFound:
        points = []
    with db.session() as con:
        save(con, symbol, points)


def dividends(symbol: str) -> float | None:
    """₹ a share in the last 12 months, asked at most twice a day. None when Yahoo does not answer: the rest still shows."""
    asked, amount = _paid.get(symbol, (float("-inf"), 0.0))
    if time.monotonic() - asked > 12 * 3600:
        try:
            amount = yahoo.dividends(symbol)
        except (yahoo.RateLimited, yahoo.NotFound):
            return None
        _paid[symbol] = time.monotonic(), amount
    return amount


def price_growth(con, symbol: str) -> list[dict]:
    """How much the share price changed a year, over different numbers of years. Dividends are not counted."""
    last = db.one(con, "SELECT date, close FROM prices WHERE symbol=? ORDER BY date DESC LIMIT 1", (symbol,))
    out = []
    for n in PRICE_YEARS if last else ():
        end = datetime.fromisoformat(last["date"])
        start = (end - timedelta(days=round(n * 365.25))).date()
        first = db.one(con, "SELECT date, close FROM prices WHERE symbol=? AND date>=? ORDER BY date LIMIT 1", (symbol, start.isoformat()))
        if (datetime.fromisoformat(first["date"]).date() - start).days <= 7:  # otherwise it was not listed yet
            out.append({"years": n, "value": (last["close"] / first["close"]) ** (1 / n) - 1})
    return out


def _rupees(data: dict, rate: float) -> dict:
    return {kind: {day: {k: v if k == "OrdinarySharesNumber" else v * rate for k, v in p.items()} for day, p in periods.items()} for kind, periods in data.items()}


def get(symbol: str) -> dict:
    """Raises yahoo.RateLimited when they have to be read first and Yahoo does not answer."""
    with db.session() as con:
        saved = db.one(con, "SELECT * FROM accounts WHERE symbol=?", (symbol,))
    empty = saved and not any(json.loads(saved["data"]).values())
    if not saved or (empty and config.now_ist() - datetime.fromisoformat(saved["read_at"]) > ASK_AGAIN):
        read_now(symbol)
    with db.session() as con:
        saved = db.one(con, "SELECT * FROM accounts WHERE symbol=?", (symbol,))
        rate = db.value(con, "SELECT value FROM financials WHERE symbol=? AND metric='ExchangeRate'", (symbol,)) if saved["currency"] not in ("INR", "") else 1.0
        m = scoring.snapshot(con, symbol) or {}
        splits = db.rows(con, "SELECT date, ratio FROM splits WHERE symbol=?", (symbol,))
        prices = price_growth(con, symbol)
    value, price = m.get("market_cap"), m.get("price")
    built = accounts.build(_rupees(json.loads(saved["data"]), rate), bool(m.get("lender")), splits, value / price if value and price else None) if rate else None
    if built:
        # after a demerger the price is for a smaller company than the one that paid the dividends
        paid = dividends(symbol) if price and not m.get("demerged") else None
        built["dividend_yield"] = None if paid is None else paid / price
        built["growth"]["price"] = prices
    return {"symbol": symbol, "read_at": saved["read_at"], "accounts": built}
