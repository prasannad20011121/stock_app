import json
import time
from datetime import datetime

import pytest

from app import config
from app.providers import nse_live, upstox
from app.services import live, publish

from .conftest import add_stock

# kept before the tests replace nse_live.prices; the reply below was copied from NSE's server on 26 December 2026
REPLY = json.dumps({"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text", "text": json.dumps({
    "updatedAt": "2026-12-26T15:35:27.395663494Z", "stock": {"type": "CM", "symbol": "TCS", "series": "EQ", "openPrice": 2506.0, "preClosePrice": 2500.0,
                                                               "lastTradedPrice": 2474.9, "perChange": -1.0, "latestTimestamp": "2026-12-24 16:00:28"}})}], "isError": False}})


def test_nse_reply():
    p = nse_live.parse(REPLY)
    assert p["price"] == 2474.9 and p["change_pct"] == pytest.approx(-1.004, abs=0.001) and p["time"] == "2026-12-24T16:00:28+05:30"
    assert nse_live.parse("event: message\ndata: " + REPLY + "\n\n") == p
    missing = json.dumps({"result": {"content": [{"type": "text", "text": "{\"error\":\"Symbol 'X' not found\"}"}], "isError": False}})
    assert nse_live.parse(missing) is None
    with pytest.raises(ValueError):
        nse_live.parse('{"jsonrpc":"2.0","id":1,"error":{"code":-32000,"message":"busy"}}')


@pytest.fixture
def day(store, monkeypatch):
    """Thursday 24 December 2026, with a clock the test can move and NSE answering for every stock it is asked for."""
    for s in ("TCS", "INFY", "SBIN"):
        add_stock(s, "Information Technology", "INE" + s)
    asked = []

    class Day:
        now = datetime(2026, 12, 24, 11, 0, tzinfo=config.IST)
        stamp = "2026-12-24T10:58:00+05:30"

    def answer(symbols):
        asked.append(symbols)
        return {s: {"price": 100.0 + len(asked), "change_pct": 1.0, "time": Day.stamp} for s in symbols}
    monkeypatch.setattr(config, "now_ist", lambda: Day.now)
    monkeypatch.setattr(config, "market_is_open", lambda m=None: config.MARKET_OPEN <= Day.now.time() <= config.MARKET_CLOSE)
    monkeypatch.setattr(nse_live, "prices", answer)
    Day.asked = asked
    return Day


def test_without_a_key_nse_is_used_once_a_minute_for_each_stock(day, store, monkeypatch):
    with store.session() as con:
        con.execute("INSERT INTO watchlist VALUES('INFY','','2026-01-01')")
    assert live.get(["TCS"]) == {"enabled": True, "source": "nse", "market_open": True, "error": None, "prices": {}}
    live.poll()
    live.poll()
    assert day.asked == [["TCS", "INFY"]]  # the stock on screen first; SBIN is not followed by anyone
    assert live.get(["TCS"])["prices"]["TCS"] == {"price": 101.0, "change_pct": 1.0, "time": day.stamp}
    later = time.monotonic() + 61
    monkeypatch.setattr(time, "monotonic", lambda: later)
    live.poll()
    assert len(day.asked) == 2


def test_unknown_names_are_never_sent(day):
    live.get(["TCS", "../../x", "NOPE"])
    live.poll()
    assert day.asked == [["TCS"]]


def test_no_more_than_thirty_stocks(day, store):
    names = [f"S{i}" for i in range(50)]
    for n in names:
        add_stock(n, "Chemicals", n)
    live.get(names)
    assert live.poll() == 30


def test_yesterdays_price_is_not_shown_as_todays(day):
    day.now, day.stamp = datetime(2026, 12, 25, 9, 17, tzinfo=config.IST), "2026-12-24T16:00:28+05:30"
    live.get(["TCS"])
    live.poll()
    assert live.get(["TCS"])["prices"] == {} and live.state["holiday"] is None  # too early to call it a holiday
    live._asked.clear()
    day.now = datetime(2026, 12, 25, 10, 0, tzinfo=config.IST)
    live.poll()
    out = live.get(["TCS"])
    assert out["prices"] == {} and out["market_open"] is False


def test_todays_last_price_stays_until_the_official_close_arrives(day, store, monkeypatch):
    live.get(["TCS"])
    live.poll()
    day.now = datetime(2026, 12, 24, 17, 0, tzinfo=config.IST)
    later = time.monotonic() + 5000
    monkeypatch.setattr(time, "monotonic", lambda: later)
    assert live.get(["TCS"])["prices"]["TCS"]["price"] == 101.0
    with store.session() as con:
        store.set_setting(con, "nse_last", "2026-12-24")
    assert live.get(["TCS"])["prices"] == {}


def test_old_prices_are_dropped_while_the_market_is_open(day, monkeypatch):
    live.get(["TCS"])
    live.poll()
    later = time.monotonic() + 300
    monkeypatch.setattr(time, "monotonic", lambda: later)
    assert live.get(["TCS"])["prices"] == {}


def test_upstox_is_used_when_there_is_a_key_and_nse_takes_over_if_it_expires(day, monkeypatch):
    monkeypatch.setattr(config, "UPSTOX_TOKEN", "x")
    monkeypatch.setattr(upstox, "prices", lambda isins: {s: {"price": 5.0, "change_pct": 0.0, "volume": 1} for s in isins})
    live.get(["TCS"])
    live.poll()
    assert live.get(["TCS"])["source"] == "upstox" and live.get(["TCS"])["prices"]["TCS"]["price"] == 5.0 and not day.asked
    live.state["key_failed"] = time.monotonic()
    live._asked.clear()
    live.poll()
    assert live.get(["TCS"])["source"] == "nse" and day.asked == [["TCS"]]


def test_can_be_turned_off(day, monkeypatch):
    monkeypatch.setattr(config, "NSE_LIVE", False)
    assert live.get(["TCS"])["enabled"] is False and live.poll() == 0 and not day.asked


def test_todays_prices_never_reach_the_online_page_or_the_database(day, store):
    live.get(["TCS"])
    live.poll()
    with store.session() as con:
        con.execute("INSERT INTO snapshots VALUES('TCS','2026-12-23',?)", (json.dumps({"symbol": "TCS", "date": "2026-12-23", "price": 90.0, "indication": "Neutral"}),))
        assert publish.results(con)["stocks"][0]["price"] == 90.0
        assert store.value(con, "SELECT COUNT(*) FROM prices") == 0
