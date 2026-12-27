"""Did the indications work? Two answers, kept apart:

1. The app's own record: every indication as it was given, saved once and never changed afterwards.
2. A test on the past: the same rules for every week since June 2024, using only company results that were public
   by then. It has far more weeks, but it is worked out afterwards, so it is never mixed with the first."""
import logging
import time
from datetime import date, datetime, timedelta
from functools import lru_cache

import numpy as np
import pandas as pd

from .. import config, db
from ..analysis import indicators, indication
from ..analysis.indication import LEVELS, NO_DATA
from . import scoring

log = logging.getLogger("track")
VERSION = 1  # raise this when the test itself changes
START = "2024-06-01"  # company results reach back far enough from here
PUBLIC = {"A": 60, "Q": 45}  # days a company may take to publish yearly and quarterly results
HORIZONS = {"week": 5, "month": 21, "quarter": 63}  # trading days
AGAIN = 30  # days after which the test is repeated
FEW = 8  # finished weeks needed before the app's own record, or a half year, gives averages
SIDES = {"good": ("Strong", "Positive"), "warning": ("Weak", "Avoid")}  # judged together, which leaves fewer chances to be fooled
GROUP = 3  # fewer shares than this in one week say nothing
STUDY = "track_study"
STEP = "Checking how past indications did"


# ---- 1. the app's own record ----
def keep(con) -> None:
    """Save the newest indications: only shares whose indication changed, so the record stays small. A day is saved
    again only while it is still that day, because evening updates can score it twice."""
    today = config.now_ist().date()
    last = db.value(con, "SELECT MAX(date) FROM call_days")
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM scores WHERE date>=? ORDER BY date", (last or "",))]
    for d in days:
        if last and d == last and d != today.isoformat():
            continue
        con.execute("DELETE FROM calls WHERE date=?", (d,))
        state = _state(con)
        new = [(r[0], d, r[1], state.get(r[0]), r[2]) for r in con.execute("SELECT symbol, indication, overall FROM scores WHERE date=?", (d,)) if state.get(r[0]) != r[1]]
        con.executemany("INSERT INTO calls(symbol,date,indication,was,overall) VALUES(?,?,?,?,?)", new)
        # days filled in later were not seen by anyone at the time
        live = d == days[-1] and (today - date.fromisoformat(d)).days <= 4
        con.execute("INSERT OR REPLACE INTO call_days VALUES(?,?)", (d, live))


def _state(con, until: str = "9999") -> dict[str, str]:
    return {r[0]: r[1] for r in con.execute("SELECT symbol, indication, MAX(date) FROM calls WHERE date<=? GROUP BY symbol", (until,))}


# ---- 2. the test on the past ----
def _weekly(days: list[str], since: str) -> list[str]:
    """The last trading day of each week."""
    week = lambda d: date.fromisoformat(d).isocalendar()[:2]
    return [d for d, after in zip(days, days[1:] + [None]) if d >= since and (after is None or week(after) != week(d))]


