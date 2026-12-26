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
            "results": "2026-09-30", "old": False, "line": [1.0, 2.0, 3.0], "facts": [score, 20.0], **more}


@pytest.fixture
def page(tmp_path, monkeypatch):
    def open_page(day=date.today(), more=(), extra=True):
        nothing = dict.fromkeys(("price", "change", "quality", "valuation", "momentum", "pe", "pb", "roe", "roce", "debt", "value", "low", "high", "rsi", "results", "line"))
        data = {"version": 1, "date": day.isoformat(), "before": None, "levels": list(look.COLORS), "markets": [{"name": n, "value": 25000.0, "change": 0.5, "line": [["a", 1.0], ["b", 2.0]]} for n in ("Nifty 50", "Nifty 500")],
                "stocks": [stock("AAA", 75.0, "Strong", "Positive"), stock("BBB", 45.0, "Neutral", "Neutral"), stock("NEW", None, "Not enough data", None, **nothing), *more]}
        data["fields"] = [{"key": "overall", "label": "Overall score", "group": "Scores", "unit": ""}, {"key": "roe", "label": "ROE", "group": "Company", "unit": "%"}]
        data["presets"] = [{"name": "Good", "rules": [{"field": "overall", "op": "at_least", "value": 70}]}, {"name": "Everything", "rules": [{"field": "roe", "op": "above", "value": 0}]}]
        (tmp_path / "latest.bin").write_bytes(lock(data, WORD))
        if extra:
            days = [f"2026-{1 + i // 28:02}-{1 + i % 28:02}" for i in range(250)]
            year = {"days": ["2025-03-31", "2026-03-31"], "Sales": [900.0, 1000.0], "Net profit": [-5.0, 80.0], "Debt": [None, 3.0]}
            part = {"rule": 100.0, "market": 100.0, "list": 100.0, "rule_fall": 0.0, "market_fall": 0.0}
            summary = {"cagr": 30.0, "market_cagr": 10.0, "list_cagr": 20.0, "worst_fall": -30.0, "market_worst_fall": -35.0, "list_worst_fall": -40.0, "win_rate": 41.2, "wins": 7, "trades": 17, "avg_days": 100.0}
            (tmp_path / "details.bin").write_bytes(lock({"version": 1, "days": days, "prices": {"AAA": [None] * 10 + [100.0 + i for i in range(240)]}, "results": {"AAA": {"A": year, "Q": year}},
                "backtest": {"made": "2026-12-26T19:00:00+05:30", "from": "2018-01-01", "to": "2026-12-24", "params": {"buy": 75.0, "sell": 45.0, "slots": 20, "cost": 0.25}, "summary": summary,
                             "years": [{"year": 2025, "rule": -13.0, "list": 7.0, "market": 6.0}], "curve": [{"date": "2025-01-01", **part}, {"date": "2025-01-08", **part}],
                             "trades": [{"symbol": "AAA", "name": "AAA Ltd.", "bought": "2025-01-01", "sold": "2025-03-01", "days": 40, "return_pct": 12.0}]}}, WORD))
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


def show(function, symbol=None, **state):
    """AppTest cannot click the top menu, so another page's code is run directly."""
    source = (FOLDER / "app.py").read_text(encoding="utf-8").replace("page.run()", f"{function}()")
    app = AppTest.from_string(f"import sys; sys.path.insert(0, {str(FOLDER)!r})\n" + source, default_timeout=60)
    app.session_state["password"] = WORD
    for k, v in {"symbol": symbol, **state}.items():
        app.session_state[k] = v
    app.run()
    assert not app.exception, app.exception
    return app


def text_of(app):
    return " ".join(str(getattr(x, "value", "")) for x in [*app.markdown, *app.caption, *app.info, *app.warning, *app.subheader, *app.metric])


@pytest.mark.parametrize("extra", [True, False])
def test_every_page_opens_even_with_missing_figures(page, extra):
    page(extra=extra)
    for function in ("market", "listing", "screen", "backtest"):
        show(function)
    for symbol in ("AAA", "BBB", "NEW"):
        show("stock", symbol)


def test_results_and_news_of_a_stock(page, monkeypatch):
    import news
    page()
    app = show("stock", "AAA")
    view = next(b for b in app.button_group if "Results" in [str(getattr(o, "content", o)) for o in b.options])
    app = view.set_value("Results").run()
    assert not app.exception and "Quarterly results" in text_of(app) and "Yearly results" in text_of(app)

    def down(name):
        raise OSError("no internet")
    monkeypatch.setattr(news, "search", down)
    app = next(b for b in app.button_group if "Results" in [str(getattr(o, "content", o)) for o in b.options]).set_value("News").run()
    assert not app.exception and "news could not be reached" in text_of(app)


def test_screener_follows_the_rules(page):
    page()
    app = show("screen")
    assert "1 stock matches" in text_of(app)  # only AAA has 70 or more
    app = app.button_group[0].set_value("Everything").run()
    assert not app.exception and "2 stocks match" in text_of(app)  # NEW has no score


def test_backtest_shows_the_warning_and_the_fair_comparison(page):
    page()
    text = text_of(show("backtest"))
    assert "Read this before trusting" in text and "20.0% a year" in text and "30.0%" in text


def test_without_a_backtest_or_details_the_page_says_so(page, tmp_path):
    page(extra=False)
    assert "Run one in the main app" in text_of(show("backtest"))


def test_news_is_cleaned():
    import news
    item = lambda title, link, d: f"<item><title>{title} - Paper</title><link>{link}</link><pubDate>{d}</pubDate><source url='x'>Paper</source></item>"
    got = news.parse("<rss><channel>" + item("Old story", "https://a.in/1", "Mon, 21 Dec 2026 05:00:00 GMT") + item("New story", "https://a.in/2", "Thu, 24 Dec 2026 05:00:00 GMT")
                     + item("New story", "https://b.in/3", "Wed, 23 Dec 2026 05:00:00 GMT") + item("Bad", "javascript:alert(1)", "bad date") + "</channel></rss>")
    assert [(x["title"], x["source"]) for x in got] == [("New story", "Paper"), ("Old story", "Paper")]


def test_smaller_companies_are_hidden_until_asked_for(page):
    app = enter(page(more=[stock("BIGG", 60.0, "Positive", "Positive", nifty500=True), stock("TINY", 90.0, "Neutral", "Strong", nifty500=False, thin=True)]), WORD)
    assert not app.exception and app.button_group[0].value == "Nifty 500"
    assert not any("TINY" in b.key for b in app.button if b.key)


def test_old_results_give_a_warning(page):
    assert "may be switched off" in enter(page(date.today() - timedelta(days=9)), WORD).warning[0].value


def test_missing_file_gives_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_URL", (tmp_path / "none.bin").as_uri())
    app = AppTest.from_file(str(FOLDER / "app.py"), default_timeout=60).run()
    assert not app.exception and app.error


def test_text_is_escaped_and_numbers_match_the_main_app():
    assert "<script>" not in look.reasons(["<script>alert(1)</script>"], True)
    assert [look.number(1234567.891), look.number(84.5, 0), look.number(None), look.percent(0.2404)] == ["12,34,567.89", "85", "–", "24.0%"]
