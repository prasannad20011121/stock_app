"""Works out scores for every stock and saves a daily history of indications."""
import json
import logging
import math
import time
from datetime import date

import numpy as np
import pandas as pd

from .. import config, db
from ..analysis import indicators, indication, scores

log = logging.getLogger("scoring")
FORMULA = 6  # raise this when a score formula changes, so saved days are worked out again and stay comparable
HISTORY_DAYS = 30  # trading days scored on the first run, using today's company results


COLUMNS = ("open", "high", "low", "close", "volume", "delivery_pct")
_kept: dict = {"key": None, "tables": None}


def price_tables(con, since: str | None = None, core: bool = False, columns=COLUMNS) -> dict[str, pd.DataFrame]:
    """Wide tables of prices for active stocks (one row per day), plus the Nifty 500 as 'market'.
    Rows are packed into arrays as they are read: as separate Python numbers, two years would need a gigabyte."""
    # CROSS JOIN makes SQLite go stock by stock through the main index, which is far quicker than going by date
    cursor = con.cursor()
    cursor.row_factory = None  # plain tuples: there can be millions of rows
    cursor.execute(f"SELECT p.date, p.symbol, {', '.join('p.' + c for c in columns)} FROM stocks s CROSS JOIN prices p "
                   f"ON p.symbol=s.symbol AND p.date>=? WHERE s.active=1{' AND s.in_nifty500=1' if core else ''}", (since or "",))
    days, names, places, numbers = {}, {}, [], []
    while part := cursor.fetchmany(50_000):
        dates, symbols, *values = zip(*part)
        places.append(np.array([[days.setdefault(d, len(days)) for d in dates], [names.setdefault(s, len(names)) for s in symbols]], dtype=np.int32))
        numbers.append(np.array(values, dtype=float))
    if not places:
        empty = pd.DataFrame(dtype=float)
        return {**{k: empty for k in columns}, "market": pd.Series(dtype=float)}
    row, col = np.concatenate(places, axis=1)
    day_list, name_list = sorted(days), sorted(names)  # the numbers given above follow the order of reading
    row, col = (np.array([order[k] for k in seen], dtype=np.int32)[at] for order, seen, at in (
        ({d: i for i, d in enumerate(day_list)}, days, row), ({s: i for i, s in enumerate(name_list)}, names, col)))
    out = {}
    for n, name in enumerate(columns):
        table = np.full((len(day_list), len(name_list)), np.nan)
        table[row, col] = np.concatenate([x[n] for x in numbers])
        out[name] = pd.DataFrame(table, index=day_list, columns=name_list)
    index = pd.read_sql_query("SELECT date, close FROM prices WHERE symbol=? ORDER BY date", con, params=[config.NIFTY500])
    out["market"] = index.set_index("date")["close"].astype(float)
    return out


def full_history(con) -> dict[str, pd.DataFrame]:
    """All prices of the Nifty 500, kept in memory until new ones arrive, so repeated backtests are quick."""
    key = (db.get_setting(con, "nse_last"), db.value(con, "SELECT ok_at FROM sources WHERE source='history'"),
           db.value(con, "SELECT COUNT(*) FROM stocks WHERE active=1 AND in_nifty500=1"))
    if _kept["key"] != key:
        _kept.update(key=key, tables=price_tables(con, core=True))
    return _kept["tables"]


def _clean(x):
    if x is None or isinstance(x, (str, bool, int, list)):
        return x
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else x