def past_calls(con, progress=lambda done, total: None) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """What the rules would have said each week: (calls, closing prices, the Nifty 500)."""
    stocks = db.rows(con, "SELECT * FROM stocks WHERE active=1")
    since = f"{int(START[:4]) - 1}-04-01"  # the indicators need a year of prices first
    t = scoring.price_tables(con, since=since, columns=("close", "high", "volume"))
    points = pd.read_sql_query("SELECT * FROM financials", con)
    points["public"] = [(date.fromisoformat(d) + timedelta(days=PUBLIC[p])).isoformat() for d, p in zip(points["as_of"], points["period"])]
    splits: dict[str, list] = {}
    for s in db.rows(con, "SELECT * FROM splits"):
        splits.setdefault(s["symbol"], []).append(s)
    shares = {r["symbol"]: (r["date"], r["count"]) for r in db.rows(con, "SELECT * FROM shares")}
    weights = db.get_setting(con, "weights", config.DEFAULT_WEIGHTS)
    weeks = _weekly(list(t["close"].index), START)
    parts: dict[str, list] = {k: [] for k in ("close", "sma200", "momentum", "traded")}
    for i in range(0, t["close"].shape[1], 500):  # a few hundred shares at a time, to use little memory
        some = {k: t[k].iloc[:, i:i + 500] for k in ("close", "high", "volume")}
        ind = indicators.compute(some["close"], some["high"], some["volume"], t["market"])
        for k, table in (("close", ind["close"]), ("sma200", ind["sma200"]), ("momentum", indicators.momentum(ind)), ("traded", ind["volume20"] * ind["close"])):
            parts[k].append(table.loc[weeks])
    at = {k: pd.concat(v, axis=1) for k, v in parts.items()}
    out, before, known, by = [], {}, -1, {}
    for n, day in enumerate(weeks):
        progress(n, len(weeks))
        now = points[points["public"] <= day]
        if len(now) != known:
            known, by = len(now), {s: g.to_dict("records") for s, g in now.groupby("symbol")}
        price, above = at["close"].loc[day], at["close"].loc[day] > at["sma200"].loc[day]
        table = scoring._table(stocks, day, price, at["momentum"].loc[day], by, splits, shares)
        for s, r in table.iterrows():
            if pd.isna(price.get(s)):
                continue
            score = indication.overall(r["quality"], r["valuation"], r["momentum"], weights)
            thin = not at["traded"].at[day, s] >= indication.THIN
            held = thin or bool(r["one_time"]) or bool(r["odd_year"]) or bool(pd.isna(r["momentum"]) or pd.isna(r["quality"]))
            level = before[s] = indication.decide(score, r["quality"], None if pd.isna(at["sma200"].at[day, s]) else bool(above[s]), before.get(s), held)
            if level != NO_DATA and not thin:
                out.append((day, s, level, bool(r["core"])))
        time.sleep(0.02)  # let the pages answer in between
    return pd.DataFrame(out, columns=["date", "symbol", "level", "core"]), t["close"], t["market"]


def _strength(x: np.ndarray, weeks: int) -> np.ndarray:
    """How far the average of each row is from zero, against how much it moves. Results of neighbouring weeks overlap
    and move together, which this allows for (Newey-West)."""
    n, e = x.shape[1], x - x.mean(axis=1, keepdims=True)
    spread = (e * e).mean(axis=1)
    for k in range(1, min(weeks + 2, n)):
        spread = spread + 2 * (1 - k / (weeks + 2)) * (e[:, k:] * e[:, :-k]).sum(axis=1) / n
    return np.abs(x.mean(axis=1)) / np.sqrt(np.maximum(spread, 1e-18) / n)


@lru_cache(maxsize=64)
def _luck(n: int, weeks: int) -> np.ndarray:
    """The strength of made-up records without any skill, with the same length and overlap. With few separate weeks,
    luck looks strong surprisingly often, so results are compared with this and not with a fixed limit."""
    steps = np.random.default_rng(1).normal(size=(4000, n + weeks - 1))
    total = np.cumsum(np.pad(steps, ((0, 0), (1, 0))), axis=1)
    return np.sort(_strength(total[:, weeks:] - total[:, :-weeks], weeks))


def _chance(x: np.ndarray, weeks: int) -> float:
    """How often luck alone would give a difference this strong, from 0 to 1."""
    if len(x) < 12:
        return 1.0
    luck = _luck(len(x), weeks)
    return float(1 - np.searchsorted(luck, _strength(x[None, :], weeks)[0]) / len(luck))


def _sure(chance: float) -> int:
    """2 clear, 1 some sign, 0 could be luck."""
    return 2 if chance < 0.01 else 1 if chance < 0.05 else 0


