import json
from datetime import date, datetime

import pytest

from app import config
from app.providers import nse, nse_events, telegram
from app.services import alerts, events, ingest, publish

from .conftest import add_stock
from .test_app import client, ready  # noqa: F401  (RISER and FALLER, already scored)

BC = "SERIES,SYMBOL,SECURITY,RECORD_DT,BC_STRT_DT,BC_END_DT,EX_DT,ND_STRT_DT,ND_END_DT,PURPOSE\nN0,105MCS28,MCS 10.5% 2028,2026-12-28,,,2026-12-28,,,INTEREST PAYMENT\n"
BM = "COMPANY NAME    SYMBOL     : BM DATE    : BM PURPOSE\n"


def bc(*rows):
    """Each share is listed twice by NSE, for its normal and its trade-to-trade series."""
    return BC + "".join(f"{series},{symbol},Name,{day},,,{day},,,{purpose}\n" for symbol, day, purpose in rows for series in ("BE", "EQ"))


def bm(*rows):
    return BM + "".join(f"Some Company Limited {symbol} : {day} : {words}\n" for symbol, day, words in rows)


def results(period="December 31, 2026"):
    return f"Financial Results To consider and approve the financial results for the period ended {period}"


# ---- NSE's short codes ----
@pytest.mark.parametrize("code, kind, title, amount", [
    ("INT DIV - RS 8.50 PER SH", "dividend", "Interim dividend of ₹8.50 a share", 8.5),
    ("DIV - RE 1 PER SHARE", "dividend", "Dividend of ₹1 a share", 1),
    ("INTDIV -RS 90PERSH", "dividend", "Interim dividend of ₹90 a share", 90),
    ("NTDIV - RE 1 PER SH", "dividend", "Interim dividend of ₹1 a share", 1),
    ("INTDV/SPDV - RS 110 & 50", "dividend", "Interim and special dividend of ₹160 a share", 160),
    ("DIV-RS1.20/SPLDIV-RE0.20", "dividend", "Final and special dividend of ₹1.40 a share", 1.4),
    ("SPLDIV - RS 90 PER SH", "dividend", "Special dividend of ₹90 a share", 90),
    ("FVSPLT FRM RS 10 TO RS 2", "split", "Share split: each share becomes 5", None),
    ("FV SPLT FRM RS 10 TO RE1", "split", "Share split: each share becomes 10", None),
    ("FV SPLT FRM RS 5 TO RS 2", "split", "Share split: every 2 shares become 5", None),
    ("CNSLDATNRE1 TO RS10", "split", "Shares joined: every 10 become 1", None),
    ("BONUS 1:1", "bonus", "Bonus: 1 free share for every 1", None),
    ("BONUS 3:2", "bonus", "Bonus: 3 free shares for every 2", None),
    ("RGHTS 19:295 @PRM RS 205", "rights", "Rights issue: 19 new shares for every 295", None),
    ("BUY BACK", "buyback", "Buyback: the day that decides who can take part", None),
    ("MERGER/DEMERGER", "other", "Merger or demerger", None),
    ("SOMETHING NEW", "other", "Something new", None)])
def test_short_codes_in_plain_words(code, kind, title, amount):
    got = nse_events.describe(code)
    assert [(e["kind"], e["title"], e["amount"]) for e in got] == [(kind, title, amount)]


def test_two_events_in_one_code_and_other_securities():
    assert [e["kind"] for e in nse_events.describe("BONUS 1:1/INTDIV - RS 5 PER SH")] == ["bonus", "dividend"]
    got = nse_events.parse_actions(bc(("IOC", "2026-12-30", "INT DIV - RS 3 PER SH"), ("LATER", "", "MERGER")))
    assert [(e["symbol"], e["date"], e["amount"]) for e in got] == [("IOC", "2026-12-30", 3)]  # once, no bonds, nothing without a date
    with pytest.raises(ValueError, match="empty"):
        nse_events.parse_actions("")


# ---- board meetings ----
def test_board_meetings_with_long_notices():
    text = bm(("TCS", "12-JAN-2027", "Financial Results/Dividend " + results()[18:]), ("ABC", "28-JAN-2027", "Financial Results Pursuant to Regulation 29,"))
    text += "this is to inform you of a meeting on Thursday, January 28, 2027,\nto approve results of the year ending on 31st March, 2027.\n"
    text += bm(("ONLY", "30-DEC-2026", "Other business matters To consider other business matters"), ("PAST", "23-DEC-2026", "Outcome of Board Meeting PAST : held on December 23, 2026."),
               ("CASH", "28-DEC-2026", "Fund Raising/Other business matters To consider Fund Raising"), ("Q2", "05-JAN-2027", "Financial Results To consider the results for Q2FY27."))
    got = [(m["symbol"], m["date"], m["title"], m["detail"]) for m in nse_events.parse_meetings(text)]
    assert got == [("TCS", "2027-01-12", "Results for October to December 2026", "The board may also decide on a dividend."), ("ABC", "2027-01-28", "Yearly results, to March 2027", ""),
                   ("CASH", "2026-12-28", "Board meeting about raising money", ""), ("Q2", "2027-01-05", "Company results", "")]


