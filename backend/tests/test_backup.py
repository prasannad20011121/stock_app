import json
import sqlite3
from datetime import datetime

import pytest

from app import config
from app.services import backup, publish

from .test_app import client, ready  # noqa: F401  (RISER and FALLER, already scored)


@pytest.fixture
def at(monkeypatch):
    def go(when):
        monkeypatch.setattr(config, "now_ist", lambda: datetime.fromisoformat(when + "+05:30"))
    go("2026-04-08T20:00:00")
    return go


@pytest.fixture
def full(client, at):  # noqa: F811
    """One of everything the user can add."""
    client.post("/api/portfolio", json={"symbol": "RISER", "quantity": 100, "price": 50.25})
    client.post("/api/portfolio/RISER/sell", json={"quantity": 40, "price": 80, "date": "2026-04-08"})
    client.post("/api/portfolio/dividends", json={"symbol": "RISER", "date": "2026-01-08", "total": 75})
    client.put("/api/watchlist/FALLER", json={"note": "₹90 పై చూడండి"})
    client.post("/api/alerts", json={"kind": "price_above", "symbol": "RISER", "level": 500})
    client.put("/api/settings/weights", json={"momentum": 50, "quality": 30, "valuation": 20})
    client.put("/api/events/reminders", json={"on": False})
    return client


def state(client):  # noqa: F811
    """What the user sees."""
    p, h = client.get("/api/portfolio").json(), client.get("/api/portfolio/history").json()
    return {"owned": [(r["symbol"], r["quantity"], r["buy_price"], r["overall"], r["indication"]) for r in p["rows"]], "total": p["total"], "history": h,
            "watch": [(w["symbol"], w["note"]) for w in client.get("/api/watchlist").json()], "alerts": client.get("/api/alerts").json()["rules"],
            "weights": client.get("/api/status").json()["weights"], "reminders": client.get("/api/events").json()["reminders"]}


def files():
    return sorted(p.name for p in config.BACKUP_DIR.iterdir()) if config.BACKUP_DIR.exists() else []


def wipe(client):  # noqa: F811
    from app import db
    with db.session() as con:
        for t in backup.TABLES:
            con.execute(f"DELETE FROM {t}")
        con.execute("DELETE FROM settings WHERE key IN ('weights','reminders')")


# ---- automatic copies ----
def test_a_copy_on_each_day_that_something_changed(client, at):  # noqa: F811
    backup.auto()
    assert files() == []  # a new app has nothing to keep
    client.put("/api/watchlist/RISER")
    backup.auto()
    assert files() == [".gitignore", "stock-analyser-2026-04-08.json"] and (config.BACKUP_DIR / ".gitignore").read_text() == "*\n"
    at("2026-04-09T10:00:00")
    backup.auto()
    assert len(files()) == 2  # nothing new
    client.put("/api/watchlist/FALLER")
    backup.auto()
    at("2026-04-09T18:00:00")
    client.delete("/api/watchlist/RISER")
    backup.auto()  # later on the same day: the same file is brought up to date
    d = client.get("/api/backup").json()
    assert [(f["name"], f["counts"]["watched"], f["made_at"][:16]) for f in d["files"]] == [("stock-analyser-2026-04-09.json", 1, "2026-04-09T18:00"), ("stock-analyser-2026-04-08.json", 1, "2026-04-08T20:00")]
    client.delete("/api/watchlist/FALLER")
    at("2026-04-10T18:00:00")
    backup.auto()  # everything is gone: do not push out good copies with an empty one
    assert len(files()) == 3


def test_only_the_newest_thirty_are_kept(client, at):  # noqa: F811
    for i in range(1, 29):
        for month in (4, 5):
            at(f"2026-{month:02d}-{i:02d}T20:00:00")
            client.put("/api/watchlist/RISER", json={"note": f"{month} {i}"})
            backup.auto()
    kept = backup.names()
    assert len(kept) == 30 and kept[0] == "stock-analyser-2026-05-28.json" and kept[-1] == "stock-analyser-2026-04-27.json"


def test_a_folder_that_cannot_be_used_is_reported_and_harmless(full, at, monkeypatch, tmp_path):
    blocked = tmp_path / "a file"
    blocked.write_text("x")
    monkeypatch.setattr(config, "BACKUP_DIR", blocked / "backups")
    backup.auto()
    assert "could not be saved" in full.get("/api/backup").json()["error"]
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "good")
    backup.auto()
    assert full.get("/api/backup").json()["error"] is None and len(backup.names()) == 1


# ---- bringing it back ----
def test_everything_comes_back(full):
    before = state(full)
    copy = full.get("/api/backup/file")
    assert "attachment" in copy.headers["content-disposition"] and "2026-04-08" in copy.headers["content-disposition"]
    assert "పై చూడండి" in copy.content.decode("utf-8")
    wipe(full)
    assert state(full) != before
    seen = full.post("/api/backup/read", content=copy.content).json()
    assert seen["counts"] == {"shares": 1, "sales": 1, "dividends": 1, "watched": 1, "alerts": 2, "screens": 0}
    assert state(full)["owned"] == []  # looking changes nothing
    assert full.post("/api/backup/restore", content=copy.content).status_code == 200
    assert state(full) == before and full.get("/api/status").json()["unread_alerts"] == 0


