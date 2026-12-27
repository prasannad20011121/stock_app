import json
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from app import config
from app.services import backup, publish, scoring, track

from .conftest import add_prices, add_stock
from .test_app import client, ready  # noqa: F401  (RISER and FALLER, already scored)


@pytest.fixture
def at(monkeypatch):
    def go(when):
        monkeypatch.setattr(config, "now_ist", lambda: datetime.fromisoformat(when + ":00+05:30"))
    return go


def score(store, day, **levels):
    with store.session() as con:
        for s, level in levels.items():
            con.execute("INSERT OR REPLACE INTO scores(symbol,date,indication,overall) VALUES(?,?,?,50)", (s, day, level))
        track.keep(con)


def saved(store):
    with store.session() as con:
        return [tuple(r) for r in con.execute("SELECT date, symbol, was, indication FROM calls ORDER BY date, symbol")], {r[0]: r[1] for r in con.execute("SELECT * FROM call_days")}


# ---- the app's own record ----
def test_only_changes_are_saved_and_never_changed_later(store, at):
    for s in ("AAA", "BBB"):
        add_stock(s, isin=s)
    at("2026-12-28T19:00")
    score(store, "2026-12-28", AAA="Neutral", BBB="Strong")
    score(store, "2026-12-28", AAA="Positive", BBB="Strong")  # the same evening, after new company results
    at("2026-12-29T19:00")
    score(store, "2026-12-29", AAA="Positive", BBB="Weak")
    first = [("2026-12-28", "AAA", None, "Positive"), ("2026-12-28", "BBB", None, "Strong"), ("2026-12-29", "BBB", "Strong", "Weak")]
    assert saved(store) == (first, {"2026-12-28": 1, "2026-12-29": 1})
    at("2026-12-30T10:00")
    score(store, "2026-12-29", AAA="Avoid", BBB="Avoid")  # worked out again the next day, for example with other weights
    score(store, "2026-12-28", AAA="Avoid")
    assert saved(store)[0] == first
    score(store, "2026-12-30", AAA="Avoid", BBB="Weak")
    assert saved(store)[0] == first + [("2026-12-30", "AAA", "Positive", "Avoid")]


def test_days_filled_in_later_are_marked(store, at):
    add_stock("AAA", isin="A")
    at("2026-12-27T12:00")  # Sunday: Thursday's indications are the newest, and were seen
    with store.session() as con:
        for d in ("2026-12-22", "2026-12-23", "2026-12-24"):
            con.execute("INSERT INTO scores(symbol,date,indication) VALUES('AAA',?,'Neutral')", (d,))
        track.keep(con)
    assert saved(store)[1] == {"2026-12-22": 0, "2026-12-23": 0, "2026-12-24": 1}


def test_scoring_saves_the_record_and_new_weights_do_not_touch_it(client, ready):  # noqa: F811
    before = saved(ready)
    assert len(before[1]) == scoring.HISTORY_DAYS and {r[1] for r in before[0]} == {"RISER", "FALLER"}
    client.put("/api/settings/weights", json={"momentum": 100, "quality": 0, "valuation": 0})
    assert saved(ready) == before


# ---- the test on the past ----
def test_the_last_trading_day_of_each_week():
    days = ["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-24", "2026-12-28", "2026-12-31", "2027-01-01", "2027-01-04"]
    assert track._weekly(days, "2026-12-18") == ["2026-12-18", "2026-12-24", "2027-01-01", "2027-01-04"]


def past(store):
    with store.session() as con:
        calls, *_ = track.past_calls(con)
    return {(r.date, r.symbol): r.level for r in calls.itertuples()}