def measure(calls: pd.DataFrame, close: pd.DataFrame, market: pd.Series) -> dict | None:
    """Average change after each indication, against the average of all rated shares in the same week. It starts at the
    close of the next trading day, because the indication comes out in the evening."""
    prices = close.ffill(limit=5)
    days, column = {d: i for i, d in enumerate(prices.index)}, {s: i for i, s in enumerate(prices.columns)}
    table, index = prices.to_numpy(), market.reindex(prices.index).ffill().to_numpy()
    order = {k: i for i, k in enumerate(LEVELS)}
    weeks = [(d, g["symbol"].map(column).to_numpy(), g["level"].map(order).to_numpy()) for d, g in calls.groupby("date") if d in days]
    out = {}
    for name, ahead in HORIZONS.items():
        rows, sides = [], {k: [] for k in SIDES}
        for d, cols, level in weeks:
            i = days[d] + 1
            if i + ahead >= len(table):
                continue
            with np.errstate(all="ignore"):
                r = table[i + ahead, cols] / table[i, cols] - 1
            good = np.isfinite(r)
            if good.sum() < 5 * GROUP:
                continue
            r, lv = r[good], level[good]
            calm = np.clip(r, *np.quantile(r, [0.01, 0.99]))  # one share that jumps ten times must not decide the average
            m = index[i + ahead] / index[i] - 1
            for side, names in SIDES.items():
                x = np.isin(lv, [order[k] for k in names])
                if x.sum() >= GROUP:
                    sides[side].append(calm[x].mean() - calm.mean())
            for k in range(len(LEVELS)):
                x = lv == k
                if x.sum() >= GROUP:
                    rows.append((d, k, calm[x].mean(), np.median(r[x]), (r[x] > m).mean(), int(x.sum()), calm.mean(), m))
        if not rows:
            continue
        f = pd.DataFrame(rows, columns=["date", "level", "mean", "middle", "beat", "count", "all", "market"])
        f["versus"] = f["mean"] - f["all"]
        f["half"] = [d[:4] + ("a" if d[5:7] <= "06" else "b") for d in f["date"]]
        each, levels, overlap = f.drop_duplicates("date"), {}, int(np.ceil(ahead / 5))
        for k, x in f.groupby("level"):
            chance = _chance(x["versus"].to_numpy(), overlap)
            levels[LEVELS[k]] = {"mean": 100 * x["mean"].mean(), "versus": 100 * x["versus"].mean(), "middle": 100 * x["middle"].mean(), "beat": 100 * x["beat"].mean(),
                                 "ahead": 100 * (x["versus"] > 0).mean(), "count": x["count"].mean(), "chance": 100 * chance, "sure": _sure(chance)}
        halves = [{"name": ("Jan–Jun " if h[4] == "a" else "Jul–Dec ") + h[:4], "weeks": int(g["date"].nunique()), "levels": {LEVELS[k]: 100 * v for k, v in g.groupby("level")["versus"].mean().items()}}
                  for h, g in f.groupby("half") if g["date"].nunique() >= FEW]
        out[name] = {"weeks": len(each), "all": 100 * each["all"].mean(), "market": 100 * each["market"].mean(), "levels": levels, "halves": halves,
                     "sides": {k: {"versus": 100 * float(np.mean(v)), "chance": 100 * (c := _chance(np.array(v), overlap)), "sure": _sure(c)} for k, v in sides.items() if v}}
    return out or None


def due(con) -> bool:
    """True when the test was never made, is old, or was made with other rules or weights."""
    study = db.get_setting(con, STUDY)
    if not study:
        return True
    same = [study["version"], study["formula"], study["weights"]] == [VERSION, scoring.FORMULA, db.get_setting(con, "weights", config.DEFAULT_WEIGHTS)]
    return not same or (config.now_ist() - datetime.fromisoformat(study["made"])).days >= AGAIN


def study(progress=lambda done, total: None) -> dict | None:
    with db.session() as con:
        weights = db.get_setting(con, "weights", config.DEFAULT_WEIGHTS)
        calls, close, market = past_calls(con, progress)
    if calls.empty:
        return None
    out = {"version": VERSION, "formula": scoring.FORMULA, "weights": weights, "made": config.now_ist().isoformat(), "from": calls["date"].min(), "to": calls["date"].max(),
           "weeks": int(calls["date"].nunique()), "calls": len(calls), "all": measure(calls, close, market), "nifty500": measure(calls[calls["core"]], close, market)}
    with db.session() as con:
        db.set_setting(con, STUDY, out)
    log.info("tested %d weeks", out["weeks"])
    return out


