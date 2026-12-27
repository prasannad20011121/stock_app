from datetime import datetime

import httpx
import pytest

from app import config
from app.providers import yahoo
from app.services import intraday

from .test_app import client, ready  # noqa: F401  (RISER and FALLER, already scored)


@pytest.fixture(autouse=True)
def empty():
    intraday._saved.clear()


def bars(*days):
    """[(day, first price, last price)] as four bars each."""
    out = []
    for day, first, last in days:
        start = int(datetime.fromisoformat(day + "T09:15:00+05:30").timestamp())
        for i in range(4):
            p = first + (last - first) * i / 3
            out.append({"time": start + i * 900, "day": day, "open": p, "high": p * 1.01, "low": p * 0.99, "close": p, "volume": 10})
    return out


def test_reading_yahoos_answer():
    ts = [1798083900, 1798084200, 1798084500, 1798084800]  # 24 Dec 2026, from 09:15 in India
    payload = {"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"open": [10, None, 11, None], "high": [12, None, 10.5, None], "low": [9, None, 11, None], "close": [11, None, 11.5, 11.4], "volume": [5, None, 7, None]}]}}]}}
    got = yahoo.parse_within_day(payload)
    assert [(b["time"], b["open"], b["high"], b["low"], b["close"], b["volume"]) for b in got] == [(ts[0], 10, 12, 9, 11, 5), (ts[2], 11, 11.5, 11, 11.5, 7), (ts[3], 11.4, 11.4, 11.4, 11.4, 0)]
    assert {b["day"] for b in got} == {"2026-12-24"} and datetime.fromtimestamp(ts[0], config.IST).strftime("%H:%M") == "09:15"
    assert yahoo.parse_within_day({"chart": {"result": None}}) == [] and yahoo.parse_within_day({"chart": {"result": [{"meta": {}, "indicators": {"quote": [{}]}}]}}) == []


def test_days_before_a_split_are_corrected():
    # Bosch, 4 for 1 in Yahoo's prices within the day; and Shivalik, 3 for 1
    bosch = intraday.correct(bars(("2026-12-21", 11770, 11318), ("2026-12-22", 11268, 11304), ("2026-12-23", 2890, 3270), ("2026-12-24", 3090, 2900)),
                             {"2026-12-21": 2830.0, "2026-12-22": 2736.75, "2026-12-23": 3270.0, "2026-12-24": 2900.0})
    first = {b["day"]: b["open"] for b in reversed(bosch)}
    assert first == {"2026-12-21": pytest.approx(11770 / 4), "2026-12-22": pytest.approx(11268 / 4), "2026-12-23": 2890, "2026-12-24": 3090}
    shivalik = intraday.correct(bars(("2026-12-21", 1261.6, 1134), ("2026-12-24", 395.7, 385.4)), {"2026-12-21": 378.0, "2026-12-24": 385.4})
    assert shivalik[0]["open"] == pytest.approx(1261.6 / 3) and shivalik[0]["high"] == pytest.approx(1261.6 * 1.01 / 3) and shivalik[-1]["close"] == 385.4


@pytest.mark.parametrize("ratio, size", [(0.5, 1 / 2), (0.51, 1 / 2), (0.2421, 1 / 4), (0.3333, 1 / 3), (0.2, 1 / 5), (0.1, 1 / 10), (0.4, 2 / 5), (0.667, 2 / 3), (10.0, 10), (0.05, 1 / 20)])
def test_split_sizes_are_simple_numbers(ratio, size):
    assert intraday._simple(ratio) == pytest.approx(size, rel=0.001 if ratio != 0.05 else 0.06)


def test_a_normal_day_and_a_day_without_a_close_stay_as_they_are():
    b = bars(("2026-12-23", 100, 108), ("2026-12-24", 108, 60))
    assert intraday.correct(b, {"2026-12-23": 107.0}) == b


def test_the_chart_of_one_day(client, monkeypatch):  # noqa: F811
    asked, last = [], client.get("/api/stocks/RISER/prices?span=1M").json()
    day, before = last[-1]["date"], last[-2]["close"]
    monkeypatch.setattr(yahoo, "within_day", lambda *a: asked.append(a) or bars((day, before, last[-1]["close"])))
    d = client.get("/api/stocks/riser/intraday?span=1D").json()
    assert d["minutes"] == 5 and d["before"] == pytest.approx(before) and len(d["bars"]) == 4 and d["bars"][0]["day"] == day
    client.get("/api/stocks/RISER/intraday?span=1D")
    assert asked == [("RISER", "1d", "5m")]  # the second time it comes from memory
    d = client.get("/api/stocks/RISER/intraday?span=1W").json()
    assert d["minutes"] == 15 and d["before"] is None and asked[-1] == ("RISER", "5d", "15m")
    assert client.get("/api/stocks/RISER/intraday?span=2W").status_code == 422 and client.get("/api/stocks/NOPE/intraday").status_code == 404


def test_a_split_today_hides_the_old_close(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(yahoo, "within_day", lambda *a: bars(("2026-12-24", 20, 21)))  # RISER closed above 200
    assert client.get("/api/stocks/RISER/intraday?span=1D").json()["before"] is None


def test_memory_is_short_while_the_market_is_open(client, monkeypatch):  # noqa: F811
    asked, clock = [], [1000.0]
    monkeypatch.setattr(intraday.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(yahoo, "within_day", lambda *a: asked.append(a) or bars(("2026-12-24", 200, 210)))
    for market_open, wait in ((True, 60), (False, 600)):
        intraday._saved.clear()
        asked.clear()
        monkeypatch.setattr(config, "market_is_open", lambda *a, o=market_open: o)
        for step in (0, wait - 1, 2):
            clock[0] += step
            client.get("/api/stocks/RISER/intraday?span=1D")
        assert len(asked) == 2


def test_a_share_yahoo_does_not_have(client, monkeypatch):  # noqa: F811
    def missing(*a):
        raise yahoo.NotFound("RISER")
    monkeypatch.setattr(yahoo, "within_day", missing)
    assert client.get("/api/stocks/RISER/intraday?span=1D").json() == {"bars": [], "minutes": None, "before": None}
    d = client.get("/api/stocks/RISER/intraday?span=1W").json()
    daily = client.get("/api/stocks/RISER/prices?span=1M").json()[-5:]
    assert d["minutes"] is None and [b["day"] for b in d["bars"]] == [b["date"] for b in daily] and "time" not in d["bars"][0]


def test_yahoo_being_busy_is_said_plainly_and_not_remembered(client, monkeypatch):  # noqa: F811
    class Answer:
        def __init__(self, code):
            self.status_code = code

    def no_internet(*a, **k):
        raise httpx.ConnectError("x")
    monkeypatch.setattr(yahoo._client, "get", lambda *a, **k: Answer(429))
    r = client.get("/api/stocks/RISER/intraday?span=1D")
    assert r.status_code == 503 and "busy" in r.json()["detail"] and not intraday._saved
    monkeypatch.setattr(yahoo._client, "get", no_internet)
    assert "internet connection" in client.get("/api/stocks/RISER/intraday?span=1D").json()["detail"]
