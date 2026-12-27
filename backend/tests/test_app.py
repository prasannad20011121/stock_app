import json

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.providers import news, telegram, upstox
from app.services import alerts, live, scoring, screener

from .conftest import add_prices, add_stock


@pytest.fixture
def ready(store):
    """Two stocks and the Nifty with a year of prices, already scored."""
    for symbol, isin in (("RISER", "INE000A01011"), ("FALLER", "INE000A01012")):
        add_stock(symbol, "Chemicals", isin)
    up, down = [100 * 1.003 ** i for i in range(330)], [100 * 0.997 ** i for i in range(330)]
    add_prices("RISER", up)
    add_prices("FALLER", down)
    for code in (config.NIFTY50, config.NIFTY500):
        add_prices(code, [1000 + i for i in range(330)])
    with store.session() as con:
        for s, profit in (("RISER", 100.0), ("FALLER", -50.0)):
            for y in range(2023, 2027):
                for metric, v in {"NetIncome": profit, "OperatingRevenue": 900.0 + y, "StockholdersEquity": 400.0, "TotalAssets": 800.0, "CurrentLiabilities": 100.0, "EBIT": profit * 1.4,
                                  "OrdinarySharesNumber": 10.0, "OperatingCashFlow": profit}.items():
                    con.execute("INSERT INTO financials VALUES(?,?,?,?,?)", (s, "A", f"{y}-03-31", metric, v))
        store.set_setting(con, "nse_last", "2026-04-07")
    scoring.recompute()
    return store


@pytest.fixture
def client(ready):
    return TestClient(app)  # not used as a context manager, so background jobs do not start


def test_every_page_has_data(client, monkeypatch):
    monkeypatch.setattr(news, "search", lambda name: [{"title": "T", "source": "S", "link": "https://x.in", "published": None}])
    d = client.get("/api/dashboard?period=week").json()
    assert d["ready"] and d["total"] == 2 and sum(d["levels"].values()) + d["no_data"] == 2 and d["up"] == 1
    s = client.get("/api/stocks/riser").json()
    assert s["symbol"] == "RISER" and s["indication"] in ("Strong", "Positive") and s["for"] and s["since"]
    assert client.get("/api/stocks/FALLER").json()["indication"] in ("Weak", "Avoid")
    bars = client.get("/api/stocks/RISER/prices?span=1Y").json()
    assert bars[-1]["sma200"] == pytest.approx(sum(100 * 1.003 ** i for i in range(130, 330)) / 200, abs=0.01)
    assert client.get("/api/stocks/RISER/news").json()["items"][0]["title"] == "T"
    assert client.get("/api/search?q=ris").json()[0]["symbol"] == "RISER"
    assert client.get("/api/status").json()["health"]["total"] == 2
    assert len(client.get("/api/screener").json()["presets"]) == 6


def test_unknown_things_give_clear_errors(client):
    assert client.get("/api/stocks/NOPE").status_code == 404
    assert client.get("/api/nothing").json() == {"detail": "Not found"}
    assert client.post("/api/screener/run", json={"rules": [{"field": "secret", "op": "above", "value": 1}]}).status_code == 422
    assert client.post("/api/screener/run", json={"rules": [{"field": "pe", "op": "above", "value": "sma200"}]}).status_code == 422


def test_other_websites_cannot_use_the_app(client):
    assert client.put("/api/watchlist/RISER", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/status", headers={"Host": "evil.example"}).status_code == 400
    assert client.put("/api/watchlist/RISER", headers={"Origin": "http://127.0.0.1:8000"}).status_code == 200


def test_keys_are_never_sent_to_the_page(client, monkeypatch):
    monkeypatch.setattr(config, "UPSTOX_TOKEN", "SECRET-ONE")
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "SECRET-TWO")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "SECRET-THREE")
    body = client.get("/api/status").text + client.get("/api/live?symbols=RISER").text
    assert "SECRET" not in body and json.loads(client.get("/api/status").text)["sources"]["live"]["on"] is True


def test_watchlist_and_saved_screens(client):
    client.put("/api/watchlist/RISER", json={"note": " hold "})
    assert client.get("/api/watchlist").json()[0]["note"] == "hold"
    client.put("/api/watchlist/RISER")  # adding again keeps the note
    assert client.get("/api/watchlist").json()[0]["note"] == "hold"
    client.delete("/api/watchlist/RISER")
    assert client.get("/api/watchlist").json() == []
    client.post("/api/screener/saved", json={"name": "Mine", "rules": [{"field": "price", "op": "above", "value": "sma200"}]})
    saved = client.get("/api/screener").json()["saved"][0]
    assert [s["symbol"] for s in client.post("/api/screener/run", json={"rules": saved["rules"]}).json()] == ["RISER"]


def test_screener_uses_the_units_people_see():
    m = {"roe": 0.2, "market_cap": 5e10, "delivery": 60, "delivery_avg": 40}
    assert screener.field_value(m, "roe") == 20 and screener.field_value(m, "market_cap") == pytest.approx(5000) and screener.field_value(m, "delivery_times") == 1.5
    assert not screener.passes({"roe": None}, [{"field": "roe", "op": "below", "value": 99}])  # missing never passes