# ---- what it means ----
def verdict(found: dict | None) -> dict | None:
    """The result in plain words. It claims only what is more than luck."""
    if not found or not found.get("all") or "quarter" not in found["all"]:
        return None
    long, short = found["all"]["quarter"], found["all"].get("month", {})
    size = lambda x: f"{abs(x):.1f}%"
    luck = lambda s: f"Luck alone does this in about {max(1, round(s['chance']))} of 100 cases"
    good, warning = long["sides"].get("good"), long["sides"].get("warning")
    helped = lambda s, up: bool(s and s["sure"] and (s["versus"] > 0) == up)
    points = []
    if warning:
        behind = f"After 3 months, Weak and Avoid shares were {size(warning['versus'])} {'behind' if warning['versus'] < 0 else 'ahead of'} the average share."
        if helped(warning, False):
            points.append({"tone": "good", "text": f"{'The warnings worked' if warning['sure'] == 2 else 'The warnings probably helped'}. {behind} {luck(warning)}."})
        else:
            points.append({"tone": "bad", "text": f"The warnings are not proven. {behind} {luck(warning)}." if warning["versus"] < 0 else f"The warnings did not work. {behind}"})
    if good:
        ahead = f"After 3 months, Strong and Positive shares were {size(good['versus'])} {'ahead of' if good['versus'] > 0 else 'behind'} the average share."
        if helped(good, True):
            points.append({"tone": "good", "text": f"{'The good ratings worked' if good['sure'] == 2 else 'The good ratings probably helped'}. {ahead} {luck(good)}."})
        else:
            points.append({"tone": "bad", "text": f"The good ratings are not proven. {ahead} {luck(good)}." if good["versus"] > 0 else f"The good ratings did not work. {ahead}"})
    strong = short.get("levels", {}).get("Strong")
    if strong:
        points.append({"tone": "good" if strong["beat"] > 52 else "bad", "text": f"One Strong share alone is close to a coin toss: {strong['beat']:.0f} out of 100 did better than the Nifty 500 after 1 month."})
    core = ((found.get("nifty500") or {}).get("quarter") or {}).get("sides", {})
    if core and not any(s["sure"] for s in core.values()):
        points.append({"tone": "bad", "text": "Among the Nifty 500 alone, the indications made no clear difference."})
    up, down = helped(good, True), helped(warning, False)
    word = lambda s: "helped" if s["sure"] == 2 else "probably helped"
    title = "They helped so far" if up and down else f"Partly: the warnings {word(warning)}, the good ratings are not proven" if down else f"Partly: the good ratings {word(good)}, the warnings are not proven" if up else "There is no clear sign yet that they work"
    return {"title": title, "points": points}


# ---- for the page ----
def changes(con, core: bool, limit: int = 400) -> list[dict]:
    """Every change of indication, newest first, and what the price has done since the next trading day's close."""
    rows = db.rows(con, f"""SELECT c.symbol, s.name, c.date, c.was, c.indication, d.live FROM calls c JOIN stocks s USING(symbol) JOIN call_days d ON d.date=c.date
        WHERE s.active=1 AND c.was IS NOT NULL AND c.was<>? AND c.indication<>?{' AND s.in_nifty500=1' if core else ''} ORDER BY c.date DESC, s.name LIMIT ?""", (NO_DATA, NO_DATA, limit))
    if not rows:
        return []
    first = min(r["date"] for r in rows)
    line = lambda symbol: con.execute("SELECT date, close FROM prices WHERE symbol=? AND date>? ORDER BY date", (symbol, first)).fetchall()
    market, seen = {r[0]: r[1] for r in line(config.NIFTY500)}, {}
    for r in rows:
        if r["symbol"] not in seen:
            seen[r["symbol"]] = line(r["symbol"])
        after = [p for p in seen[r["symbol"]] if p[0] > r["date"]]
        r.update(live=bool(r["live"]), then=after[0][1] if after else None, now=after[-1][1] if after else None, change=None, market=None)
        if len(after) > 1:
            r["change"] = 100 * (after[-1][1] / after[0][1] - 1)
            if market.get(after[0][0]) and market.get(after[-1][0]):
                r["market"] = 100 * (market[after[-1][0]] / market[after[0][0]] - 1)
    return rows


def own_record(con) -> dict:
    """What the app's own record shows so far. Averages appear once there are enough finished weeks."""
    days = [r[0] for r in con.execute("SELECT date FROM call_days WHERE live=1 ORDER BY date")]
    weeks = _weekly(days, "") if days else []
    out = {"since": days[0] if days else None, "days": len(days), "needed": FEW, "weeks": 0, "result": None}
    if not days:
        return out
    trading = [r[0] for r in con.execute("SELECT date FROM prices WHERE symbol=? AND date>=? ORDER BY date", (config.NIFTY500, days[0]))]
    done = [w for w in weeks if sum(d > w for d in trading) > HORIZONS["week"]]
    out["weeks"] = len(done)
    if len(done) < FEW:
        return out
    facts = {m["symbol"]: m for m in scoring.snapshots(con)}
    calls = [(w, s, level, bool(facts[s]["in_nifty500"])) for w in done for s, level in _state(con, w).items() if level != NO_DATA and s in facts and not facts[s]["thin"]]
    close = scoring.price_tables(con, since=days[0], columns=("close",))
    out["result"] = measure(pd.DataFrame(calls, columns=["date", "symbol", "level", "core"]), close["close"], close["market"])
    return out