def recompute(fill: bool = False) -> str | None:
    """Rebuild every snapshot. Returns the date the scores are for.
    fill=True also adds the last 30 days for stocks that joined later, without touching days already saved."""
    with db.session() as con:
        stocks = db.rows(con, "SELECT * FROM stocks WHERE active=1")
        last = db.value(con, "SELECT MAX(p.date) FROM prices p JOIN stocks s USING(symbol) WHERE s.active=1")
        if not last:
            return None
        # 400 trading days is enough for every indicator, and much faster than the full 10 years
        since = f"{int(last[:4]) - 2}{last[4:7]}-01"
        t = price_tables(con, since=since)
        points = pd.read_sql_query("SELECT * FROM financials", con)
        splits = db.rows(con, "SELECT * FROM splits")
        shares = {r["symbol"]: (r["date"], r["count"]) for r in db.rows(con, "SELECT * FROM shares")}
        demerged = {r["symbol"]: r["date"] for r in db.rows(
            con, "SELECT symbol, date FROM repairs r WHERE factor<1 AND reason='corporate action' "
                 "AND NOT EXISTS (SELECT 1 FROM splits s WHERE s.symbol=r.symbol AND s.date=r.date) ORDER BY date")}
        weights = db.get_setting(con, "weights", config.DEFAULT_WEIGHTS)
        if db.get_setting(con, "formula") != FORMULA:
            con.execute("DELETE FROM scores")
            db.set_setting(con, "formula", FORMULA)
        scored = {r[0] for r in con.execute("SELECT DISTINCT date FROM scores")}

    ind = indicators.compute(t["close"], t["high"], t["volume"], t["market"])
    mom = indicators.momentum(ind)
    points_by = {s: g.to_dict("records") for s, g in points.groupby("symbol")}
    splits_by: dict[str, list] = {}
    for s in splits:
        splits_by.setdefault(s["symbol"], []).append(s)
    days = list(t["close"].index)
    todo = [d for d in days[-HISTORY_DAYS:] if fill or d not in scored or d == days[-1]]
    with db.session() as con:
        saved = {(r[0], r[1]): r[2] for r in con.execute("SELECT symbol, date, indication FROM scores WHERE date>=?", (todo[0],))} if fill else {}
    traded = ind["volume20"] * ind["close"]

    with db.session() as con:
        earlier = db.value(con, "SELECT MAX(date) FROM scores WHERE date<?", (todo[0],))
        before = dict(con.execute("SELECT symbol, indication FROM scores WHERE date=?", (earlier,)).fetchall()) if earlier else {}
    snapshots, history = [], []
    for day in todo:
        table = _table(stocks, day, ind["close"].loc[day], mom.loc[day], points_by, splits_by, shares)
        for symbol, row in table.iterrows():
            score = indication.overall(row["quality"], row["valuation"], row["momentum"], weights)
            s200 = ind["sma200"].at[day, symbol] if symbol in ind["sma200"] else float("nan")
            above = None if pd.isna(s200) or pd.isna(row["price"]) else bool(row["price"] > s200)
            value = traded.at[day, symbol] if symbol in traded else float("nan")
            thin = bool(pd.isna(value) or value < indication.THIN)
            # without a price trend (a new listing) or company results, half the picture is missing
            held = thin or row["series"] == "BZ" or bool(row["one_time"]) or bool(row["odd_year"]) or bool(pd.isna(row["momentum"]) or pd.isna(row["quality"]))
            if (symbol, day) in saved and day != days[-1]:
                before[symbol] = saved[symbol, day]
                continue
            level = before[symbol] = indication.decide(score, row["quality"], above, before.get(symbol), held)
            history.append((symbol, day, *(_clean(row[k]) for k in ("quality", "valuation", "momentum")), score, level, above, held))
            if day == days[-1]:
                snapshots.append(_snapshot(symbol, row, score, level, day, ind, t, demerged.get(symbol), thin, _clean(value)))
    with db.session() as con:
        con.executemany("INSERT OR REPLACE INTO scores(symbol,date,quality,valuation,momentum,overall,indication,above_200,held) VALUES(?,?,?,?,?,?,?,?,?)", history)
        con.execute("DELETE FROM snapshots")
        con.executemany("INSERT INTO snapshots VALUES(?,?,?)", snapshots)
        db.set_setting(con, "scored_at", time.time_ns())
    from . import track  # here, because it uses this module
    with db.session() as con:
        track.keep(con)
    log.info("scored %d days, %d stocks, up to %s", len(todo), len(snapshots), days[-1])
    return days[-1]


def _table(stocks, day, closes, momenta, points_by, splits_by, shares) -> pd.DataFrame:
    rows = []
    for s in stocks:
        price = closes.get(s["symbol"])
        price = None if price is None or pd.isna(price) else float(price)
        f = scores.facts(points_by.get(s["symbol"], []), splits_by.get(s["symbol"], []), price or 0.0,
                         s["industry"], date.fromisoformat(day), shares.get(s["symbol"]))
        if price is None:
            f.update(market_cap=None, pe=None, pb=None, one_time=False)
        q, _ = scores.quality(f)
        rows.append({**s, **f, "core": bool(s["in_nifty500"]), "price": price, "quality": q, "momentum": momenta.get(s["symbol"])})
    table = pd.DataFrame(rows).set_index("symbol")
    for col in ("pe", "pb", "roe", "roce", "debt_equity", "quality", "momentum", "price"):
        table[col] = pd.to_numeric(table[col])
    return scores.valuation(table)


KEEP = ["name", "industry", "isin", "series", "in_nifty50", "in_nifty500", "lender", "price", "quality", "valuation", "momentum", "pe", "pb", "roe",
        "roa", "roce", "debt_equity", "interest_cover", "cash_conversion", "equity_assets", "market_cap", "sales_growth",
        "profit_growth", "sales_yoy", "profit_yoy", "loss", "one_time", "odd_year", "negative_equity", "converted", "profit_basis", "results_date", "results_old",
        "peer_pe", "peer_pb", "peer_roe", "peer_roce", "peer_debt_equity"]


