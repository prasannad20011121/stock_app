import sqlite3
from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app import config, db
from app.analysis import indication, scores
from app.analysis.industries import UNKNOWN, translate
from app.providers import nse, yahoo
from app.services import ingest, jobs, scoring

from .conftest import add_prices, add_stock
from .test_app import client, ready  # noqa: F401


@pytest.mark.parametrize("sector, industry, expected", [
    ("Technology", "Software—Application", "Information Technology"), ("Technology", "Electronic Components", "Capital Goods"),
    ("Consumer Cyclical", "Auto Parts", "Automobile and Auto Components"), ("Consumer Cyclical", "Textile Manufacturing", "Textiles"),
    ("Consumer Cyclical", "Packaging & Containers", "Capital Goods"), ("Consumer Defensive", "Packaged Foods", "Fast Moving Consumer Goods"),
    ("Basic Materials", "Steel", "Metals & Mining"), ("Basic Materials", "Agricultural Inputs", "Chemicals"), ("Basic Materials", "Building Materials", "Construction Materials"),
    ("Industrials", "Trucking", "Services"), ("Industrials", "Engineering & Construction", "Construction"), ("Industrials", "Metal Fabrication", "Capital Goods"),
    ("Industrials", "Conglomerates", "Diversified"), ("Utilities", "Utilities—Regulated Gas", "Oil Gas & Consumable Fuels"), ("Utilities", "Utilities—Renewable", "Power"),
    ("Communication Services", "Telecom Services", "Telecommunication"), ("Real Estate", "Real Estate—Development", "Realty"), (None, None, UNKNOWN)])
def test_yahoo_industries_become_nse_ones(sector, industry, expected):
    assert translate(sector, industry) == expected


def test_full_list_is_read(monkeypatch):
    head = "SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE, MARKET LOT, ISIN NUMBER, FACE VALUE\n"
    rows = "".join(f"S{i},Company {i} Limited,{'BZ' if i == 7 else 'EQ'},06-OCT-2008,5,1,INE{i},5\n" for i in range(1600)) + "GONE,X,IL,06-OCT-2008,5,1,INE0,5\n"
    monkeypatch.setattr(nse, "_get", lambda url: SimpleNamespace(text=head + rows, raise_for_status=lambda: None))
    got = nse.all_listed()
    assert len(got) == 1600 and got[7] == {"symbol": "S7", "name": "Company 7 Limited", "isin": "INE7", "series": "BZ"}
    monkeypatch.setattr(nse, "_get", lambda url: SimpleNamespace(text=head, raise_for_status=lambda: None))
    with pytest.raises(ValueError):
        nse.all_listed()  # a broken file must not empty the app


def lists(monkeypatch):
    big = {"symbol": "BIG", "name": "Big Ltd.", "industry": "Chemicals", "isin": "I1"}
    mid = {"symbol": "MID", "name": "Mid Ltd.", "industry": "Textiles", "isin": "I2"}
    monkeypatch.setattr(nse, "index_members", lambda size: {50: [big], 500: [big], 750: [big, mid]}[size])
    monkeypatch.setattr(nse, "all_listed", lambda: [{"symbol": s, "name": s, "isin": "I", "series": x} for s, x in (("BIG", "EQ"), ("MID", "EQ"), ("TINY", "BE"))])


def test_every_stock_joins_and_known_industries_are_kept(store, monkeypatch):
    lists(monkeypatch)
    ingest.refresh_universe()
    with store.session() as con:
        got = {r["symbol"]: (r["industry"], r["in_nifty500"], r["series"]) for r in store.rows(con, "SELECT * FROM stocks")}
        assert got == {"BIG": ("Chemicals", 1, "EQ"), "MID": ("Textiles", 0, "EQ"), "TINY": (UNKNOWN, 0, "BE")}
        assert ingest.active_symbols(con) == ["BIG", "MID", "TINY"] and ingest.active_symbols(con, core=False) == ["MID", "TINY"]
        assert ingest.rest_due(con)["business"] == {"BIG", "MID", "TINY"}
        con.execute("UPDATE stocks SET industry='Realty' WHERE symbol='TINY'")
    ingest.refresh_universe()
    with store.session() as con:
        assert store.value(con, "SELECT industry FROM stocks WHERE symbol='TINY'") == "Realty"
    monkeypatch.setattr(config, "ALL_STOCKS", False)
    ingest.refresh_universe()
    with store.session() as con:
        assert ingest.active_symbols(con) == ["BIG"] and ingest.rest_due(con) == {"business": {"BIG"}}


