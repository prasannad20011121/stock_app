import io
import json
from datetime import datetime

import openpyxl
import pytest

from app import config
from app.providers import telegram
from app.services import alerts, broker_file, live, portfolio, publish

from .test_app import client, ready  # noqa: F401  (RISER and FALLER, already scored)

STOCKS = [{"symbol": "TCS", "name": "Tata Consultancy Services Ltd.", "isin": "INE467B01029"}, {"symbol": "HDFCBANK", "name": "HDFC Bank Ltd.", "isin": "INE040A01034"},
          {"symbol": "M&M", "name": "Mahindra & Mahindra Ltd.", "isin": "INE101A01026"}]


def excel(rows):
    book = openpyxl.Workbook()
    for r in rows:
        book.active.append(r)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# ---- broker files ----
def test_an_excel_statement_with_personal_details_on_top():
    data = excel([["Name", "Some Person"], ["Unique Client Code", "12345"], [], ["Holdings statement for stocks as on 26-12-2026"], [],
                  ["Stock Name", "ISIN", "Quantity", "Average buy price", "Buy value", "Closing price", "Closing value", "Unrealised P&L"],
                  ["TATA CONSULTANCY SERV LT", "INE467B01029", 10, 3000.5, 30005, 2474.9, 24749, -5256], ["HDFC BANK LTD", "INE040A01034", 25, 700, 17500, 859.8, 21495, 3995],
                  ["NIPPON NIFTY BEES", "INF204KB14I2", 5, 250, 1250, 280, 1400, 150], ["Total", None, 40, None, 48755, None, 47644, -1111]])
    got = broker_file.read(data, STOCKS)
    assert got["found"] == [{"symbol": "TCS", "name": "Tata Consultancy Services Ltd.", "quantity": 10, "price": 3000.5}, {"symbol": "HDFCBANK", "name": "HDFC Bank Ltd.", "quantity": 25, "price": 700}]
    assert [m["name"] for m in got["missing"]] == ["NIPPON NIFTY BEES"] and "ETF" in got["missing"][0]["why"]
    assert "Some Person" not in json.dumps(got) and "12345" not in json.dumps(got)


def test_csv_files_from_other_brokers():
    zerodha = 'Instrument,Qty.,Avg. cost,LTP,Cur. val\n"M&M",4,"3,100.25",3442,13768\nTCS-EQ,2,₹2900,2474.9,4949.8\nHDFCBANK,0,700,859,0\n'
    got = broker_file.read(("\ufeff" + zerodha).encode(), STOCKS)
    assert [(f["symbol"], f["quantity"], f["price"]) for f in got["found"]] == [("M&M", 4, 3100.25), ("TCS", 2, 2900)] and got["missing"] == []
    by_name = "Company Name;Net Quantity;Average Price\nTata Consultancy Services Limited;1;10\nTATA CONSULTANCY SERVICES LTD;3;30\nHdfc Bank;5;\n"
    got = broker_file.read(by_name.encode("cp1252"), STOCKS)
    assert got["found"][0]["quantity"] == 4 and got["found"][0]["price"] == 25  # two lines for one share are joined
    assert "no buy price" in got["missing"][0]["why"]


@pytest.mark.parametrize("data, words", [(b"hello world", "No holdings table"), (b"%PDF-1.7 ...", "PDF"), (b"\xd0\xcf\x11\xe0....", "old Excel"), (b"PK\x03\x04broken", "could not be opened"), (b"", "No holdings table"), (b"x" * 5_000_001, "too large")])
def test_wrong_files_get_a_clear_message(data, words):
    with pytest.raises(broker_file.Unreadable, match=words):
        broker_file.read(data, STOCKS)


# ---- the numbers ----
def test_value_gain_and_shares_of_money(client):  # noqa: F811
    p = {s: client.get(f"/api/stocks/{s}").json()["price"] for s in ("RISER", "FALLER")}
    client.post("/api/portfolio", json={"symbol": "riser", "quantity": 10, "price": 100})
    client.post("/api/portfolio", json={"symbol": "RISER", "quantity": 30, "price": 200})
    client.put("/api/portfolio/FALLER", json={"quantity": 5, "price": 50})
    d = client.get("/api/portfolio").json()
    r = d["rows"][0]
    assert r["symbol"] == "RISER" and r["quantity"] == 40 and r["buy_price"] == pytest.approx(175)  # (10*100 + 30*200) / 40
    assert r["value"] == pytest.approx(40 * p["RISER"]) and r["gain"] == pytest.approx(40 * (p["RISER"] - 175)) and r["gain_pct"] == pytest.approx((p["RISER"] / 175 - 1) * 100)
    total = d["total"]
    assert total["value"] == pytest.approx(40 * p["RISER"] + 5 * p["FALLER"]) and total["paid"] == pytest.approx(7250) and sum(x["share"] for x in d["rows"]) == pytest.approx(1)
    assert total["today"] == pytest.approx(sum(x["today"] for x in d["rows"])) and r["today"] == pytest.approx(40 * (p["RISER"] - p["RISER"] / 1.003), rel=1e-6)
    assert sum(d["levels"].values()) == pytest.approx(total["value"]) and d["industries"] == [{"name": "Chemicals", "value": pytest.approx(total["value"]), "share": 1.0}]
    assert any("Weak or Avoid" in n["text"] and "Faller" in n["text"] for n in d["notes"])
    assert client.get("/api/stocks/RISER").json()["owned"] == {"quantity": 40, "price": pytest.approx(175)}
    client.delete("/api/portfolio/RISER")
    assert [x["symbol"] for x in client.get("/api/portfolio").json()["rows"]] == ["FALLER"] and client.get("/api/stocks/RISER").json()["owned"] is None


