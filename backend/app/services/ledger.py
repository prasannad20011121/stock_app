"""What the user owns, has sold, and has received as dividends. All of it stays in the database on this computer.

The quantity and average price of a share are what the user or their broker said on one day ('as_of'). A split or
bonus after that day is applied when reading, so a 5-for-1 split does not look like an 80% loss."""
from datetime import date

from .. import config, db

NONE_LEFT = 1e-6


class Wrong(ValueError):
    """Something the user entered does not fit. The message is shown to them."""


def today() -> str:
    return config.now_ist().date().isoformat()


def ratio(con, symbol: str, after: str, before: str = "9999") -> float:
    """How many shares one share became through splits and bonuses between two days, not counting the days themselves."""
    out = 1.0
    for r in con.execute("SELECT ratio FROM splits WHERE symbol=? AND date>? AND date<?", (symbol, after, before)):
        out *= r[0]
    return out


# ---- shares owned now ----
def holdings(con) -> list[dict]:
    out = []
    for h in db.rows(con, "SELECT h.*, s.name, s.industry FROM holdings h JOIN stocks s USING(symbol) ORDER BY h.added_at"):
        changes = db.rows(con, "SELECT date, ratio FROM splits WHERE symbol=? AND date>? ORDER BY date", (h["symbol"], h["as_of"]))
        for c in changes:
            h["quantity"], h["price"] = h["quantity"] * c["ratio"], h["price"] / c["ratio"]
        h["split_on"] = changes[-1]["date"] if changes else None
        out.append(h)
    return out


def _have(con, symbol: str) -> dict | None:
    return next((h for h in holdings(con) if h["symbol"] == symbol), None)


def save(con, symbol: str, quantity: float, price: float) -> None:
    """Set what is owned now, replacing anything saved for this stock."""
    credit(con)  # dividends up to today belong to the quantity owned until now
    con.execute("INSERT INTO holdings(symbol,quantity,price,as_of,added_at) VALUES(?,?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET "
                "quantity=excluded.quantity, price=excluded.price, as_of=excluded.as_of", (symbol, quantity, price, today(), config.now_ist().isoformat()))


def buy(con, symbol: str, quantity: float, price: float) -> None:
    """Add shares. If the stock is already owned, the average price is worked out again."""
    have = _have(con, symbol)
    if have:
        price = (have["quantity"] * have["price"] + quantity * price) / (have["quantity"] + quantity)
        quantity += have["quantity"]
    save(con, symbol, quantity, price)


def remove(con, symbol: str) -> None:
    """For a share added by mistake: nothing is kept, unless some of it was really sold."""
    con.execute("DELETE FROM holdings WHERE symbol=?", (symbol,))
    if not db.value(con, "SELECT 1 FROM sales WHERE symbol=?", (symbol,)):
        con.execute("DELETE FROM dividends WHERE symbol=? AND source='auto'", (symbol,))


# ---- dividends ----
def credit(con) -> None:
    """Count the dividends of owned shares whose day has come. Only days after the share was added are known to count."""
    for h in db.rows(con, "SELECT symbol, quantity, as_of FROM holdings"):
        for e in db.rows(con, "SELECT date, SUM(amount) AS amount FROM events WHERE symbol=? AND kind='dividend' AND amount>0 AND date>? AND date<=? GROUP BY date",
                         (h["symbol"], h["as_of"], today())):
            quantity = h["quantity"] * ratio(con, h["symbol"], h["as_of"], e["date"])
            con.execute("INSERT OR IGNORE INTO dividends(symbol,date,per_share,quantity,total,source) VALUES(?,?,?,?,?,'auto')",
                        (h["symbol"], e["date"], e["amount"], quantity, quantity * e["amount"]))


def _shift_dividends(con, symbol: str, day: str, quantity: float) -> None:
    """A sale entered late: shares sold on 'day' did not get the dividends after it."""
    for d in db.rows(con, "SELECT * FROM dividends WHERE symbol=? AND source='auto' AND date>?", (symbol, day)):
        left = max(0.0, d["quantity"] + quantity * ratio(con, symbol, day, d["date"]))
        con.execute("UPDATE dividends SET quantity=?, total=? WHERE id=?", (left, left * d["per_share"], d["id"]))


