"""Runs the online page without a browser. Needs: pip install -r streamlit_app/requirements.txt pytest"""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

FOLDER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FOLDER))
import look  # noqa: E402
from sealed import lock  # noqa: E402

WORD = "test-only-password-1"


def stock(symbol, score, level, was, **more):
    return {"symbol": symbol, "name": f"{symbol} <b>& Sons</b> Ltd.", "industry": "Chemicals", "nifty50": False, "price": 1234.5, "change": -1.2, "quality": 80.0, "valuation": 50.0, "momentum": 60.0,
            "score": score, "indication": level, "was": was, "since": "2026-12-01", "since_start": False, "for": ["Good <script>alert(1)</script>"], "against": [], "pe": 20.0, "pb": 2.0, "roe": 0.2, "roce": 0.2,
            "debt": 0.1, "value": 5e10, "peer_pe": 25.0, "peer_pb": 3.0, "peer_roe": 0.1, "peer_roce": 0.1, "peer_debt": 0.2, "low": 900.0, "high": 1500.0, "rsi": 55.0, "lender": False, "loss": False,
            "results": "2026-09-30", "old": False, "line": [1.0, 2.0, 3.0], **more}


@pytest.fixture
def page(tmp_path, monkeypatch):
    def open_page(day=date.today()):
        nothing = dict.fromkeys(("price", "change", "quality", "valuation", "momentum", "pe", "pb", "roe", "roce", "debt", "value", "low", "high", "rsi", "results", "line"))
        data = {"version": 1, "date": day.isoformat(), "before": None, "levels": list(look.COLORS), "markets": [{"name": n, "value": 25000.0, "change": 0.5, "line": [["a", 1.0], ["b", 2.0]]} for n in ("Nifty 50", "Nifty 500")],
                "stocks": [stock("AAA", 75.0, "Strong", "Positive"), stock("BBB", 45.0, "Neutral", "Neutral"), stock("NEW", None, "Not enough data", None, **nothing)]}
        (tmp_path / "latest.bin").write_bytes(lock(data, WORD))
        monkeypatch.setenv("DATA_URL", (tmp_path / "latest.bin").as_uri())
        return AppTest.from_file(str(FOLDER / "app.py"), default_timeout=60).run()
    return open_page


def enter(app, word):
    app.text_input[0].set_value(word)
    return app.button[0].click().run()


def test_nothing_is_shown_without_the_password(page):
    app = page()
    assert not app.exception and len(app.text_input) == 1 and not app.subheader
    app = enter(app, "wrong-password-1")
    assert app.error[0].value == "That password is not right." and not app.subheader
    app = enter(app, WORD)
    assert not app.exception and [s.value for s in app.subheader][0] == "Top rated now"


def test_every_page_opens_even_with_missing_figures(page):
    app = enter(page(), WORD)
    app.session_state["symbol"] = "NEW"
    for function in ("listing", "stock"):
        # AppTest cannot click the top menu, so run the other pages' code directly
        source = (FOLDER / "app.py").read_text(encoding="utf-8").replace("page.run()", f"{function}()")
        other = AppTest.from_string(f"import sys; sys.path.insert(0, {str(FOLDER)!r})\n" + source, default_timeout=60)
        other.session_state["password"], other.session_state["symbol"] = WORD, "NEW"
        other.run()
        assert not other.exception, other.exception
    assert not app.exception


def test_old_results_give_a_warning(page):
    assert "may be switched off" in enter(page(date.today() - timedelta(days=9)), WORD).warning[0].value


def test_missing_file_gives_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_URL", (tmp_path / "none.bin").as_uri())
    app = AppTest.from_file(str(FOLDER / "app.py"), default_timeout=60).run()
    assert not app.exception and app.error


def test_text_is_escaped_and_numbers_match_the_main_app():
    assert "<script>" not in look.reasons(["<script>alert(1)</script>"], True)
    assert [look.number(1234567.891), look.number(84.5, 0), look.number(None), look.percent(0.2404)] == ["12,34,567.89", "85", "–", "24.0%"]