@pytest.mark.parametrize("day, words, cancel, new", [
    ("27-OCT-2026", "Board meeting Rescheduled X Limited has informed the Exchange that the meeting scheduled to be held on October 27, 2026 has been postponed", ["2026-10-27"], None),
    ("05-NOV-2026", "Financial Results ABC : 12-Nov-2026 :  The Company has informed the Exchange that a Board meeting to be held on November 05, 2026 has been re-scheduled. Further, the meeting will be held on November 12, 2026,  To consider and approve the financial results for the period ended September 30, 2026", ["2026-11-05"], "2026-11-12"),
    ("13-AUG-2026", "Financial Results/Other business matters X Limited has informed the Exchange that the Board Meeting, originally scheduled to be held on 08-Aug-2026 to consider the results, has been rescheduled to 13-Aug-2026.", ["2026-08-08"], "2026-08-13"),
    ("18-SEP-2026", "Fund Raising ABC :  The Company has informed the Exchange that a Meeting of the Board of Directors scheduled to be held on Friday, September 18, 2026, has been rescheduled to be held on Monday, September 21, 2026.", ["2026-09-18"], "2026-09-21"),
    ("20-NOV-2026", "Fund Raising The meeting of the Board to be held on 20-Nov-2026 has been cancelled.", ["2026-11-20"], None)])
def test_changed_dates(day, words, cancel, new):
    got = nse_events.parse_meetings(bm(("ABC", day, words)))
    assert len(got) == 1 and got[0]["cancel"] == cancel and got[0]["date"] == new


def test_later_reports_correct_earlier_ones(store):
    for s in ("AAA", "BBB", "CCC"):
        add_stock(s, isin=s)

    def report(day, actions=(), meetings=()):
        with store.session() as con:
            events.save(con, day, nse_events.parse_actions(bc(*actions)), nse_events.parse_meetings(bm(*meetings)))
            return [(e["symbol"], e["date"], e["kind"]) for e in store.rows(con, "SELECT * FROM events ORDER BY date, symbol, kind")]
    bonus, div, gone = ("AAA", "2026-12-23", "BONUS 3:1"), ("BBB", "2026-12-30", "DIV - RS 3 PER SH"), ("CCC", "2027-01-08", "DEMERGER")
    assert report("2026-12-22", [bonus, div, gone, ("NOTOURS", "2026-12-30", "BONUS 1:1")], [("AAA", "28-JAN-2027", results()), ("BBB", "29-DEC-2026", "Fund Raising To consider")]) == [
        ("AAA", "2026-12-23", "bonus"), ("BBB", "2026-12-29", "meeting"), ("BBB", "2026-12-30", "dividend"), ("CCC", "2027-01-08", "other"), ("AAA", "2027-01-28", "results")]
    # the bonus day has passed and stays; the demerger was withdrawn; the results moved without saying so; the meeting was cancelled
    assert report("2026-12-24", [div], [("AAA", "20-JAN-2027", results()), ("BBB", "29-DEC-2026", "Board meeting Rescheduled B Limited: the meeting has been cancelled")]) == [
        ("AAA", "2026-12-23", "bonus"), ("BBB", "2026-12-30", "dividend"), ("AAA", "2027-01-20", "results")]
    # results of a different period are a separate event, and reading a report twice changes nothing
    twice = [("AAA", "05-JAN-2027", results("September 30, 2026"))]
    assert report("2026-12-24", [div], twice) == report("2026-12-24", [div], twice) and len(report("2026-12-24", [div], twice)) == 4


# ---- reading NSE's reports ----
def full(**changed):
    return {"mcap": "x", "bc": bc(), "bm": bm(), **changed}