def test_a_database_from_the_first_version_is_upgraded(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "old.db")
    old = sqlite3.connect(tmp_path / "old.db")
    old.executescript("""CREATE TABLE stocks(symbol TEXT PRIMARY KEY, name TEXT NOT NULL, industry TEXT NOT NULL, isin TEXT, in_nifty50 INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1);
        INSERT INTO stocks VALUES('TCS','TCS','IT','I',1,1); CREATE TABLE fetches(symbol TEXT, kind TEXT, ok_at TEXT, error TEXT, PRIMARY KEY(symbol, kind)) WITHOUT ROWID;
        INSERT INTO fetches VALUES('TCS','history','2026-12-26T10:00:00+05:30',NULL);""")
    old.commit()
    old.close()
    db.init()
    db.init()
    with db.session() as con:
        assert db.one(con, "SELECT in_nifty500, series FROM stocks") == {"in_nifty500": 1, "series": "EQ"}
        assert ingest.due(con, "history", None) == []


def test_missing_stocks_are_not_asked_for_every_day(store, monkeypatch):
    add_stock("BIG")
    add_stock("TINY")
    now = datetime(2026, 12, 26, 12, 0, tzinfo=config.IST)
    monkeypatch.setattr(config, "now_ist", lambda: now)
    with store.session() as con:
        con.execute("UPDATE stocks SET in_nifty500=0 WHERE symbol='TINY'")
        for s in ("BIG", "TINY"):
            ingest._note(con, s, "history", "not found")
        assert ingest.due(con, "history", None) == []
        now += timedelta(days=2)
        assert ingest.due(con, "history", None) == ["BIG"]
        now += timedelta(days=15)
        assert ingest.due(con, "history", None) == ["BIG", "TINY"]


# ---- scores ----
def test_small_companies_never_change_the_scores_of_large_ones():
    r = np.random.default_rng(3)
    large = pd.DataFrame({"industry": ["X"] * 8 + ["Y"] * 3, "pe": r.uniform(5, 60, 11), "pb": r.uniform(1, 9, 11), "roe": 0.1, "roce": 0.1, "debt_equity": 0.1, "loss": False, "lender": False, "core": True}, index=[f"L{i}" for i in range(11)])
    small = pd.DataFrame({"industry": ["X", "X", "Y", "Not known"], "pe": [1.0, 500.0, 20.0, 20.0], "pb": [0.1, 50.0, 3.0, 3.0], "roe": 0.9, "roce": 0.9, "debt_equity": 9.0, "loss": False, "lender": False, "core": False}, index=["CHEAP", "DEAR", "Y1", "N1"])
    alone, together = scores.valuation(large), scores.valuation(pd.concat([large, small]))
    pd.testing.assert_frame_equal(alone, together.loc[large.index], check_dtype=False)
    assert together["valuation"]["CHEAP"] == 100 and together["valuation"]["DEAR"] == 0
    assert together["peer_roe"]["CHEAP"] == pytest.approx(0.1)  # the middle of the large ones
    assert together["valuation"]["N1"] == pytest.approx(together["valuation"]["Y1"])  # too few peers: compared with everyone


MCAP = """Trade Date,Symbol,Series,Security Name,Category,Last Trade Date,Face Value(Rs.),Issue Size,Close Price/Paid up value(Rs.),Market Cap(Rs.)
24 DEC 2026,JSWDULUX,EQ,JSW DULUX LIMITED        ,Listed    ,24 DEC 2026,               1.00,         455403140,            251.75,   114647740495.00
24 DEC 2026,SOMEBOND,N1,A BOND,Listed,24 DEC 2026,1000.00,5000,1000.00,5000000.00
"""


def test_official_share_counts_replace_wrong_ones():
    """JSW Dulux: Yahoo's count already included the 10-for-1 split, so correcting it again made the company ten times too large."""
    got = nse.parse_shares(MCAP)
    assert got == {"JSWDULUX": ("2026-12-24", 455403140.0)}
    points = [{"period": "Q", "as_of": "2026-09-30", "metric": "OrdinarySharesNumber", "value": 455403140.0}, {"period": "A", "as_of": "2026-03-31", "metric": "NetIncome", "value": 4e9}]
    split = [{"date": "2026-10-22", "ratio": 10.0}]
    today = datetime(2026, 12, 24).date()
    assert scores.facts(points, split, 251.75, "Chemicals", today)["market_cap"] == pytest.approx(1.146e12, rel=0.01)  # what it was before
    assert scores.facts(points, split, 251.75, "Chemicals", today, got["JSWDULUX"])["market_cap"] == pytest.approx(114647740495, rel=1e-6)
    later = scores.facts(points, split + [{"date": "2026-12-28", "ratio": 2.0}], 125.0, "Chemicals", today, got["JSWDULUX"])
    assert later["market_cap"] == pytest.approx(455403140 * 2 * 125)  # a split after NSE's file still counts