def test_the_past_never_knows_the_future(ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(track, "START", "2025-06-01")
    with ready.session() as con:  # an official share count would stay the same anyway
        con.execute("DELETE FROM financials WHERE as_of='2026-03-31'")
    before, day = past(ready), "2026-01-30"
    early = {k: v for k, v in before.items() if k[0] <= day}
    assert len(early) > 20 and {v for k, v in early.items() if k[1] == "RISER"} & {"Strong", "Positive"}
    with ready.session() as con:
        con.execute("UPDATE prices SET close=close*0.2, high=high*0.2, low=low*0.2, open=open*0.2 WHERE date>? AND symbol='RISER'", (day,))
        # a terrible year that ended on 31 December, published up to 60 days later
        con.executemany("INSERT INTO financials VALUES('RISER','A','2025-12-31',?,?)", [("NetIncome", -9e9), ("StockholdersEquity", -1e9), ("OperatingRevenue", 1.0)])
    after = past(ready)
    assert {k: v for k, v in after.items() if k[0] <= day} == early
    assert after != before  # but later weeks do change


def frame(levels, moves, days=140, seed=1):
    """Shares that move by a fixed percent a day, with some noise. levels and moves are per share."""
    rng, dates = np.random.default_rng(seed), [d.date().isoformat() for d in pd.bdate_range("2026-01-01", periods=days)]
    steps = np.array(moves) / 100 + rng.normal(0, 0.004, (days, len(moves)))
    names = [f"S{i}" for i in range(len(moves))]
    close = pd.DataFrame(100 * np.cumprod(1 + steps, axis=0), index=dates, columns=names)
    calls = pd.DataFrame([(d, n, lv, True) for d in track._weekly(dates, "") for n, lv in zip(names, levels)], columns=["date", "symbol", "level", "core"])
    return calls, close, pd.Series(100.0, index=dates)


def test_a_real_difference_is_found_and_measured():
    calls, close, market = frame(["Strong"] * 20 + ["Weak"] * 20, [0.10] * 20 + [-0.10] * 20)
    m = track.measure(calls, close, market)["week"]
    s, w = m["levels"]["Strong"], m["levels"]["Weak"]
    assert s["versus"] == pytest.approx(0.5, abs=0.12) and w["versus"] == pytest.approx(-0.5, abs=0.12) and s["sure"] == w["sure"] == 2
    assert m["all"] == pytest.approx(0, abs=0.15) and m["market"] == 0 and s["beat"] > 60 > 40 > w["beat"] and s["count"] == 20 and "Avoid" not in m["levels"]
    assert m["halves"][0]["name"] == "Jan–Jun 2026" and m["halves"][0]["levels"]["Strong"] > 0


def test_luck_is_rarely_called_skill():
    """Forty made-up markets without any skill: at most a few may look like 'some sign', and hardly any 'clear'."""
    found = []
    for seed in range(40):
        calls, close, market = frame(["Strong"] * 12 + ["Weak"] * 12, [0.0] * 24, days=150, seed=seed)
        found += [s["sure"] for h in track.measure(calls, close, market).values() for s in h["sides"].values()]
    assert len(found) == 240 and sum(x > 0 for x in found) < 0.10 * 240 and sum(x == 2 for x in found) < 0.04 * 240


def test_weeks_that_move_together_are_not_counted_as_separate_proof():
    rng = np.random.default_rng(3)
    exact = lambda x: 0.6 + (x - x.mean()) / x.std()  # the same average and the same ups and downs in both
    assert track._chance(exact(rng.normal(size=120)), 1) < 0.001  # 120 separate weeks: more than luck
    assert track._chance(np.repeat(exact(rng.normal(size=10)), 12), 13) > 0.02  # really only ten different results
    assert track._chance(np.full(5, 1.0) + rng.normal(0, 0.01, 5), 1) == 1.0  # too few weeks


def test_it_starts_the_next_day_and_one_wild_share_does_not_decide():
    calls, close, market = frame(["Strong"] * 200 + ["Weak"] * 200, [0.0] * 400, days=20)
    close[:] = 100.0
    day = calls["date"].iloc[0]
    after = close.index[close.index.get_loc(day) + 1]
    close.loc[after:, "S0"] = 1000.0  # it jumped on the next day, before anyone could buy
    m = track.measure(calls[calls["date"] == day], close, market)["week"]
    assert m["levels"]["Strong"]["mean"] == 0
    close.loc[close.index[close.index.get_loc(after) + 1]:, "S1"] = 10000.0
    assert track.measure(calls[calls["date"] == day], close, market)["week"]["levels"]["Strong"]["mean"] < 1


# ---- the words ----
def found(good, warning, beat=46, core=30.0):
    """good and warning are (difference, how often luck does this in 100)."""
    side = lambda s: {"versus": s[0], "chance": s[1], "sure": track._sure(s[1] / 100)}
    return {"all": {"quarter": {"sides": {"good": side(good), "warning": side(warning)}, "levels": {}}, "month": {"levels": {"Strong": {"beat": beat}}}}, "nifty500": {"quarter": {"sides": {"good": side((0.1, core))}}}}


def test_the_verdict_claims_only_what_is_more_than_luck():
    v = track.verdict(found((0.42, 40.0), (-1.8, 2.4)))
    text = [p["text"] for p in v["points"]]
    assert v["title"] == "Partly: the warnings probably helped, the good ratings are not proven" and [p["tone"] for p in v["points"]] == ["good", "bad", "bad", "bad"]
    assert text[0] == "The warnings probably helped. After 3 months, Weak and Avoid shares were 1.8% behind the average share. Luck alone does this in about 2 of 100 cases."
    assert "good ratings are not proven" in text[1] and "about 40 of 100" in text[1] and "46 out of 100" in text[2] and "Nifty 500 alone" in text[3]
    v = track.verdict(found((2.0, 0.2), (-2.5, 0.5), beat=58, core=1.0))
    assert v["title"] == "They helped so far" and all(p["tone"] == "good" for p in v["points"]) and "The good ratings worked" in v["points"][1]["text"]
    v = track.verdict(found((-1.0, 1.0), (0.5, 1.0)))
    assert v["title"] == "There is no clear sign yet that they work" and "did not work" in v["points"][0]["text"] and "ahead of" in v["points"][0]["text"] and "did not work" in v["points"][1]["text"]
    assert track.verdict(found((0.4, 40.0), (-1.8, 9.0)))["title"].startswith("There is no clear sign")
    assert track.verdict(None) is None and track.verdict({"all": None}) is None


# ---- the page ----
def test_changes_show_what_happened_since(client, ready, at):  # noqa: F811
    with ready.session() as con:
        days = [r[0] for r in con.execute("SELECT date FROM prices WHERE symbol='RISER' ORDER BY date")]
        con.execute("DELETE FROM calls")
        con.executemany("INSERT INTO calls(symbol,date,indication,was) VALUES(?,?,?,?)", [("RISER", days[-11], "Strong", "Positive"), ("FALLER", days[-1], "Avoid", "Weak"), ("FALLER", days[-11], "Weak", None), ("RISER", days[-5], "Not enough data", "Strong")])
        con.execute("UPDATE stocks SET in_nifty500=0 WHERE symbol='FALLER'")
    rows = client.get("/api/track/changes?stocks=all").json()
    assert [(r["symbol"], r["was"], r["indication"]) for r in rows] == [("FALLER", "Weak", "Avoid"), ("RISER", "Positive", "Strong")]
    assert rows[0]["change"] is None and rows[0]["then"] is None
    assert rows[1]["change"] == pytest.approx(100 * (1.003 ** 9 - 1)) and 0 < rows[1]["market"] < 2  # from the next day's close
    assert [r["symbol"] for r in client.get("/api/track/changes").json()] == ["RISER"]


def test_the_own_record_waits_for_enough_weeks(client, ready):  # noqa: F811
    d = client.get("/api/track").json()
    assert d["study"] is None and d["verdict"] is None and d["due"] and d["own"]["result"] is None and d["own"]["weeks"] == 0
    with ready.session() as con:
        con.execute("UPDATE call_days SET live=1")
    own = client.get("/api/track").json()["own"]
    assert 4 <= own["weeks"] < track.FEW and own["result"] is None and own["days"] == scoring.HISTORY_DAYS


def test_the_test_is_repeated_when_it_should_be(ready, at):  # noqa: F811
    at("2026-12-27T12:00")
    good = {"version": track.VERSION, "formula": scoring.FORMULA, "weights": config.DEFAULT_WEIGHTS, "made": "2026-12-01T10:00:00+05:30"}
    with ready.session() as con:
        for change, expected in (({}, False), ({"made": "2026-11-20T10:00:00+05:30"}, True), ({"formula": 1}, True), ({"weights": {"momentum": 100, "quality": 0, "valuation": 0}}, True), ({"version": 0}, True)):
            ready.set_setting(con, track.STUDY, {**good, **change})
            assert track.due(con) is expected


def test_a_whole_run_is_saved_and_stays_here(client, ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(track, "GROUP", 1)
    monkeypatch.setattr(track, "START", "2025-06-01")
    seen = []
    out = track.study(lambda done, total: seen.append((done, total)))
    assert out["weeks"] == len(seen) and out["calls"] > 50 and out["all"] is None  # two shares are too few for averages
    d = client.get("/api/track").json()
    assert d["study"]["weeks"] == out["weeks"] and not d["due"] and d["verdict"] is None
    with ready.session() as con:
        assert "track_study" not in json.dumps([publish.results(con), publish.details(con), backup.collect(con)])


def test_prices_are_packed_the_same_way_in_any_order(store):
    for s in ("ZED", "ABC"):
        add_stock(s, isin=s)
    add_prices("ZED", [1, 2, 3], start="2026-01-06")
    add_prices("ABC", [10, 20, 30, 40, 50], start="2026-01-01")
    with store.session() as con:
        t = scoring.price_tables(con)
        few = scoring.price_tables(con, columns=("close",))
    assert list(t["close"].columns) == ["ABC", "ZED"] and list(t["close"].index) == sorted(t["close"].index) and set(few) == {"close", "market"}
    assert t["close"].loc["2026-01-07"].tolist() == [50, 2] and np.isnan(t["close"].at["2026-01-01", "ZED"]) and few["close"].equals(t["close"])


def test_the_app_runs_the_test_by_itself_and_a_problem_is_harmless(ready, monkeypatch):  # noqa: F811
    from app.services import ingest, jobs
    monkeypatch.setitem(jobs._studied, "at", float("-inf"))
    monkeypatch.setattr(ingest, "rest_due", lambda con: {"history": {"RISER"}})
    ran = []
    monkeypatch.setattr(track, "study", lambda progress: ran.append(progress(3, 9)))
    jobs._past_indications()
    assert not ran  # not before all stocks are loaded
    monkeypatch.setattr(ingest, "rest_due", lambda con: {})
    jobs._past_indications()
    assert len(ran) == 1 and ingest.progress["step"] == track.STEP and (ingest.progress["done"], ingest.progress["total"]) == (3, 9)
    assert jobs._studied["at"] > 0  # so a failure is tried again after some hours, not all the time

    def broken(progress):
        raise MemoryError
    monkeypatch.setattr(track, "study", broken)
    jobs._past_indications()
    ingest.step("")
