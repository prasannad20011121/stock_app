import json
from datetime import datetime

import pytest

from app import config
from app.services import ledger, publish

from .test_app import client, ready  # noqa: F401  (RISER and FALLER, already scored)


@pytest.fixture
def at(monkeypatch):
    """Sets today's date."""
    def go(day):
        monkeypatch.setattr(config, "now_ist", lambda: datetime.fromisoformat(day + "T20:00:00+05:30"))
    go("2026-03-02")
    return go


def dividend(store, symbol, day, amount):
    with store.session() as con:
        con.execute("INSERT INTO events(symbol,date,kind,title,amount,source) VALUES(?,?,'dividend',?,?,'action')", (symbol, day, f"Dividend of {amount}", amount))


def own(client, quantity=100, price=50, symbol="RISER"):  # noqa: F811
    assert client.post("/api/portfolio", json={"symbol": symbol, "quantity": quantity, "price": price}).status_code == 200


def sell(client, quantity, price, day, symbol="RISER"):  # noqa: F811
    return client.post(f"/api/portfolio/{symbol}/sell", json={"quantity": quantity, "price": price, "date": day})


def owned(client):  # noqa: F811
    return {r["symbol"]: (r["quantity"], round(r["buy_price"], 6)) for r in client.get("/api/portfolio").json()["rows"]}


def past(client):  # noqa: F811
    return client.get("/api/portfolio/history").json()


def credit(store):
    with store.session() as con:
        ledger.credit(con)


# ---- selling ----
def test_selling_some_and_then_the_rest(client, at):  # noqa: F811
    own(client)
    assert sell(client, 40, 80, "2026-03-02").status_code == 200
    assert owned(client) == {"RISER": (60, 50)}  # the average buy price stays the same
    s = past(client)["sales"][0]
    assert (s["name"], s["quantity"], s["buy_price"], s["price"], s["profit"], s["profit_pct"]) == ("Riser Ltd.", 40, 50, 80, 1200, pytest.approx(60))
    sell(client, 60, 45, "2026-03-02")
    assert owned(client) == {}
    t = client.get("/api/portfolio").json()["total"]
    assert (t["sold"], t["dividends"], t["gain"], t["all"]) == (900, 0, 0, 900)  # 1200 profit, 300 loss
    assert client.get("/api/stocks/RISER").json()["owned"] is None


def test_the_total_joins_all_three_parts(client, ready, at):  # noqa: F811
    own(client)
    sell(client, 50, 60, "2026-03-02")
    client.post("/api/portfolio/dividends", json={"symbol": "RISER", "date": "2025-08-01", "total": 75})
    t = client.get("/api/portfolio").json()["total"]
    assert t["sold"] == 500 and t["dividends"] == 75 and t["all"] == pytest.approx(t["gain"] + 575)


def test_wrong_sales_change_nothing(client, at):  # noqa: F811
    own(client)
    r = sell(client, 100.5, 80, "2026-03-02")
    assert r.status_code == 422 and r.json()["detail"] == "You have only 100 of these shares"
    assert "not in your portfolio" in sell(client, 1, 80, "2026-03-02", "FALLER").json()["detail"]
    assert "future" in sell(client, 1, 80, "2026-03-03").json()["detail"]
    for q, p in ((0, 80), (-5, 80), (5, 0)):
        assert sell(client, q, p, "2026-03-02").status_code == 422
    assert owned(client) == {"RISER": (100, 50)} and past(client)["sales"] == []


def test_undo_puts_everything_back(client, ready, at):  # noqa: F811
    own(client)
    dividend(ready, "RISER", "2026-03-05", 2)
    at("2026-03-10")
    sell(client, 30, 80, "2026-03-03")
    sell(client, 70, 90, "2026-03-10")
    assert owned(client) == {} and past(client)["dividends"][0]["total"] == 140
    for s in past(client)["sales"]:
        assert client.delete(f"/api/portfolio/sales/{s['id']}").status_code == 200
    assert owned(client) == {"RISER": (100, 50)} and past(client)["sales"] == [] and past(client)["dividends"][0]["total"] == 200
    assert client.delete("/api/portfolio/sales/999").status_code == 404


def test_an_older_sale_does_not_touch_the_list(client, at):  # noqa: F811
    own(client)
    assert client.post("/api/portfolio/sales", json={"symbol": "riser", "quantity": 10, "buy_price": 20, "price": 35, "date": "2025-01-15"}).status_code == 200
    s = past(client)["sales"][0]
    assert s["profit"] == 150 and not s["from_list"] and owned(client) == {"RISER": (100, 50)}
    client.delete(f"/api/portfolio/sales/{s['id']}")
    assert owned(client) == {"RISER": (100, 50)} and past(client)["sales"] == []