def test_share_counts_are_read_once_a_day_and_problems_are_harmless(store, monkeypatch):
    calls = []
    monkeypatch.setattr(nse, "share_counts", lambda d: calls.append(d) or {"TCS": ("2026-12-24", 5.0)})
    ingest.refresh_shares()
    with store.session() as con:
        store.set_setting(con, "nse_last", "2026-12-24")
    ingest.refresh_shares()
    ingest.refresh_shares()
    assert len(calls) == 1

    def broken(d):
        raise ValueError("bad file")
    monkeypatch.setattr(nse, "share_counts", broken)
    with store.session() as con:
        store.set_setting(con, "nse_last", "2026-12-28")
    ingest.refresh_shares()
    with store.session() as con:
        assert store.value(con, "SELECT count FROM shares WHERE symbol='TCS'") == 5.0


def test_a_one_time_profit_is_not_a_bargain():
    """Kiri Industries, December 2026: a P/E of 0.5 after a court award."""
    points = [{"period": "A", "as_of": "2026-03-31", "metric": "NetIncome", "value": 58e9}]
    f = scores.facts(points, [], 474.0, "Chemicals", datetime(2026, 12, 24).date(), ("2026-12-24", 6.5e7))
    assert f["one_time"] and f["pe"] == pytest.approx(0.53, abs=0.01)
    good, bad = indication.reasons({"price": 474.0, "pe": f["pe"], "peer_pe": 30.0, "one_time": True})
    assert "one-time gain" in bad[0] and not any("below the industry middle" in g for g in good)


def test_one_unusual_year_is_noticed():
    """JSW Dulux: 1,974 crore in the year to March 2026, mostly from a sale, against about 400 crore normally."""
    def company(years, quarters):
        points = [{"period": "A", "as_of": f"{2027 - len(years) + i}-03-31", "metric": "NetIncome", "value": v} for i, v in enumerate(years)]
        points += [{"period": "Q", "as_of": d, "metric": "NetIncome", "value": v} for d, v in zip(("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"), quarters)]
        return scores.facts(points, [], 100.0, "Chemicals", datetime(2026, 12, 24).date())
    assert company([400, 430, 1974], [90, 70, 95, 95])["odd_year"]
    assert not company([400, 430, 520], [130, 130, 140, 150])["odd_year"]
    assert not company([100, 200, 900], [250, 260, 300, 320])["odd_year"]  # fast growth that has lasted
    assert "one-time jump" in indication.reasons({"price": 1.0, "odd_year": True})[1][0]


def test_shares_that_hardly_trade_stop_at_neutral():
    assert indication.decide(90, 90, True, held=True) == "Neutral" and indication.decide(20, 90, True, held=True) == "Avoid"
    bad = indication.reasons({"price": 10.0, "thin": True, "traded": 1.2e6, "series": "BZ"})[1]
    assert "BZ group" in bad[0] and bad[1] == "It hardly trades: about ₹12 lakh a day, so it can be hard to sell"
    assert [indication.traded(x) for x in (45_000, 3e6, 2.5e7)] == ["₹45,000", "₹30 lakh", "₹2 crore"]


def test_a_new_listing_is_not_strong_on_two_scores_alone(store):
    """SRIT and VNL, December 2026: excellent results, but listed too recently to have a price trend."""
    up = small_and_large(store)
    add_prices("TINY", up[:30], start="2026-01-12")
    scoring.recompute()
    with store.session() as con:
        m = scoring.snapshot(con, "TINY")
    assert m["momentum"] is None and m["overall"] >= 60 and m["indication"] == "Neutral"
    assert any("too little price history" in x for x in m["against"])