def add_dividend(con, symbol: str, day: str, total: float) -> None:
    con.execute("INSERT INTO dividends(symbol,date,total,source) VALUES(?,?,?,'manual')", (symbol, day, total))


def remove_dividend(con, number: int) -> None:
    """One counted by the app is hidden, not deleted, so that it does not come back."""
    con.execute("UPDATE dividends SET removed=1 WHERE id=?", (number,))


# ---- sales ----
def sell(con, symbol: str, quantity: float, price: float, day: str) -> None:
    """Take shares out of the list and keep the profit or loss, measured from the average buy price."""
    credit(con)
    have = _have(con, symbol)
    if not have:
        raise Wrong("This share is not in your portfolio")
    grown = ratio(con, symbol, day)  # one share sold then is this many today
    if quantity * grown > have["quantity"] * (1 + 1e-9):
        most = f"{have['quantity'] / grown:,.3f}".rstrip("0").rstrip(".")
        raise Wrong(f"You have only {most} of these shares" + (" (counted before the split)" if grown != 1 else ""))
    con.execute("INSERT INTO sales(symbol,date,quantity,buy_price,price,from_list,added_at) VALUES(?,?,?,?,?,1,?)",
                (symbol, day, quantity, have["price"] * grown, price, config.now_ist().isoformat()))
    _shift_dividends(con, symbol, day, -quantity)
    left = have["quantity"] - quantity * grown
    if left < NONE_LEFT:
        con.execute("DELETE FROM holdings WHERE symbol=?", (symbol,))
    else:
        save(con, symbol, left, have["price"])


def add_sale(con, symbol: str, quantity: float, buy_price: float, price: float, day: str) -> None:
    """A sale from before the app was used. It does not change the shares owned now."""
    con.execute("INSERT INTO sales(symbol,date,quantity,buy_price,price,from_list,added_at) VALUES(?,?,?,?,?,0,?)",
                (symbol, day, quantity, buy_price, price, config.now_ist().isoformat()))


def undo_sale(con, number: int) -> None:
    """Delete a sale. Shares that came out of the list go back into it."""
    s = db.one(con, "SELECT * FROM sales WHERE id=?", (number,))
    if not s:
        raise Wrong("That sale is no longer in the list")
    con.execute("DELETE FROM sales WHERE id=?", (number,))
    if s["from_list"]:
        grown = ratio(con, s["symbol"], s["date"])
        buy(con, s["symbol"], s["quantity"] * grown, s["buy_price"] / grown)
        _shift_dividends(con, s["symbol"], s["date"], s["quantity"])


# ---- the record ----
def financial_year(day: str) -> str:
    """India's runs from April to March: 2026-27."""
    d = date.fromisoformat(day)
    first = d.year if d.month >= 4 else d.year - 1
    return f"{first}-{(first + 1) % 100:02d}"


def history(con) -> dict:
    sales = db.rows(con, "SELECT x.id, x.symbol, COALESCE(s.name, x.symbol) AS name, x.date, x.quantity, x.buy_price, x.price, x.from_list "
                         "FROM sales x LEFT JOIN stocks s USING(symbol) ORDER BY x.date DESC, x.id DESC")
    for s in sales:
        s["profit"] = s["quantity"] * (s["price"] - s["buy_price"])
        s["profit_pct"] = (s["price"] / s["buy_price"] - 1) * 100
    dividends = db.rows(con, "SELECT x.id, x.symbol, COALESCE(s.name, x.symbol) AS name, x.date, x.per_share, x.quantity, x.total, x.source "
                             "FROM dividends x LEFT JOIN stocks s USING(symbol) WHERE x.removed=0 AND x.total>0 ORDER BY x.date DESC, x.id DESC")
    years: dict[str, dict] = {}
    for key, rows, amount in (("sold", sales, "profit"), ("dividends", dividends, "total")):
        for r in rows:
            y = years.setdefault(financial_year(r["date"]), {"sold": 0.0, "dividends": 0.0})
            y[key] += r[amount]
    return {"sales": sales, "dividends": dividends, "years": [{"name": k, **v} for k, v in sorted(years.items(), reverse=True)]}


def totals(con) -> dict:
    return {"sold": db.value(con, "SELECT COALESCE(SUM(quantity*(price-buy_price)),0) FROM sales"),
            "dividends": db.value(con, "SELECT COALESCE(SUM(total),0) FROM dividends WHERE removed=0")}
