import json

import pytest
from fastapi.testclient import TestClient

from app.analysis import accounts as A
from app.main import app
from app.providers import yahoo
from app.services import accounts, ingest, scoring

from .test_app import ready  # noqa: F401  two scored stocks

YEAR = {"OperatingRevenue": 1000.0, "OperatingIncome": 150.0, "EBIT": 170.0, "ReconciledDepreciation": 50.0, "InterestExpense": 20.0, "PretaxIncome": 150.0, "TaxProvision": 30.0,
        "NetIncome": 110.0, "NetIncomeIncludingNoncontrollingInterests": 120.0, "CashDividendsPaid": -60.0, "OrdinarySharesNumber": 10.0, "TotalAssets": 900.0, "CurrentLiabilities": 200.0,
        "CurrentAssets": 400.0, "CashCashEquivalentsAndShortTermInvestments": 100.0, "StockholdersEquity": 500.0, "CapitalStock": 10.0, "TotalDebt": 100.0, "NetPPE": 300.0,
        "ConstructionInProgress": 40.0, "GoodwillAndOtherIntangibleAssets": 60.0, "Inventory": 80.0, "CostOfRevenue": 800.0, "AccountsPayable": 160.0, "AccountsReceivable": 100.0,
        "OperatingCashFlow": 130.0, "InvestingCashFlow": -70.0, "FinancingCashFlow": -50.0, "ChangesInCash": 10.0, "FreeCashFlow": 90.0}