def small_and_large(store):
    """One large and one small rising stock; the small one trades only a little."""
    up = [100 * 1.004 ** i for i in range(300)]
    add_stock("BIG", "Chemicals")
    add_stock("TINY", "Chemicals")
    add_prices("BIG", up)
    add_prices(config.NIFTY500, [1000.0] * 300)
    with store.session() as con:
        con.execute("UPDATE stocks SET in_nifty500=0 WHERE symbol='TINY'")
        for s in ("BIG", "TINY"):
            for y in range(2022, 2026):
                for k, v in {"NetIncome": 100.0 + y, "OperatingRevenue": 900.0 + y, "StockholdersEquity": 400.0, "TotalAssets": 800.0, "CurrentLiabilities": 100.0, "EBIT": 160.0, "OperatingCashFlow": 2200.0, "OrdinarySharesNumber": 10.0}.items():
                    con.execute("INSERT INTO financials VALUES(?,?,?,?,?)", (s, "A", f"{y}-03-31", k, v))
    return up


def test_late_joiners_get_a_history_and_saved_days_stay(store):
    up = small_and_large(store)
    scoring.recompute()
    with store.session() as con:
        before = con.execute("SELECT * FROM scores WHERE symbol='BIG' ORDER BY date").fetchall()
        con.execute("UPDATE scores SET overall=1.5 WHERE symbol='BIG' AND date=?", (before[3]["date"],))
    add_prices("TINY", up, volume=1000)
    scoring.recompute(fill=True)
    with store.session() as con:
        tiny = store.rows(con, "SELECT * FROM scores WHERE symbol='TINY' AND quality IS NOT NULL AND momentum IS NOT NULL ORDER BY date")
        assert len(tiny) >= 1 and {t["indication"] for t in tiny[-1:]} == {"Neutral"} and tiny[-1]["held"] == 1
        assert store.value(con, "SELECT overall FROM scores WHERE symbol='BIG' AND date=?", (before[3]["date"],)) == 1.5
        m = {x["symbol"]: x for x in scoring.snapshots(con)}
    assert m["TINY"]["thin"] and not m["BIG"]["thin"] and m["TINY"]["overall"] >= 55
    scoring.reweigh({"momentum": 60, "quality": 20, "valuation": 20})
    with store.session() as con:
        assert scoring.snapshot(con, "TINY")["indication"] == "Neutral"  # still held after the weights change


def test_the_backtest_keeps_to_the_nifty_500(store):
    add_prices("TINY", small_and_large(store))
    with store.session() as con:
        assert list(scoring.full_history(con)["close"].columns) == ["BIG"]
        assert list(scoring.price_tables(con)["close"].columns) == ["BIG", "TINY"]


# ---- loading ----
def test_smaller_companies_load_once_and_a_bad_one_does_not_stop_the_rest(store, monkeypatch):
    lists(monkeypatch)
    ingest.refresh_universe()
    asked = []

    def history(symbol, span="10y"):
        asked.append(symbol)
        if symbol == "MID":
            raise yahoo.NotFound(symbol)
        return [("2026-12-23", 10, 11, 9, 10.0, 1e6), ("2026-12-24", 10, 11, 9, 10.5, 1e6)], []
    monkeypatch.setattr(yahoo, "history", history)
    monkeypatch.setattr(yahoo, "fundamentals", lambda s: [("A", "2026-03-31", "NetIncome", 5.0)])
    monkeypatch.setattr(yahoo, "industry", lambda s: ("Basic Materials", "Steel"))
    monkeypatch.setattr(jobs, "prices_behind", lambda: False)
    monkeypatch.setattr(config, "now_ist", lambda: datetime(2026, 12, 26, 12, 0, tzinfo=config.IST))
    jobs._smaller_companies()
    jobs._smaller_companies()
    assert asked == ["MID", "TINY"]
    with store.session() as con:
        assert ingest.rest_due(con) == {} and store.value(con, "SELECT industry FROM stocks WHERE symbol='TINY'") == "Metals & Mining"
        assert {m["symbol"] for m in scoring.snapshots(con)} == {"BIG", "MID", "TINY"}


def test_the_evening_update_goes_first(store, monkeypatch):
    for i in range(30):
        add_stock(f"T{i:02}", "Chemicals")
    with store.session() as con:
        con.execute("UPDATE stocks SET in_nifty500=0")
    monkeypatch.setattr(yahoo, "history", lambda s, span="10y": ([("2026-12-24", 10, 11, 9, 10.5, 1e6)], []))
    monkeypatch.setattr(yahoo, "fundamentals", lambda s: [("A", "2026-03-31", "NetIncome", 5.0)])
    monkeypatch.setattr(jobs, "_prices_first", lambda: True)
    jobs._smaller_companies()
    with store.session() as con:
        assert store.value(con, "SELECT COUNT(*) FROM fetches WHERE kind='history'") == 10  # stopped at the next pause
        assert len(ingest.rest_due(con)["history"]) == 20  # and the rest is still waiting