def test_changing_weights_updates_everything(client):
    before = client.get("/api/stocks/RISER").json()
    assert client.put("/api/settings/weights", json={"momentum": 50, "quality": 50, "valuation": 50}).status_code == 422
    assert client.put("/api/settings/weights", json={"momentum": 100, "quality": 0, "valuation": 0}).status_code == 200
    after = client.get("/api/stocks/RISER").json()
    assert after["overall"] == pytest.approx(before["momentum"]) and after["history"][0]["overall"] != before["history"][0]["overall"]


def log(store):
    with store.session() as con:
        return store.rows(con, "SELECT * FROM alert_log ORDER BY id")


def test_price_alert_fires_once_per_crossing(client, ready):
    price = client.get("/api/stocks/RISER").json()["price"]
    assert client.post("/api/alerts", json={"kind": "price_above", "symbol": "RISER", "level": price - 1}).status_code == 422
    assert client.post("/api/alerts", json={"kind": "price_above", "symbol": "RISER", "level": price + 10}).status_code == 200
    assert client.post("/api/alerts", json={"kind": "price_above", "symbol": "RISER", "level": price + 10}).status_code == 409
    for p in (price, price + 11, price + 12, price, price + 11):
        alerts.check_prices({"RISER": p})
    assert [a["kind"] for a in log(ready)] == ["price_above"] * 2  # crossed twice
    assert log(ready)[0]["delivery"] == "app only"


def test_indication_alert_is_sent_once(client, ready, monkeypatch):
    sent = []
    monkeypatch.setattr(telegram, "configured", lambda: True)
    monkeypatch.setattr(telegram, "send", sent.append)
    client.put("/api/watchlist/RISER")
    with ready.session() as con:
        days = [r[0] for r in con.execute("SELECT DISTINCT date FROM scores ORDER BY date DESC LIMIT 2")]
        con.execute("UPDATE scores SET indication='Neutral' WHERE date=?", (days[1],))
    assert alerts.check_indications() == 1 and alerts.check_indications() == 0
    assert len(sent) == 1 and "It was Neutral before" in sent[0] and "Why:" in sent[0]  # FALLER is not followed
    assert log(ready)[0]["delivery"] == "sent"


def test_telegram_failure_keeps_the_alert_and_hides_the_key(ready, monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "SECRET")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "1")
    import httpx

    def down(url, **k):
        raise httpx.ConnectError(f"cannot reach {url}")
    monkeypatch.setattr(httpx, "post", down)
    assert alerts.fire("RISER", "price_above", "T", "M", "strong")
    assert log(ready)[0]["delivery"] == "failed"
    with ready.session() as con:
        assert "SECRET" not in json.dumps(ready.rows(con, "SELECT * FROM sources"))


def test_live_prices_reach_the_page_and_the_alerts(client, ready, monkeypatch):
    price = client.get("/api/stocks/RISER").json()["price"]
    client.post("/api/alerts", json={"kind": "price_above", "symbol": "RISER", "level": price + 1})
    monkeypatch.setattr(config, "UPSTOX_TOKEN", "x")
    asked = []
    monkeypatch.setattr(upstox, "prices", lambda isins: asked.append(isins) or {"RISER": {"price": price + 5, "change_pct": 1.0, "volume": 9}})
    live.poll()
    assert asked[0] == {"RISER": "INE000A01011"}
    assert client.get("/api/live?symbols=RISER").json()["prices"]["RISER"]["price"] == price + 5
    assert len(log(ready)) == 1


def test_backtest_runs_and_is_saved(client):
    assert client.post("/api/backtest", json={"buy": 40, "sell": 60}).status_code == 422
    r = client.post("/api/backtest", json={"buy": 70, "sell": 45, "start_year": 2025, "end_year": 2026, "slots": 5, "cost": 0.25})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/backtest/{r.json()['id']}").json()["summary"] == r.json()["summary"]
    assert len(client.get("/api/backtest").json()["past"]) == 1


def test_empty_app_says_it_is_loading(store):
    c = TestClient(app)
    assert c.get("/api/dashboard").json() == {"ready": False}
    assert c.get("/api/status").status_code == 200 and c.get("/api/screener").status_code == 200 and c.get("/api/backtest").status_code == 200
    assert c.post("/api/backtest", json={}).status_code == 409


@pytest.mark.parametrize("quiet, opened", [("1", []), ("", [f"http://{config.HOST}:{config.PORT}"])])
def test_starting_twice_opens_the_browser_only_when_asked(monkeypatch, tmp_path, quiet, opened):
    """autostart.bat starts the app quietly. If it is already running, nothing should pop up."""
    from app import main
    seen = []
    monkeypatch.setenv("NO_BROWSER", quiet)
    monkeypatch.setattr(config, "FRONTEND_DIST", tmp_path)
    monkeypatch.setattr(main, "already_running", lambda address: True)
    monkeypatch.setattr(main.webbrowser, "open", seen.append)
    main.run()
    assert seen == opened
