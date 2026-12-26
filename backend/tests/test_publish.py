import json
import subprocess
import sys

import pytest

from app import config
from app.services import publish, scoring

from .test_app import ready  # noqa: F401  (two scored stocks)

sys.path.append(str(publish.FOLDER))
import sealed  # noqa: E402

WORD = "test-only-password-1"


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def project(tmp_path_factory, monkeypatch, ready):  # noqa: F811
    """A small project folder with its own git repository, and a stand-in for GitHub on this computer."""
    base = tmp_path_factory.mktemp("git")
    here, github = base / "project", base / "github.git"
    subprocess.run(["git", "init", "-q", "--bare", str(github)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "work", str(here)], check=True)
    for k, v in (("user.name", "Test"), ("user.email", "test@example.com")):
        git(here, "config", k, v)
    (here / "notes.txt").write_text("unfinished work")
    git(here, "remote", "add", "origin", str(github))
    monkeypatch.setattr(config, "ROOT", here)
    monkeypatch.setattr(config, "STREAMLIT_PASSWORD", WORD)
    return here, github


def test_file_opens_only_with_the_right_password_and_unchanged():
    blob = sealed.lock({"a": "₹1"}, WORD)
    assert sealed.unlock(blob, f" {WORD} ") == {"a": "₹1"}
    assert blob != sealed.lock({"a": "₹1"}, WORD)  # never the same twice
    with pytest.raises(sealed.WrongPassword):
        sealed.unlock(blob, "test-only-password-2")
    with pytest.raises(sealed.WrongPassword):
        sealed.unlock(blob[:-1] + bytes([blob[-1] ^ 1]), WORD)
    with pytest.raises(sealed.BadFile):
        sealed.unlock(b"<html>not found</html>" * 5, WORD)
    with pytest.raises(ValueError):
        sealed.lock({}, "short")


def test_results_hold_what_the_page_needs_and_nothing_private(ready, monkeypatch):  # noqa: F811
    for key in ("UPSTOX_TOKEN", "TELEGRAM_BOT_TOKEN", "STREAMLIT_PASSWORD"):
        monkeypatch.setattr(config, key, "SECRET-VALUE-123")
    with ready.session() as con:
        con.execute("INSERT INTO watchlist VALUES('RISER','my private note','2026-01-01')")
        data = publish.results(con)
        riser = scoring.snapshot(con, "RISER")
    row = next(s for s in data["stocks"] if s["symbol"] == "RISER")
    assert row["score"] == pytest.approx(riser["overall"], abs=0.001) and row["for"] == riser["for"] and row["was"] and row["since"]
    assert [m["name"] for m in data["markets"]] == ["Nifty 50", "Nifty 500"]
    text = json.dumps(data)
    assert "SECRET" not in text and "private note" not in text


def test_upload_is_one_commit_and_leaves_the_project_alone(project):
    here, github = project
    assert publish.needed() and publish.publish() and not publish.needed()
    first = git(github, "rev-parse", publish.BRANCH)
    scoring.reweigh({"momentum": 50, "quality": 30, "valuation": 20})
    assert publish.needed() and publish.publish()  # new weights are a new result
    assert git(github, "rev-parse", publish.BRANCH) != first
    assert git(github, "rev-list", "--count", publish.BRANCH) == "1"
    assert git(github, "ls-tree", "--name-only", publish.BRANCH).split() == ["README.md", "details.bin", "latest.bin"]
    assert git(github, "branch", "--format=%(refname:short)") == publish.BRANCH  # no other branch was sent
    assert git(here, "count-objects").startswith("0 objects")  # nothing was added to the project's own repository
    assert git(here, "status", "--short") == "?? notes.txt" and git(here, "branch", "--show-current") == "work"
    blob = subprocess.run(["git", "-C", str(github), "show", f"{publish.BRANCH}:latest.bin"], check=True, capture_output=True).stdout
    assert len(sealed.unlock(blob, WORD)["stocks"]) == 2


def test_never_uploads_from_a_repository_further_up(project, monkeypatch):
    here, github = project
    inside = here / "copy"
    inside.mkdir()
    monkeypatch.setattr(config, "ROOT", inside)  # like a project folder inside a home folder that is a repository
    assert publish.publish() is False
    assert git(github, "branch") == ""


def test_a_failed_upload_is_shown_and_tried_again(project, ready):  # noqa: F811
    here, _ = project
    git(here, "remote", "set-url", "origin", str(here / "missing.git"))
    assert publish.publish() is False and publish.needed()
    with ready.session() as con:
        assert "publish.bat" in ready.one(con, "SELECT error FROM sources WHERE source='online'")["error"]


def test_off_without_a_password(ready):  # noqa: F811
    assert not publish.enabled() and not publish.needed()


def test_password_is_made_once_and_kept_in_env(tmp_path, monkeypatch):
    from app import publish_now
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "STREAMLIT_PASSWORD", "")
    (tmp_path / ".env").write_text("UPSTOX_TOKEN=abc\nSTREAMLIT_PASSWORD=\n", encoding="utf-8")
    publish_now.make_password()
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "UPSTOX_TOKEN=abc" in text and text.count("STREAMLIT_PASSWORD=") == 1
    assert f"STREAMLIT_PASSWORD={config.STREAMLIT_PASSWORD}" in text and len(config.STREAMLIT_PASSWORD) == 23


def test_details_hold_the_chart_results_and_last_backtest(ready):  # noqa: F811
    with ready.session() as con:
        empty = publish.details(con)
        con.execute("INSERT INTO backtests(created_at,params,summary,result) VALUES('2026-12-26','{\"buy\":75}','{}',?)",
                    (json.dumps({"from": "a", "to": "b", "summary": {"cagr": 1}, "years": [], "curve": [], "trades": [{"symbol": "X"}] * 99, "extra": 1}),))
        full = publish.details(con)
        price = scoring.snapshot(con, "RISER")["price"]
    assert empty["backtest"] is None and len(full["backtest"]["trades"]) == 60 and full["backtest"]["params"] == {"buy": 75}
    assert len(full["days"]) == 250 == len(full["prices"]["RISER"]) and full["prices"]["RISER"][-1] == pytest.approx(price, rel=1e-4)
    year = full["results"]["RISER"]["A"]
    assert year["days"][-1] == "2026-03-31" and year["Net profit"][-1] == pytest.approx(100 / 1e7, abs=0.01) and "Debt" not in year


def test_the_pages_screener_agrees_with_the_app(ready):  # noqa: F811
    from app.services import screener
    ops = {"above": lambda a, b: a > b, "below": lambda a, b: a < b, "at_least": lambda a, b: a >= b, "at_most": lambda a, b: a <= b}
    with ready.session() as con:
        data, stocks = publish.results(con), scoring.snapshots(con)
    at = {f["key"]: i for i, f in enumerate(data["fields"])}
    for mine, theirs in zip(screener.PRESETS, data["presets"]):
        online = {s["symbol"] for s in data["stocks"] if all(s["facts"][at[r["field"]]] is not None and ops[r["op"]](s["facts"][at[r["field"]]], r["value"]) for r in theirs["rules"])}
        assert online == {m["symbol"] for m in screener.run(stocks, mine["rules"])}, mine["name"]