QUARTER = {"OperatingRevenue": 300.0, "OperatingIncome": 45.0, "ReconciledDepreciation": 12.0, "InterestExpense": 5.0, "PretaxIncome": 44.0, "TaxProvision": 11.0, "NetIncome": 33.0}
QUARTERS = ["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]


def data(years=None, quarters=None):
    return {"A": years if years is not None else {"2025-03-31": {**YEAR, "OperatingRevenue": 800.0}, "2026-03-31": YEAR}, "Q": quarters or {}}


def build(d=None, lender=False, splits=(), now=10.0):
    return A.build(d or data(), lender, list(splits), now)


def line(table, name):
    return next((r["values"] for r in table["rows"] if r["name"] == name), None)


def test_profit_and_loss_adds_up():
    t = build()["yearly"]
    last = {r["name"]: r["values"][-1] for r in t["rows"]}
    assert last["Expenses"] == 800 and last["Operating profit"] == 200 and last["Operating margin"] == 0.2
    assert last["Operating profit"] + last["Other income"] - last["Interest"] - last["Depreciation"] == last["Profit before tax"]
    assert last["Growth on the year before"] == pytest.approx(0.25) and last["Tax"] == 0.2 and last["Profit per share"] == 11
    assert last["Profit before tax"] * (1 - last["Tax"]) + last["Other owners and other items"] == pytest.approx(last["Net profit"])
    assert last["Paid out as dividends"] == 0.5  # of the profit of all owners, because they all got dividends


def test_both_sides_of_the_balance_sheet_reach_the_same_total():
    t = build()["balance"]
    at = [r["name"] for r in t["rows"]].index("Total liabilities")
    owed, own = t["rows"][:at], t["rows"][at + 1:-1]
    assert sum(r["values"][-1] for r in owed) == sum(r["values"][-1] for r in own) == 900
    assert line(t, "Fixed assets")[-1] == 320 and line(t, "Reserves")[-1] == 490
    # when two of Yahoo's figures overlap, "other" would fall below zero, so it stays empty
    assert line(build(data({"2026-03-31": {**YEAR, "TotalDebt": 700.0}}))["balance"], "Other liabilities") is None


def test_last_12_months_only_when_no_quarter_is_missing():
    q = {d: dict(QUARTER) for d in QUARTERS}
    t = build(data(quarters=q))["yearly"]
    assert t["latest"] and line(t, "Sales")[-1] == 1200 and line(t, "Profit per share")[-1] == pytest.approx(13.2) and line(t, "Growth on the year before")[-1] is None
    assert not build(data(quarters={d: q[d] for d in QUARTERS[1:]}))["yearly"]["latest"]  # only three
    late = {"2025-09-30": dict(QUARTER), **{d: q[d] for d in QUARTERS[1:]}}
    assert not build(data(quarters=late))["yearly"]["latest"]  # December is missing
    done = data({"2026-09-30": YEAR}, q)
    assert not build(done)["yearly"]["latest"]  # the full year already covers them


def test_missing_depreciation_is_never_shown_as_zero():
    q = {d: {k: v for k, v in QUARTER.items() if k != "ReconciledDepreciation"} for d in QUARTERS}
    b = build(data(quarters=q))
    names = [r["name"] for r in b["quarterly"]["rows"]]
    assert "Depreciation" not in names and "Operating profit" not in names
    assert line(b["quarterly"], "Operating profit after depreciation")[-1] == 45 and line(b["quarterly"], "Expenses with depreciation")[-1] == 255
    assert line(b["yearly"], "Operating profit") == [200, 200, None]


def test_banks_and_insurers_get_their_own_rows():
    bank = {"OperatingRevenue": 150.0, "InterestIncome": 300.0, "InterestExpense": 200.0, "NonInterestIncome": 50.0, "PretaxIncome": 60.0, "TaxProvision": 15.0, "NetIncome": 45.0, "OrdinarySharesNumber": 5.0,
            "TotalAssets": 4000.0, "TotalDeposits": 2500.0, "TotalDebt": 500.0, "CapitalStock": 5.0, "StockholdersEquity": 400.0, "TangibleBookValue": 300.0, "NetLoan": 2600.0, "InvestmentsAndAdvances": 800.0,
            "CashAndCashEquivalents": 400.0, "OperatingCashFlow": 10.0, "InvestingCashFlow": -5.0, "FreeCashFlow": 5.0}
    b = build(data({"2025-03-31": bank, "2026-03-31": bank}), lender=True)
    assert b["kind"] == "lender" and line(b["yearly"], "Net interest income")[-1] == 100 and line(b["yearly"], "Costs and provisions")[-1] == 90 and line(b["yearly"], "Sales") is None
    assert line(b["balance"], "Deposits")[-1] == 2500 and line(b["balance"], "Other assets")[-1] == 200
    assert line(b["ratios"], "ROE")[-1] == pytest.approx(0.15) and line(b["ratios"], "ROCE") is None and line(b["cash"], "Free cash flow") is None  # goodwill left out, as in the scores
    insurer = {"OperatingRevenue": 500.0, "PretaxIncome": 40.0, "TaxProvision": 4.0, "NetIncome": 36.0}
    b = build(data({"2026-03-31": insurer}), lender=True)
    assert b["kind"] == "simple" and line(b["yearly"], "Income") == [500] and line(b["yearly"], "Expenses") == [460] and line(b["yearly"], "Operating profit") is None


def test_old_share_counts_are_corrected_only_when_they_need_it():
    split = [{"date": "2025-10-14", "ratio": 10.0}]
    count = lambda *n: {"A": {f"{2024 + i}-03-31": {"OrdinarySharesNumber": x} for i, x in enumerate(n)}, "Q": {}}
    assert A.share_counts(count(5.06, 5.06, 50.6), split, 50.6) == pytest.approx({"2024-03-31": 50.6, "2025-03-31": 50.6, "2026-03-31": 50.6})  # Tata Investment
    assert A.share_counts(count(135.3, 135.3, 135.3), [{"date": "2025-10-28", "ratio": 2.0}], 135.3)["2024-03-31"] == 135.3  # Reliance: Yahoo had done it already
    two = [{"date": "2024-08-01", "ratio": 2.0}, {"date": "2026-12-23", "ratio": 5.0}]
    assert A.share_counts(count(4.0, 4.0, 4.0), two, 20.0)["2024-03-31"] == 20.0  # only the newest split is not in Yahoo's numbers yet
    assert A.share_counts(count(25.46, 38.26), [], 38.26)["2024-03-31"] == 25.46  # new shares were made, no split


def test_quarters_without_a_share_count_use_the_nearest():
    q = {d: dict(QUARTER) for d in QUARTERS}
    assert line(build(data(quarters=q))["quarterly"], "Profit per share") == [3.3] * 4


def test_growth_needs_whole_years():
    years = {f"{y}-03-31": {**YEAR, "OperatingRevenue": 100.0 * 1.1 ** (y - 2020), "NetIncome": 50.0} for y in range(2020, 2027)}
    g = build(data(years))["growth"]
    assert [(x["years"], round(x["value"], 4)) for x in g["sales"]] == [(5, 0.1), (3, 0.1), (1, 0.1)]
    changed = {"2023-12-31": YEAR, "2026-03-31": YEAR}  # the company changed its year end
    assert build(data(changed))["growth"]["sales"] == []
    assert build(data({"2025-03-31": {**YEAR, "NetIncome": -5.0}, "2026-03-31": YEAR}))["growth"]["profit"] == [{"years": 1, "value": None}]


def points(day="2026-03-31", money="INR", **more):
    return [("A", day, k, v, "" if k == "OrdinarySharesNumber" else money) for k, v in {**YEAR, **more}.items()]


def test_history_grows_when_yahoo_drops_old_years(store):
    with store.session() as con:
        accounts.save(con, "X", points("2023-03-31") + points("2024-03-31"))
        accounts.save(con, "X", points("2024-03-31", OperatingRevenue=7.0) + points("2025-03-31"))
        accounts.save(con, "X", [])  # nothing came back: keep what we have
        kept = json.loads(store.value(con, "SELECT data FROM accounts"))["A"]
        assert list(kept) == ["2023-03-31", "2024-03-31", "2025-03-31"] and kept["2024-03-31"]["OperatingRevenue"] == 7.0
        accounts.save(con, "X", points("2025-03-31", "USD"))  # another currency cannot be mixed with the old figures
        assert list(json.loads(store.value(con, "SELECT data FROM accounts"))["A"]) == ["2025-03-31"]


def test_more_figures_never_change_the_scores(store, monkeypatch):
    """Extra figures in another currency must not decide how the main ones are read."""
    everything = points() + [("A", "2026-03-31", "NetLoan", 9.0, "USD"), ("Q", "2026-09-30", "PretaxIncome", 9.0, "INR")]
    monkeypatch.setattr(yahoo, "results", lambda s: everything)
    assert ingest._financials("X")
    with store.session() as con:
        names = {(r["period"], r["metric"]) for r in store.rows(con, "SELECT * FROM financials")}
        assert names <= yahoo.BASIC and ("A", "NetIncome") in names and ("A", "NetPPE") not in names
        assert "NetPPE" in json.loads(store.value(con, "SELECT data FROM accounts"))["A"]["2026-03-31"]


def test_page_reads_the_accounts_the_first_time_only(ready, monkeypatch):  # noqa: F811
    client, asked = TestClient(app), []
    monkeypatch.setattr(accounts, "_paid", {})
    monkeypatch.setattr(yahoo, "results", lambda s, waiting=False: asked.append((s, waiting)) or points("2025-03-31") + points())
    monkeypatch.setattr(yahoo, "dividends", lambda s: 5.0)
    first = client.get("/api/stocks/riser/accounts").json()["accounts"]
    assert client.get("/api/stocks/RISER/accounts").json()["accounts"] == first and asked == [("RISER", True)]
    price = client.get("/api/stocks/RISER").json()["price"]
    assert first["dividend_yield"] == pytest.approx(5 / price) and first["growth"]["price"][-1]["years"] == 1
    assert client.get("/api/stocks/NOPE/accounts").status_code == 404


def test_page_says_when_yahoo_does_not_answer(ready, monkeypatch):  # noqa: F811
    client = TestClient(app)

    def busy(*a, **k):
        raise yahoo.RateLimited("Yahoo is busy. Try again in a minute.")
    monkeypatch.setattr(accounts, "_paid", {})
    monkeypatch.setattr(yahoo, "results", busy)
    monkeypatch.setattr(yahoo, "dividends", busy)
    r = client.get("/api/stocks/RISER/accounts")
    assert r.status_code == 503 and "busy" in r.json()["detail"]
    with ready.session() as con:
        accounts.save(con, "RISER", points("2025-03-31") + points())
    kept = client.get("/api/stocks/RISER/accounts").json()["accounts"]
    assert kept["dividend_yield"] is None and kept["yearly"]["rows"]  # saved accounts work without the internet


def test_a_company_without_accounts_is_not_asked_for_each_time(ready, monkeypatch):  # noqa: F811
    asked = []

    def nothing(s, waiting=False):
        asked.append(s)
        raise yahoo.NotFound(s)
    monkeypatch.setattr(yahoo, "results", nothing)
    client = TestClient(app)
    assert [client.get("/api/stocks/RISER/accounts").json()["accounts"] for _ in range(2)] == [None, None] and asked == ["RISER"]


def test_the_last_year_matches_the_numbers_at_the_top(ready, monkeypatch):  # noqa: F811
    """ROE and ROCE are shown twice on the page, from two different calculations."""
    with ready.session() as con:
        rows = [(r["period"], r["as_of"], r["metric"], r["value"], "INR") for r in ready.rows(con, "SELECT * FROM financials WHERE symbol='RISER'")]
        accounts.save(con, "RISER", rows)
        m = scoring.snapshot(con, "RISER")
    monkeypatch.setattr(yahoo, "dividends", lambda s: 0.0)
    t = accounts.get("RISER")["accounts"]["ratios"]
    assert line(t, "ROE")[-1] == pytest.approx(m["roe"]) and line(t, "ROCE")[-1] == pytest.approx(m["roce"])
