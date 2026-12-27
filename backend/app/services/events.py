"""The calendar: result dates, dividends, splits, bonus shares and other company events, from NSE's daily reports."""
from datetime import date, timedelta

from .. import config, db

ORDER = ("results", "dividend", "bonus", "split", "rights", "buyback", "meeting", "other")


def today() -> date:
    return config.now_ist().date()


def save(con, day: str, actions: list[dict], meetings: list[dict]) -> None:
    """Add one day's report. Reports must be saved in order, because later ones correct earlier ones."""
    known = {r[0] for r in con.execute("SELECT symbol FROM stocks")}
    add = lambda e, source: con.execute("INSERT OR REPLACE INTO events(symbol,date,kind,title,detail,amount,period,source) VALUES(?,?,?,?,?,?,?,?)",
                                        (e["symbol"], e["date"], e["kind"], e["title"], e.get("detail", ""), e.get("amount"), e.get("period"), source))
    con.execute("DELETE FROM events WHERE source='action' AND date>=?", (day,))  # NSE lists all of them again, except withdrawn ones
    for e in actions:
        if e["symbol"] in known and e["date"] >= day:
            add(e, "action")
    for m in meetings:
        if m["symbol"] not in known:
            continue
        for old in m["cancel"]:
            con.execute("DELETE FROM events WHERE source='meeting' AND symbol=? AND date=?", (m["symbol"], old))
        if not m["date"] or m["date"] < day:
            continue
        if m["kind"] == "results":  # a new date for the same results replaces the old one, which companies do not always say
            con.execute("DELETE FROM events WHERE kind='results' AND symbol=? AND date>=? AND (period IS ? OR period IS NULL OR ? IS NULL)", (m["symbol"], day, m["period"], m["period"]))
        add(m, "meeting")


def _show(e: dict, owned: dict[str, float]) -> dict:
    quantity = owned.get(e["symbol"])
    return {"symbol": e["symbol"], "name": e["name"], "date": e["date"], "kind": e["kind"], "title": e["title"], "detail": e["detail"],
            "owned": quantity is not None, "cash": e["amount"] * quantity if e["amount"] and quantity else None}


def between(con, first: date, last: date | None, owned: dict[str, float], symbols=None) -> list[dict]:
    """Events from first to last, in date order. owned is {symbol: how many shares}."""
    rows = db.rows(con, "SELECT e.*, s.name FROM events e JOIN stocks s USING(symbol) WHERE s.active=1 AND e.date>=? AND e.date<=?",
                   (first.isoformat(), last.isoformat() if last else "9999"))
    rows = [_show(e, owned) for e in rows if symbols is None or e["symbol"] in symbols]
    return sorted(rows, key=lambda e: (e["date"], ORDER.index(e["kind"]), e["name"]))


def coming(con, owned: dict[str, float], symbols, days: int = 60) -> list[dict]:
    return between(con, today(), today() + timedelta(days=days), owned, set(symbols))
