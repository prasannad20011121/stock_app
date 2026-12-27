"""The shares the user owns. Everything here stays in the database on this computer: it is never uploaded.

The quantity and average price are what the user or their broker said on one day ('as_of'). A split or bonus after
that day is applied when reading, so a 5-for-1 split does not look like an 80% loss."""
from .. import config, db
from ..analysis.indication import LEVELS
from . import events, live, scoring

BIG_STOCK, BIG_INDUSTRY = 0.25, 0.40  # shares of the money above which it is worth a mention


def today() -> str:
    return config.now_ist().date().isoformat()


def holdings(con) -> list[dict]:
    out = []
    for h in db.rows(con, "SELECT h.*, s.name, s.industry FROM holdings h JOIN stocks s USING(symbol) ORDER BY h.added_at"):
        changes = db.rows(con, "SELECT date, ratio FROM splits WHERE symbol=? AND date>? ORDER BY date", (h["symbol"], h["as_of"]))
        for c in changes:
            h["quantity"], h["price"] = h["quantity"] * c["ratio"], h["price"] / c["ratio"]
        h["split_on"] = changes[-1]["date"] if changes else None
        out.append(h)
    return out


def save(con, symbol: str, quantity: float, price: float) -> None:
    """Set what is owned now, replacing anything saved for this stock."""
    con.execute("INSERT INTO holdings(symbol,quantity,price,as_of,added_at) VALUES(?,?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET "
                "quantity=excluded.quantity, price=excluded.price, as_of=excluded.as_of", (symbol, quantity, price, today(), config.now_ist().isoformat()))


def buy(con, symbol: str, quantity: float, price: float) -> None:
    """Add shares. If the stock is already owned, the average price is worked out again."""
    have = next((h for h in holdings(con) if h["symbol"] == symbol), None)
    if have:
        price = (have["quantity"] * have["price"] + quantity * price) / (have["quantity"] + quantity)
        quantity += have["quantity"]
    save(con, symbol, quantity, price)


def view(con) -> dict:
    """Every share owned, the totals, and facts worth knowing. Uses prices from during the day when there are any."""
    owned = holdings(con)
    now = live.get([h["symbol"] for h in owned]) if owned else {"prices": {}, "market_open": False, "source": None, "error": None}
    rows = []
    for h in owned:
        m, quote = scoring.snapshot(con, h["symbol"]) or {}, now["prices"].get(h["symbol"])
        price = quote["price"] if quote else m.get("price")
        change = quote["change_pct"] if quote else m.get("change_pct")
        paid = h["quantity"] * h["price"]
        value = h["quantity"] * price if price else None
        past = db.rows(con, "SELECT indication FROM scores WHERE symbol=? ORDER BY date DESC LIMIT 2", (h["symbol"],))
        rows.append({
            "symbol": h["symbol"], "name": h["name"], "industry": h["industry"], "quantity": h["quantity"], "buy_price": h["price"], "split_on": h["split_on"],
            "price": price, "change_pct": change, "paid": paid, "value": value, "gain": value - paid if value is not None else None,
            "gain_pct": (value / paid - 1) * 100 if value is not None and paid else None,
            "today": value - value / (1 + change / 100) if value is not None and change is not None else None,
            "overall": m.get("overall"), "indication": m.get("indication"), "was": past[1]["indication"] if len(past) > 1 else None,
            "thin": bool(m.get("thin")), "why": (m.get("against") or [None])[0], "date": m.get("date")})
    priced = [r for r in rows if r["value"] is not None]
    total = sum(r["value"] for r in priced)
    for r in rows:
        r["share"] = r["value"] / total if r["value"] is not None and total else None
    paid, moved = sum(r["paid"] for r in priced), sum(r["today"] or 0 for r in priced)
    industries: dict[str, float] = {}
    for r in priced:
        industries[r["industry"]] = industries.get(r["industry"], 0) + r["value"]
    rows.sort(key=lambda r: -(r["value"] or 0))
    return {
        "rows": rows, "market_open": now["market_open"], "source": now["source"] if now["prices"] else None, "date": max((r["date"] for r in rows if r["date"]), default=None),
        "total": {"paid": paid, "value": total, "gain": total - paid, "gain_pct": (total / paid - 1) * 100 if paid else None,
                  "today": moved, "today_pct": moved / (total - moved) * 100 if total - moved else None},
        "levels": {k: sum(r["value"] for r in priced if r["indication"] == k) for k in LEVELS},
        "industries": [{"name": k, "value": v, "share": v / total} for k, v in sorted(industries.items(), key=lambda x: -x[1])] if total else [],
        "notes": notes(rows, industries, total), "events": events.coming(con, {r["symbol"]: r["quantity"] for r in rows}, {r["symbol"] for r in rows}), "days": db.rows(con, "SELECT date, paid, value FROM portfolio_days ORDER BY date")}


def _names(rows: list[dict]) -> str:
    names = [r["name"].removesuffix(" Ltd.").removesuffix(" Limited") for r in rows]
    return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def notes(rows: list[dict], industries: dict[str, float], total: float) -> list[dict]:
    """Plain facts, most important first. They describe the portfolio and do not say what to buy or sell."""
    out = []
    say = lambda tone, text: out.append({"tone": tone, "text": text})
    order = {k: i for i, k in enumerate(LEVELS)}
    fell = [r for r in rows if r["was"] in order and r["indication"] in order and order[r["indication"]] > order[r["was"]]]
    low = [r for r in rows if r["indication"] in ("Weak", "Avoid")]
    if fell:
        say("bad", f"Indication fell in the latest update: {_names(fell)}.")
    if low:
        say("bad", f"Rated Weak or Avoid: {_names(low)}.")
    thin = [r for r in rows if r["thin"]]
    if thin:
        say("bad", f"Hardly trades, so it can be hard to sell: {_names(thin)}.")
    if total and len(rows) >= 4:
        top = rows[0]
        if (top["share"] or 0) > BIG_STOCK:
            say("bad", f"{top['share'] * 100:.0f}% of the money is in one stock, {_names([top])}. A fall there would hit the whole portfolio.")
        name, value = max(industries.items(), key=lambda x: x[1])
        if value / total > BIG_INDUSTRY:
            say("bad", f"{value / total * 100:.0f}% of the money is in one industry, {name}.")
    if rows and not out:
        say("good", "Nothing stands out: no Weak or Avoid ratings, and the money is spread out." if len(rows) >= 4 else "Nothing stands out right now.")
    return out


def save_day(con) -> None:
    """Remember the total at the official closing prices, for the line over time."""
    paid = value = 0.0
    day = None
    for h in holdings(con):
        m = scoring.snapshot(con, h["symbol"])
        if m and m.get("price"):
            paid, value, day = paid + h["quantity"] * h["price"], value + h["quantity"] * m["price"], max(day or "", m["date"])
    if day:
        con.execute("INSERT OR REPLACE INTO portfolio_days VALUES(?,?,?)", (day, paid, value))