def test_splits_around_a_sale(client, ready, at):  # noqa: F811
    own(client, 10, 1000)
    with ready.session() as con:
        con.execute("INSERT INTO splits(symbol,date,ratio) VALUES('RISER','2026-03-10',5)")
    at("2026-03-20")
    assert owned(client) == {"RISER": (50, 200)}
    assert "only 10 of these shares (counted before the split)" in sell(client, 20, 1100, "2026-03-05").json()["detail"]
    sell(client, 4, 1100, "2026-03-05")  # sold before the split, entered after it
    s = past(client)["sales"][0]
    assert (s["buy_price"], s["profit"]) == (1000, 400) and owned(client) == {"RISER": (30, 200)}
    sell(client, 30, 210, "2026-03-20")
    assert past(client)["sales"][0]["profit"] == 300 and owned(client) == {}
    for x in past(client)["sales"]:
        client.delete(f"/api/portfolio/sales/{x['id']}")
    assert owned(client) == {"RISER": (50, 200)}


# ---- dividends ----
def test_dividends_are_counted_once_when_their_day_comes(client, ready, at):  # noqa: F811
    dividend(ready, "RISER", "2026-03-02", 9)  # the day the share was added: the app cannot know if it was owned before
    dividend(ready, "RISER", "2026-03-06", 2.5)
    dividend(ready, "FALLER", "2026-03-06", 7)  # not owned
    own(client)
    credit(ready)
    assert past(client)["dividends"] == []
    at("2026-03-06")
    credit(ready)
    credit(ready)
    d = past(client)["dividends"]
    assert [(x["date"], x["quantity"], x["per_share"], x["total"], x["source"]) for x in d] == [("2026-03-06", 100, 2.5, 250, "auto")]
    client.delete(f"/api/portfolio/dividends/{d[0]['id']}")
    credit(ready)
    assert past(client)["dividends"] == [] and client.get("/api/portfolio").json()["total"]["dividends"] == 0  # stays removed


def test_dividends_use_the_shares_owned_on_that_day(client, ready, at):  # noqa: F811
    own(client)
    for day in ("2026-03-05", "2026-03-12"):
        dividend(ready, "RISER", day, 1)
    with ready.session() as con:
        con.execute("INSERT INTO splits(symbol,date,ratio) VALUES('RISER','2026-03-10',2)")
    at("2026-03-15")
    own(client, 50, 40)  # bought more after both; the app was closed until now
    assert {x["date"]: x["quantity"] for x in past(client)["dividends"]} == {"2026-03-05": 100, "2026-03-12": 200} and owned(client)["RISER"][0] == 250


def test_a_sale_entered_late_corrects_later_dividends(client, ready, at):  # noqa: F811
    own(client)
    for day in ("2026-03-04", "2026-03-05", "2026-03-06"):
        dividend(ready, "RISER", day, 1)
    at("2026-03-08")
    credit(ready)
    sell(client, 60, 80, "2026-03-05")  # still owned before the 5th, so that dividend counts in full
    assert {x["date"]: x["total"] for x in past(client)["dividends"]} == {"2026-03-04": 100, "2026-03-05": 100, "2026-03-06": 40}
    sell(client, 40, 80, "2026-03-03")
    assert {x["date"]: x["total"] for x in past(client)["dividends"]} == {"2026-03-04": 60, "2026-03-05": 60}


def test_a_share_added_by_mistake_leaves_nothing(client, ready, at):  # noqa: F811
    own(client)
    dividend(ready, "RISER", "2026-03-05", 1)
    at("2026-03-06")
    credit(ready)
    client.delete("/api/portfolio/RISER")
    assert past(client) == {"sales": [], "dividends": [], "years": []}
    own(client)
    sell(client, 10, 80, "2026-03-06")
    dividend(ready, "RISER", "2026-03-09", 1)
    at("2026-03-10")
    credit(ready)
    client.delete("/api/portfolio/RISER")  # some of it was really sold, so the record stays
    assert len(past(client)["sales"]) == 1 and past(client)["dividends"][0]["total"] == 90


# ---- the record ----
def test_financial_years(client, at):  # noqa: F811
    for day, name in (("2026-03-31", "2025-26"), ("2026-04-01", "2026-27"), ("2099-12-31", "2099-00")):
        assert ledger.financial_year(day) == name
    at("2026-04-05")
    for day, price in (("2026-03-31", 30), ("2026-04-01", 15)):
        client.post("/api/portfolio/sales", json={"symbol": "RISER", "quantity": 10, "buy_price": 20, "price": price, "date": day})
    client.post("/api/portfolio/dividends", json={"symbol": "FALLER", "date": "2025-07-01", "total": 40})
    assert past(client)["years"] == [{"name": "2026-27", "sold": -50, "dividends": 0}, {"name": "2025-26", "sold": 100, "dividends": 40}]


def test_sales_and_dividends_never_leave_this_computer(client, ready, at):  # noqa: F811
    client.post("/api/portfolio/sales", json={"symbol": "RISER", "quantity": 987654, "buy_price": 123.4567, "price": 222.3333, "date": "2026-03-01"})
    client.post("/api/portfolio/dividends", json={"symbol": "RISER", "date": "2026-03-01", "total": 7654321})
    with ready.session() as con:
        everything = json.dumps([publish.results(con), publish.details(con)])
    assert not any(x in everything for x in ("987654", "123.4567", "222.3333", "7654321"))


def test_screens_can_tell_an_older_server(client):  # noqa: F811
    source = (config.ROOT / "frontend" / "src" / "api.ts").read_text(encoding="utf-8")
    assert client.get("/api/status").json()["api"] == config.API and f"export const API = {config.API}\n" in source.replace("\r\n", "\n")