def test_an_empty_portfolio_and_bad_numbers(client):  # noqa: F811
    d = client.get("/api/portfolio").json()
    assert d["rows"] == [] and d["total"]["value"] == 0 and d["notes"] == []
    for body in ({"symbol": "RISER", "quantity": 0, "price": 5}, {"symbol": "RISER", "quantity": 5, "price": -1}, {"symbol": "RISER", "quantity": 5}):
        assert client.post("/api/portfolio", json=body).status_code == 422
    assert client.post("/api/portfolio", json={"symbol": "NOPE", "quantity": 5, "price": 5}).status_code == 404


def test_a_split_after_the_purchase_is_not_a_loss(client, ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "now_ist", lambda: datetime(2026, 1, 10, 12, tzinfo=config.IST))
    client.post("/api/portfolio", json={"symbol": "RISER", "quantity": 10, "price": 1000})
    with ready.session() as con:
        con.execute("INSERT INTO splits(symbol,date,ratio) VALUES('RISER','2026-01-05',2),('RISER','2026-02-02',5)")  # only the later one counts
    monkeypatch.setattr(config, "now_ist", lambda: datetime(2026, 4, 1, 12, tzinfo=config.IST))
    r = client.get("/api/portfolio").json()["rows"][0]
    assert (r["quantity"], r["buy_price"], r["paid"], r["split_on"]) == (50, 200, 10000, "2026-02-02")
    client.post("/api/portfolio", json={"symbol": "RISER", "quantity": 50, "price": 300})  # buying more after the split
    r = client.get("/api/portfolio").json()["rows"][0]
    assert (r["quantity"], r["buy_price"], r["split_on"]) == (100, 250, None)


def test_import_replaces_only_the_shares_in_the_file(client):  # noqa: F811
    client.post("/api/portfolio", json={"symbol": "RISER", "quantity": 1, "price": 1})
    client.post("/api/portfolio", json={"symbol": "FALLER", "quantity": 7, "price": 70})
    got = client.post("/api/portfolio/read-file", content=b"Symbol,Quantity,Average Price\nRISER,20,150\nOTHER,1,1\n").json()
    assert len(got["found"]) == 1 and len(got["missing"]) == 1
    assert {r["symbol"]: r["quantity"] for r in client.get("/api/portfolio").json()["rows"]} == {"RISER": 1, "FALLER": 7}  # reading saves nothing
    assert client.post("/api/portfolio/import", json={"rows": got["found"]}).json() == {"saved": 1}
    assert {r["symbol"]: (r["quantity"], r["buy_price"]) for r in client.get("/api/portfolio").json()["rows"]} == {"RISER": (20, 150), "FALLER": (7, 70)}
    assert client.post("/api/portfolio/read-file", content=b"nonsense").status_code == 422


def test_notes_about_one_stock_or_industry():
    row = lambda name, share, **k: {"name": name, "share": share, "indication": "Positive", "was": "Positive", "thin": False, **k}
    four = [row("A Ltd.", 0.6), row("B", 0.2), row("C", 0.1), row("D", 0.1)]
    text = " ".join(n["text"] for n in portfolio.notes(four, {"Banks": 90, "IT": 10}, 100))
    assert "60% of the money is in one stock, A." in text and "90% of the money is in one industry, Banks" in text
    even = [row(x, 0.25) for x in "ABCD"]
    assert [n["tone"] for n in portfolio.notes(even, {"Banks": 30, "IT": 30, "Steel": 40}, 100)] == ["good"]
    assert "Indication fell in the latest update: A" in portfolio.notes([row("A", 1.0, was="Strong", indication="Neutral")], {"X": 1}, 1)[0]["text"]


# ---- working with the rest of the app ----
def test_prices_from_during_the_day_are_used(client, monkeypatch):  # noqa: F811
    client.post("/api/portfolio", json={"symbol": "RISER", "quantity": 10, "price": 100})
    monkeypatch.setattr(live, "get", lambda symbols: {"prices": {"RISER": {"price": 110.0, "change_pct": 10.0, "time": "x"}}, "market_open": True, "source": "nse", "error": None})
    d = client.get("/api/portfolio").json()
    assert d["source"] == "nse" and d["total"]["value"] == 1100 and d["total"]["today"] == pytest.approx(100) and d["total"]["today_pct"] == pytest.approx(10)


def test_an_owned_share_gets_an_alert_when_its_indication_changes(client, ready, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(telegram, "configured", lambda: True)
    monkeypatch.setattr(telegram, "send", sent.append)
    client.post("/api/portfolio", json={"symbol": "RISER", "quantity": 1234, "price": 100})
    with ready.session() as con:
        days = [r[0] for r in con.execute("SELECT DISTINCT date FROM scores ORDER BY date DESC LIMIT 2")]
        con.execute("UPDATE scores SET indication='Neutral' WHERE date=?", (days[1],))
    assert alerts.check_indications() == 1
    assert "You own this share" in sent[0] and "1234" not in sent[0] and "1,234" not in sent[0]  # not how many


def test_the_portfolio_never_leaves_this_computer(client, ready):  # noqa: F811
    client.post("/api/portfolio", json={"symbol": "RISER", "quantity": 987654, "price": 123.4567})
    with ready.session() as con:
        portfolio.save_day(con)
        everything = json.dumps([publish.results(con), publish.details(con)])
        days = ready.rows(con, "SELECT * FROM portfolio_days")
    assert "987654" not in everything and "123.4567" not in everything and "holdings" not in everything and "paid" not in everything
    assert len(days) == 1 and days[0]["paid"] == pytest.approx(987654 * 123.4567)
