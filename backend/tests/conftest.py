import httpx
import pytest

from app import config, db
from app.providers import nse_live
from app.services import live


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path_factory):
    """Tests never touch the internet, never use real keys, and never write to the user's real backups."""
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path_factory.mktemp("home") / "backups")
    def blocked(*a, **k):
        raise AssertionError("a test tried to use the internet")
    monkeypatch.setattr(httpx, "get", blocked)
    monkeypatch.setattr(httpx, "post", blocked)
    monkeypatch.setattr(nse_live, "prices", blocked)
    for box in (live._prices, live._wanted, live._asked):
        box.clear()
    live.state.update(error=None, holiday=None, key_failed=None)
    for key in ("UPSTOX_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "STREAMLIT_PASSWORD"):
        monkeypatch.setattr(config, key, "")


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A fresh, empty database."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    db.init()
    return db


def add_stock(symbol="KOTAKBANK", industry="Financial Services", isin="INE237A01036"):
    with db.session() as con:
        con.execute("INSERT INTO stocks(symbol,name,industry,isin) VALUES(?,?,?,?)", (symbol, symbol.title() + " Ltd.", industry, isin))


def add_prices(symbol, closes, start="2025-01-01", volume=1e6):
    from datetime import date, timedelta
    day, rows = date.fromisoformat(start), []
    for c in closes:
        while day.weekday() >= 5:
            day += timedelta(days=1)
        rows.append((symbol, day.isoformat(), c, c * 1.01, c * 0.99, c, volume, 50.0))
        day += timedelta(days=1)
    with db.session() as con:
        con.executemany("INSERT INTO prices VALUES(?,?,?,?,?,?,?,?)", rows)
    return [r[1] for r in rows]
