from datetime import date, datetime

from app import config
from app.analysis.repair import apply_breaks, find_breaks
from app.providers import nse, yahoo
from app.services import ingest, jobs, scoring, track

from .conftest import add_prices, add_stock


def bar(day, o, c, v=100.0):
    return {"date": day, "open": o, "high": max(o, c), "low": min(o, c), "close": c, "volume": v}


def fixed(bars, splits=()):
    changed = {b["date"]: b for b in apply_breaks(bars, find_breaks(bars, list(splits)))}
    return [changed.get(b["date"], b)["close"] for b in bars]


def test_demerger_gap_is_removed_and_traded_value_kept():
    bars = [bar("2026-04-28", 760, 770), bar("2026-04-29", 770, 773.6), bar("2026-04-30", 289.5, 271.55)]  # VEDL
    out = apply_breaks(bars, find_breaks(bars, []))
    assert abs(out[0]["close"] - 289.5) < 0.01
    assert abs(out[0]["close"] * out[0]["volume"] - 773.6 * 100) < 0.01
    assert fixed([{**b} for b in out[::-1]] + bars[2:])[:2] == [out[1]["close"], out[0]["close"]]  # nothing left to fix


def test_split_missing_from_older_history():
    bars = [bar("2025-12-31", 4280, 4279), bar("2026-01-01", 2852.667, 2864.9)]  # TRENT: a later 3-for-2 issue
    assert abs(fixed(bars, [{"date": "2026-06-10", "ratio": 1.5}])[0] - 2852.67) < 0.1


def test_real_crashes_and_bad_opening_prices_are_left_alone():
    yes_bank = [bar("2020-03-05", 36, 36.8), bar("2020-03-06", 33.15, 16.15)]
    bad_open = [bar("2019-02-13", 33, 33.7), bar("2019-02-14", 21.85, 28.85)]
    limit_down = [bar("2024-01-31", 760, 761.2), bar("2024-02-01", 609, 609)]
    for bars in (yes_bank, bad_open, limit_down):
        assert find_breaks(bars, []) == []


def daily(day, prev, o, c):
    return {day: {"KOTAKBANK": {"series": "EQ", "prev_close": prev, "open": o, "high": max(o, c), "low": min(o, c), "close": c, "volume": 10.0, "delivery_pct": 55.0}}}


def setup_days(store, monkeypatch, files, now, history=None):
    add_stock()
    calls = []
    monkeypatch.setattr(config, "now_ist", lambda: now)
    monkeypatch.setattr(nse, "daily_file", lambda d: files.get(d))

    def fake_history(symbol, span="10y"):
        calls.append(symbol)
        if history is None:
            raise yahoo.NotFound(symbol)
        return history
    monkeypatch.setattr(yahoo, "history", fake_history)
    return calls


def test_split_day_and_holiday(store, monkeypatch):
    """KOTAKBANK split 5 for 1 on 14 January 2026, and 15 January was a holiday."""
    split = daily("2026-01-14", 2132.6, 426.0, 421.0)
    files = {date(2026, 1, 14): split, date(2026, 1, 15): split, date(2026, 1, 16): daily("2026-01-16", 421.0, 424.0, 418.2)}
    calls = setup_days(store, monkeypatch, files, datetime(2026, 1, 16, 20, 0, tzinfo=config.IST),
                       history=([("2026-01-12", 426, 428, 421, 426.66, 50.0), ("2026-01-13", 425, 429, 424, 426.52, 50.0)], [("2026-01-14", 5.0)]))
    with store.session() as con:
        store.set_setting(con, "nse_last", "2026-01-13")
        con.execute("INSERT INTO prices VALUES('KOTAKBANK','2026-01-13',2126.9,2144.4,2120,2132.6,10,50)")
    assert ingest.catch_up_daily() == 2
    with store.session() as con:
        got = [(r["date"], round(r["close"], 1)) for r in store.rows(con, "SELECT date, close FROM prices ORDER BY date")]
        assert store.get_setting(con, "nse_last") == "2026-01-16"
    assert got == [("2026-01-12", 426.7), ("2026-01-13", 426.5), ("2026-01-14", 421.0), ("2026-01-16", 418.2)]
    assert calls == ["KOTAKBANK"]