def test_bringing_back_an_old_copy_can_be_undone(full, at):
    backup.auto()
    at("2026-04-09T20:00:00")
    full.post("/api/portfolio", json={"symbol": "FALLER", "quantity": 7, "price": 70})
    full.put("/api/settings/weights", json={"momentum": 40, "quality": 35, "valuation": 25})
    newer = state(full)
    assert full.post("/api/backup/restore?name=stock-analyser-2026-04-08.json").status_code == 200
    assert [o[0] for o in state(full)["owned"]] == ["RISER"] and state(full)["weights"]["momentum"] == 50
    undo = [f for f in full.get("/api/backup").json()["files"] if f["before_restore"]]
    assert len(undo) == 1 and undo[0]["counts"]["shares"] == 2
    full.post("/api/backup/restore?name=" + undo[0]["name"])
    assert state(full) == newer


def test_unusable_files_change_nothing(full):
    before, good = state(full), full.get("/api/backup/file").json()

    def problem(raw):
        a, b = full.post("/api/backup/read", content=raw), full.post("/api/backup/restore", content=raw)
        assert a.status_code == b.status_code == 422 and a.json() == b.json()
        return a.json()["detail"]
    text = json.dumps(good)
    assert "not a Stock Analyser backup" in problem(b"hello") and "not a Stock" in problem(b'{"app": "Other"}') and "not a Stock" in problem(b"[1]") and "not a Stock" in problem(b"")
    assert "not a Stock" in problem(text[: len(text) // 2].encode())  # half a file
    assert "was changed" in problem(text.replace("50.25", "5.25").encode())
    assert "newer version" in problem(json.dumps({**good, "version": 99}).encode())
    assert state(full) == before and files() == []


@pytest.mark.parametrize("spoil", [
    lambda t: t["holdings"][0].update(price=0), lambda t: t["holdings"][0].update(quantity="100"), lambda t: t["holdings"][0].update(as_of="yesterday"), lambda t: t["holdings"][0].pop("price"),
    lambda t: t["sales"][0].update(buy_price=-1), lambda t: t["watchlist"][0].update(note=None), lambda t: t["watchlist"].append("x"), lambda t: t["alerts"][0].update(kind="other"),
    lambda t: t["watchlist"].append(dict(t["watchlist"][0])), lambda t: t["screens"].append({"id": 1, "name": "x", "rules": "{"})])
def test_wrong_values_are_refused_even_with_a_right_check(full, spoil):
    before, found = state(full), full.get("/api/backup/file").json()
    spoil(found["data"]["tables"])
    found["check"] = backup._check(found["data"])
    r = full.post("/api/backup/restore", content=json.dumps(found))
    assert r.status_code == 422 and "damaged" in r.json()["detail"] and state(full) == before


def test_unknown_columns_are_ignored_and_older_copies_still_work(full):
    before, found = state(full), full.get("/api/backup/file").json()
    found["data"]["tables"]["holdings"][0]["extra) VALUES(1);--"] = "x"
    del found["data"]["tables"]["screens"]
    found["data"]["settings"]["formula"] = 1
    found["check"] = backup._check(found["data"])
    assert full.post("/api/backup/restore", content=json.dumps(found)).status_code == 200 and state(full) == before


def test_only_files_from_the_list_can_be_named(full):
    for name in ("../stocks.db", "stock-analyser-2020-01-01.json", "", "C:\\x.json"):
        assert full.post("/api/backup/restore", params={"name": name}).status_code == 404
    from .test_app import TestClient, app
    empty = TestClient(app)
    wipe(empty)
    assert empty.get("/api/backup/file").status_code == 409


# ---- when the database is lost ----
@pytest.mark.parametrize("loss", ["deleted", "damaged"])
def test_a_lost_database_gets_the_users_data_back(full, loss, capsys):
    backup.auto()
    path = config.DB_PATH
    for end in ("-wal", "-shm"):
        path.with_name(path.name + end).unlink(missing_ok=True)
    path.unlink() if loss == "deleted" else path.write_bytes(b"this is not a database" * 500)
    backup.open_database()
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT quantity, price FROM holdings").fetchall() == [(60, 50.25)] and con.execute("SELECT note FROM watchlist").fetchone()[0].startswith("₹90")
        assert con.execute("SELECT value FROM settings WHERE key='weights'").fetchone()[0].startswith('{"momentum": 50')
    con.close()
    assert "brought back" in capsys.readouterr().out
    kept = [p for p in path.parent.iterdir() if p.name.startswith("damaged-")]
    assert len(kept) == (loss == "damaged")


def test_a_normal_start_changes_nothing(full):
    before = state(full)
    backup.auto()
    full.delete("/api/watchlist/FALLER")
    backup.open_database()
    assert state(full)["watch"] == [] and state(full)["owned"] == before["owned"]


def test_a_new_app_without_copies_starts_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "new")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "new" / "stocks.db")
    backup.open_database()
    assert config.DB_PATH.exists() and not config.BACKUP_DIR.exists()


def test_backups_have_no_keys_and_are_not_uploaded(full, ready, monkeypatch):  # noqa: F811
    for key in ("UPSTOX_TOKEN", "TELEGRAM_BOT_TOKEN", "STREAMLIT_PASSWORD"):
        monkeypatch.setattr(config, key, "SECRET-" + key)
    full.put("/api/watchlist/RISER", json={"note": "my private words"})
    text = full.get("/api/backup/file").text
    assert "SECRET" not in text and "my private words" in text
    with ready.session() as con:
        assert "my private words" not in json.dumps([publish.results(con), publish.details(con)])