def _snapshot(symbol, row, score, level, day, ind, t, demerged, thin, traded) -> tuple:
    m = {k: _clean(row.get(k)) for k in KEEP}
    m.update(thin=thin, traded=traded, in_nifty500=bool(m["in_nifty500"]))
    m["demerged"] = demerged if demerged and (date.fromisoformat(day) - date.fromisoformat(demerged)).days < 400 else None
    m.update(symbol=symbol, date=day, overall=_clean(score), indication=level, in_nifty50=bool(m["in_nifty50"]),
             loss=bool(m["loss"]), one_time=bool(m["one_time"]), odd_year=bool(m["odd_year"]), lender=bool(m["lender"]), results_old=bool(m["results_old"]), converted=bool(m["converted"]))
    if symbol in ind["close"]:
        closes = t["close"][symbol].dropna()
        for k in ("sma50", "sma200", "rsi", "macd", "high52", "up_volume", "volume20",
                  "ret1m", "ret3m", "ret6m", "ret12m", "vs_ret3m", "vs_ret6m", "vs_ret12m"):
            m[k] = _clean(ind[k].at[day, symbol])
        m["low52"] = _clean(t["low"][symbol].iloc[-250:].min())
        price = m["price"]
        m["change_pct"] = _clean((closes.iloc[-1] / closes.iloc[-2] - 1) * 100) if len(closes) > 1 and closes.index[-1] == day else None
        m["week_pct"] = _clean((closes.iloc[-1] / closes.iloc[-6] - 1) * 100) if len(closes) > 5 else None
        m["month_pct"] = _clean((closes.iloc[-1] / closes.iloc[-22] - 1) * 100) if len(closes) > 21 else None
        if price:
            m["from_high"] = _clean(price / m["high52"] - 1) if m["high52"] else None
            m["above_200"] = _clean(price / m["sma200"] - 1) if m["sma200"] else None
            m["above_50"] = _clean(price / m["sma50"] - 1) if m["sma50"] else None
        delivery = t["delivery_pct"][symbol].dropna()
        m["delivery"] = _clean(delivery.iloc[-1]) if len(delivery) and delivery.index[-1] == day else None
        m["delivery_avg"] = _clean(delivery.iloc[-21:-1].mean()) if len(delivery) > 10 else None
        m["spark"] = [round(float(x), 2) for x in closes.iloc[-60:]]
    m["for"], m["against"] = indication.reasons(m)
    return symbol, day, json.dumps(m)


def reweigh(weights: dict) -> None:
    """Apply new score weights to the whole saved history, so old and new days stay comparable."""
    with db.session() as con:
        db.set_setting(con, "weights", weights)
        updates, before = [], {}
        for x in db.rows(con, "SELECT * FROM scores ORDER BY date"):
            score = indication.overall(x["quality"], x["valuation"], x["momentum"], weights)
            level = before[x["symbol"]] = indication.decide(
                score, x["quality"], None if x["above_200"] is None else bool(x["above_200"]), before.get(x["symbol"]), bool(x["held"]))
            updates.append((score, level, x["symbol"], x["date"]))
        con.executemany("UPDATE scores SET overall=?, indication=? WHERE symbol=? AND date=?", updates)
        for m in snapshots(con):
            new = db.one(con, "SELECT overall, indication FROM scores WHERE symbol=? AND date=?", (m["symbol"], m["date"]))
            if new:
                con.execute("UPDATE snapshots SET data=? WHERE symbol=?", (json.dumps({**m, **new}), m["symbol"]))
        db.set_setting(con, "scored_at", time.time_ns())


_read: dict = {"key": None, "list": []}
NEW = {"in_nifty500": True, "thin": False, "series": "EQ"}  # facts that data saved by an earlier version does not have yet


def snapshots(con) -> list[dict]:
    """Every stock's latest facts. Kept in memory until the next scoring; callers must not change them."""
    at = db.get_setting(con, "scored_at")
    key = (str(config.DB_PATH), at)
    if at is None or _read["key"] != key:
        _read.update(key=key, list=[{**NEW, **json.loads(r[0])} for r in con.execute("SELECT data FROM snapshots")])
    return _read["list"]


def snapshot(con, symbol: str) -> dict | None:
    r = db.value(con, "SELECT data FROM snapshots WHERE symbol=?", (symbol,))
    return {**NEW, **json.loads(r)} if r else None