# ---- pages ----
def test_dashboard_and_screener_can_show_either_list(client, ready):  # noqa: F811
    with ready.session() as con:
        con.execute("UPDATE stocks SET in_nifty500=0 WHERE symbol='FALLER'")
        con.execute("UPDATE prices SET volume=10 WHERE symbol='FALLER'")
    scoring.recompute()
    big, everything = client.get("/api/dashboard").json(), client.get("/api/dashboard?stocks=all").json()
    assert big["total"] == 1 and everything["total"] == 2 and everything["down"] == 1
    assert [m["symbol"] for m in everything["losers"]] == ["RISER"]  # FALLER hardly trades
    rules = {"rules": [{"field": "price", "op": "above", "value": 0}]}
    assert len(client.post("/api/screener/run", json=rules).json()) == 2 and len(client.post("/api/screener/run", json={**rules, "group": "nifty500"}).json()) == 1
    assert client.get("/api/stocks/FALLER").json()["thin"] is True and client.get("/api/status").json()["health"]["smaller"] == 1


def test_pages_work_on_data_saved_by_the_first_version(client, ready):  # noqa: F811
    import json
    with ready.session() as con:
        for m in scoring.snapshots(con):
            old = {k: v for k, v in m.items() if k not in ("in_nifty500", "thin", "series", "traded")}
            con.execute("UPDATE snapshots SET data=? WHERE symbol=?", (json.dumps(old), m["symbol"]))
        db.set_setting(con, "scored_at", 1)
    for path in ("/dashboard", "/dashboard?stocks=all", "/screener", "/status", "/stocks/RISER", "/watchlist"):
        assert client.get("/api" + path).status_code == 200, path


def test_similar_companies(client, ready):  # noqa: F811
    from app.services import peers
    base = {"price": 10.0, "change_pct": 0.0, "ret12m": 0.1, "pb": 1.0, "roe": 0.1, "sales_yoy": 0.1, "overall": 50.0, "indication": "Neutral", "industry": "Healthcare"}
    # name: (line of business, value, thin, P/E)
    made = {"ME": ("Medical Care Facilities", 100, False, 30.0), "NEAR": ("Medical Care Facilities", 120, False, 20.0), "GIANT": ("Medical Care Facilities", 90000, False, 60.0), "SMALL": ("Medical Care Facilities", 60, False, 40.0),
            "QUIET": ("Medical Care Facilities", 101, True, 10.0), "PILLS": ("Drug Manufacturers—General", 100, False, 5.0), "PILLS2": ("Drug Manufacturers—Specialty & Generic", 100, False, 5.0), "ODD": (None, 100, False, None)}
    import json
    with ready.session() as con:
        for s, (kind, value, thin, pe) in made.items():
            con.execute("INSERT INTO stocks(symbol,name,industry,isin,business) VALUES(?,?,'Healthcare','I',?)", (s, s, kind))
            con.execute("INSERT INTO snapshots VALUES(?,'2026-12-24',?)", (s, json.dumps({**base, "symbol": s, "name": s, "market_cap": value, "thin": thin, "pe": pe})))
        db.set_setting(con, "scored_at", 5)
        some = peers.find(con, "ME", most=3)
    got = client.get("/api/stocks/ME/peers").json()
    assert got["group"] == "Hospitals and clinics" and got["total"] == 4
    assert [r["symbol"] for r in got["rows"]] == ["GIANT", "NEAR", "QUIET", "ME", "SMALL"] and [r["symbol"] for r in got["rows"] if r["self"]] == ["ME"]
    assert [r["symbol"] for r in some["rows"]] == ["GIANT", "NEAR", "ME", "SMALL"]  # the one that hardly trades is the first to go
    assert some["middle"]["pe"] == 40.0  # the middle of the others, without the company itself
    pills = client.get("/api/stocks/PILLS/peers").json()
    assert pills["group"] is None and pills["total"] == 7  # only one other medicine maker, so all of Healthcare is used
    assert client.get("/api/stocks/ODD/peers").status_code == 200 and client.get("/api/stocks/NOPE/peers").status_code == 404
    assert peers.label("Drug Manufacturers—General") == peers.label("Drug Manufacturers—Specialty & Generic") and peers.label("Insurance—Life") == "Insurance, Life"