def test_every_report_is_read_once_and_in_order(store, monkeypatch):
    asked, answers = [], {}
    monkeypatch.setattr(config, "NSE_DELAY", 0)
    monkeypatch.setattr(nse, "report", lambda d: asked.append(d.isoformat()) or answers.get(d.isoformat()))
    monkeypatch.setattr(nse, "share_counts", lambda text: {"TCS": ("2026-12-24", 5.0)})
    ingest.read_reports()
    assert not asked  # no prices yet
    add_stock("TCS", isin="T")
    answers.update({"2026-12-22": full(bm=bm(("TCS", "12-JAN-2027", results()))), "2026-12-24": full()})
    with store.session() as con:
        store.set_setting(con, "nse_last", "2026-12-24")
    ingest.read_reports()
    ingest.read_reports()
    assert len(asked) == ingest.EVENT_DAYS + 1 and asked == sorted(asked) and asked[-1] == "2026-12-24"
    with store.session() as con:
        assert store.value(con, "SELECT count FROM shares WHERE symbol='TCS'") == 5.0 and store.value(con, "SELECT date FROM events") == "2027-01-12"
        store.set_setting(con, "nse_last", "2026-12-28")
    asked.clear()
    ingest.read_reports()  # the new day's report is not out yet
    with store.session() as con:
        assert store.get_setting(con, "reports_read") == "2026-12-27" and ingest.reports_due(con)
    answers["2026-12-28"] = full(bc="")
    ingest.read_reports()  # a broken file is not skipped
    with store.session() as con:
        assert ingest.reports_due(con) and "28 Dec" in store.value(con, "SELECT error FROM sources WHERE source='events'")
        assert store.value(con, "SELECT COUNT(*) FROM events") == 1
    answers["2026-12-28"] = full()
    ingest.read_reports()
    with store.session() as con:
        assert not ingest.reports_due(con) and store.value(con, "SELECT error FROM sources WHERE source='events'") is None


# ---- in the app ----
@pytest.fixture
def filled(client, ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "now_ist", lambda: datetime(2026, 4, 8, 19, 0, tzinfo=config.IST))
    with ready.session() as con:
        events.save(con, "2026-04-01", nse_events.parse_actions(bc(("RISER", "2026-04-09", "INT DIV - RS 8.50 PER SH"), ("FALLER", "2026-04-02", "BONUS 1:1"))),
                    nse_events.parse_meetings(bm(("FALLER", "20-APR-2026", results("March 31, 2026")))))
        ready.set_setting(con, "reports_read", "2026-04-07")
        con.execute("UPDATE stocks SET in_nifty500=0 WHERE symbol='FALLER'")
    return client


def test_calendar_shows_the_users_shares_and_the_cash_they_get(filled, ready):
    from app.services import scoring
    scoring.recompute()
    d = filled.get("/api/events").json()
    assert [(e["symbol"], e["owned"], e["cash"]) for e in d["events"]] == [("RISER", False, None)] and d["today"] == "2026-04-08" and d["read"] == "2026-04-07"
    assert [e["symbol"] for e in filled.get("/api/events?stocks=all").json()["events"]] == ["FALLER", "RISER", "FALLER"]
    filled.post("/api/portfolio", json={"symbol": "RISER", "quantity": 120, "price": 100})
    filled.put("/api/watchlist/FALLER")
    d = filled.get("/api/events").json()["events"]  # a watched share is shown even outside the Nifty 500
    assert [(e["symbol"], e["owned"], e["watched"], e["cash"]) for e in d] == [("FALLER", False, True, None), ("RISER", True, False, 1020), ("FALLER", False, True, None)]
    p = filled.get("/api/portfolio").json()["events"]
    assert [(e["symbol"], e["cash"]) for e in p] == [("RISER", 1020)]
    s = filled.get("/api/stocks/FALLER").json()["events"]
    assert [e["title"] for e in s["coming"]] == ["Yearly results, to March 2026"] and [e["kind"] for e in s["past"]] == ["bonus"]


def test_reminders_once_the_evening_before(filled, monkeypatch):
    sent = []
    monkeypatch.setattr(telegram, "configured", lambda: True)
    monkeypatch.setattr(telegram, "send", sent.append)
    assert alerts.check_events() == 0  # nothing owned or watched
    filled.post("/api/portfolio", json={"symbol": "RISER", "quantity": 1234, "price": 100})
    at = lambda *t: monkeypatch.setattr(config, "now_ist", lambda: datetime(2026, 4, *t, tzinfo=config.IST))
    at(8, 12, 0)
    assert alerts.check_events() == 0  # too early for tomorrow
    filled.put("/api/events/reminders", json={"on": False})
    at(8, 18, 30)
    assert alerts.check_events() == 0
    filled.put("/api/events/reminders", json={"on": True})
    assert alerts.check_events() == 1 and alerts.check_events() == 0
    assert "Interim dividend of ₹8.50" in sent[0] and "Tomorrow, Thursday 09 April" in sent[0] and "You own this share" in sent[0] and "1234" not in sent[0] and "10,489" not in sent[0]
    at(9, 8, 0)
    assert alerts.check_events() == 0  # already told
    filled.put("/api/watchlist/FALLER")
    at(17, 19, 0)  # Friday evening, and the results are on Monday
    assert alerts.check_events() == 1 and "Coming up, Monday 20 April" in sent[1]


def test_events_are_not_put_online(filled, ready):
    with ready.session() as con:
        everything = json.dumps([publish.results(con), publish.details(con)], ensure_ascii=False)
    assert "Interim dividend" not in everything and "Yearly results, to" not in everything


def test_a_day_without_a_report(monkeypatch):
    class Missing:
        status_code = 404
    monkeypatch.setattr(nse, "_get", lambda url: Missing())
    assert nse.report(date(2026, 12, 25)) is None
