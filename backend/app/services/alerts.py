"""Decides when to alert, writes every alert to the log, and sends it to Telegram if set up."""
import logging

from .. import config, db
from ..analysis.indication import LEVELS, NO_DATA, money
from ..providers import telegram
from . import scoring

log = logging.getLogger("alerts")
MARK = {"Strong": "▲▲", "Positive": "▲", "Neutral": "■", "Weak": "▼", "Avoid": "▼▼"}


def fire(symbol: str, kind: str, title: str, message: str, tone: str, dedupe: str | None = None) -> bool:
    """Log first, then send, so an alert is never lost or sent twice. Returns False if already sent."""
    with db.session() as con:
        cur = con.execute("INSERT OR IGNORE INTO alert_log(sent_at,symbol,kind,title,message,tone,delivery,dedupe) "
                          "VALUES(?,?,?,?,?,?,?,?)", (config.now_ist().isoformat(), symbol, kind, title, message, tone,
                                                      "sending" if telegram.configured() else "app only", dedupe))
        if not cur.rowcount:
            return False
        row = cur.lastrowid
    if telegram.configured():
        try:
            telegram.send(f"{title}\n\n{message}")
            status, error = "sent", None
        except RuntimeError as e:
            status, error = "failed", str(e)
            log.warning("%s", e)
        with db.session() as con:
            con.execute("UPDATE alert_log SET delivery=? WHERE id=?", (status, row))
            db.mark_source(con, "telegram", error=error)
    return True


def check_indications() -> int:
    """Compare the two newest scored days for the stocks being followed."""
    with db.session() as con:
        days = [r[0] for r in con.execute("SELECT DISTINCT date FROM scores ORDER BY date DESC LIMIT 2")]
        rules = db.rows(con, "SELECT * FROM alerts WHERE kind='indication' AND enabled=1")
        if len(days) < 2 or not rules:
            return 0
        follow = {r["symbol"] for r in rules if r["symbol"]}
        if any(r["symbol"] is None for r in rules):
            follow |= {r[0] for r in con.execute("SELECT symbol FROM watchlist UNION SELECT symbol FROM holdings")}
        changed = db.rows(con, "SELECT a.symbol, a.indication AS now, b.indication AS was, a.momentum, b.momentum AS momentum_was "
                               "FROM scores a JOIN scores b ON a.symbol=b.symbol AND b.date=? WHERE a.date=? "
                               "AND a.indication<>b.indication", (days[1], days[0]))
        owned = {r[0] for r in con.execute("SELECT symbol FROM holdings")}
        facts = {c["symbol"]: scoring.snapshot(con, c["symbol"]) for c in changed if c["symbol"] in follow}
    sent = 0
    for c in changed:
        m = facts.get(c["symbol"])
        if not m or NO_DATA in (c["now"], c["was"]):
            continue
        better = LEVELS.index(c["now"]) < LEVELS.index(c["was"])
        why = (m["for"] if better else m["against"])[:2]
        change = f" ({m['change_pct']:+.2f}%)" if m.get("change_pct") is not None else ""
        text = ("You own this share. " if c["symbol"] in owned else "") + f"It was {c['was']} before.\nPrice {money(m['price'])}{change}\nScore {m['overall']:.0f} out of 100"
        if why:
            text += "\n\nWhy: " + ". ".join(why) + "."
        sent += fire(c["symbol"], "indication", f"{MARK[c['now']]} {m['name']} is now {c['now']}", text, c["now"].lower(),
                     f"indication:{c['symbol']}:{days[0]}")
    return sent


def check_prices(prices: dict[str, float]) -> int:
    """A price alert fires once when the price crosses its level, then waits until it crosses back."""
    sent = 0
    with db.session() as con:
        rules = db.rows(con, "SELECT a.*, s.name FROM alerts a JOIN stocks s USING(symbol) "
                             "WHERE a.enabled=1 AND a.kind IN ('price_above','price_below')")
    for r in rules:
        price = prices.get(r["symbol"])
        if not price:
            continue
        above = r["kind"] == "price_above"
        reached = price >= r["level"] if above else price <= r["level"]
        if reached and r["armed"]:
            with db.session() as con:
                con.execute("UPDATE alerts SET armed=0 WHERE id=?", (r["id"],))
            word = "above" if above else "below"
            sent += fire(r["symbol"], r["kind"], f"{r['name']} went {word} {money(r['level'])}",
                         f"Price now: ₹{price:,.2f}", "strong" if above else "weak")
        elif not reached and not r["armed"]:
            with db.session() as con:
                con.execute("UPDATE alerts SET armed=1 WHERE id=?", (r["id"],))
    return sent