def test_split_is_fixed_even_when_yahoo_fails(store, monkeypatch):
    setup_days(store, monkeypatch, {date(2026, 1, 14): daily("2026-01-14", 2132.6, 426.0, 421.0)}, datetime(2026, 1, 14, 20, 0, tzinfo=config.IST))
    with store.session() as con:
        store.set_setting(con, "nse_last", "2026-01-13")
        con.execute("INSERT INTO prices VALUES('KOTAKBANK','2026-01-13',2126.9,2144.4,2120,2132.6,10,50)")
    ingest.catch_up_daily()
    with store.session() as con:
        assert round(store.value(con, "SELECT close FROM prices WHERE date='2026-01-13'"), 1) == 426.0


def test_split_size_is_checked_against_nse(store, monkeypatch):
    """Bosch: a split and a bonus on one day. The price fell 20-fold, but Yahoo recorded a 5-for-1 split."""
    add_stock("BOSCHLTD", "Automobile and Auto Components")
    monkeypatch.setattr(nse, "daily_file", lambda d: {"2026-12-23": {"BOSCHLTD": {"prev_close": 54735.0}}})
    with store.session() as con:
        con.execute("INSERT INTO prices VALUES('BOSCHLTD','2026-12-22',2830,2877,2736.75,2736.75,10,50)")
        con.execute("INSERT INTO splits(symbol,date,ratio) VALUES('BOSCHLTD','2026-12-23',5)")
        con.execute("INSERT INTO financials VALUES('BOSCHLTD','Q','2026-09-30','OrdinarySharesNumber',29500000)")
    assert ingest.check_splits() == 1 and ingest.check_splits() == 0
    with store.session() as con:
        ingest.save_history(con, "BOSCHLTD", [], [("2026-12-23", 5.0)])  # a later reload must not undo it
        assert store.value(con, "SELECT ratio FROM splits") == 20.0


def test_existing_prices_are_not_overwritten_by_unadjusted_ones(store, monkeypatch):
    setup_days(store, monkeypatch, {}, datetime(2026, 1, 16, 20, 0, tzinfo=config.IST))
    with store.session() as con:
        con.execute("INSERT INTO prices VALUES('KOTAKBANK','2026-01-13',425,429,424,426.52,50,NULL)")
        assert ingest.apply_daily(con, "2026-01-13", daily("2026-01-13", 2133.3, 2126.9, 2132.6)["2026-01-13"], ["KOTAKBANK"]) == []
        r = store.one(con, "SELECT * FROM prices")
    assert (r["close"], r["delivery_pct"]) == (426.52, 55.0)


def test_app_does_not_keep_asking_on_a_holiday(store, monkeypatch):
    old = daily("2026-12-24", 420, 421, 421)
    setup_days(store, monkeypatch, {date(2026, 12, 25): old, date(2026, 12, 26): old}, datetime(2026, 12, 26, 22, 0, tzinfo=config.IST))
    with store.session() as con:
        store.set_setting(con, "nse_last", "2026-12-24")
        con.execute("INSERT INTO snapshots VALUES('KOTAKBANK','2026-12-24','{}')")
        con.execute("INSERT INTO fetches(symbol,kind,ok_at) VALUES('KOTAKBANK','financials','2026-12-24T10:00:00+05:30')")
        store.set_setting(con, "universe_all", config.ALL_STOCKS)
        store.set_setting(con, "formula", scoring.FORMULA)
        store.set_setting(con, "reports_read", "2026-12-24")
        store.set_setting(con, track.STUDY, {"version": track.VERSION, "formula": scoring.FORMULA, "weights": config.DEFAULT_WEIGHTS, "made": "2026-12-20T10:00:00+05:30"})
        con.execute("UPDATE stocks SET business='Banks'")
    assert jobs.behind()
    assert ingest.catch_up_daily() == 0
    assert not jobs.behind()


def test_todays_moving_price_is_not_saved_as_a_close(store, monkeypatch):
    add_stock()
    monkeypatch.setattr(config, "now_ist", lambda: datetime(2026, 12, 24, 11, 0, tzinfo=config.IST))
    with store.session() as con:
        ingest.save_history(con, "KOTAKBANK", [("2026-12-23", 1, 1, 1, 1.0, 5), ("2026-12-24", 1, 1, 1, 1.1, 5)], [])
        assert [r["date"] for r in store.rows(con, "SELECT date FROM prices")] == ["2026-12-23"]


def test_add_prices_helper_skips_weekends(store):
    assert add_prices("X", [1, 1, 1, 1]) == ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-06"]
