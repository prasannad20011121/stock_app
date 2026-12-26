"""Turns the three scores into one indication, and explains it in plain words."""
import math
from datetime import date

LEVELS = ["Strong", "Positive", "Neutral", "Weak", "Avoid"]
CUTS = [70, 55, 40, 25]
THIN = 5e6  # rupees traded a day on average; below this a share is hard to sell and easy to push around
MARGIN = 2  # points past a cut before the indication changes, so it does not flip back and forth every day
NO_DATA = "Not enough data"


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def overall(quality, valuation, momentum, weights: dict) -> float | None:
    """Weighted average. None when less than 60% of the weight is available."""
    parts = [(weights["quality"], quality), (weights["valuation"], valuation), (weights["momentum"], momentum)]
    known = sum(w for w, v in parts if _ok(v))
    if known < 60:
        return None
    return sum(w * v for w, v in parts if _ok(v)) / known


def _level(score: float) -> int:
    return next((i for i, cut in enumerate(CUTS) if score >= cut), 4)


def decide(score, quality, above_200, before: str | None = None, held: bool = False) -> str:
    """before is the previous day's indication, if there is one. held is for shares that hardly trade, that NSE
    has put in its BZ group, whose Quality or Momentum is missing, or whose profit looks like a one-time gain: they are never better than Neutral."""
    if not _ok(score):
        return NO_DATA
    level = _level(score)
    if before in LEVELS:
        was = LEVELS.index(before)
        if level < was:
            level = min(was, _level(score - MARGIN))
        elif level > was:
            level = max(was, _level(score + MARGIN))
    if held or (_ok(quality) and quality < 35):
        level = max(level, 2)  # a weak company is never better than Neutral
    if above_200 is False or (above_200 is not None and not above_200):
        level = max(level, 1)  # below its 200-day average is never Strong
    return LEVELS[level]


def money(x: float) -> str:
    """₹ with Indian commas."""
    whole = f"{abs(x):.0f}"
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(groups + [tail])
    return ("−" if x < 0 else "") + "₹" + whole


def traded(x: float) -> str:
    return money(x) if x < 1e5 else f"₹{x / 1e5:.0f} lakh" if x < 1e7 else f"₹{x / 1e7:.0f} crore"


def reasons(m: dict) -> tuple[list[str], list[str]]:
    """Up to four reasons on each side, strongest first. m is one stock's snapshot."""
    good, bad = [], []
    pct = lambda x, d=1: f"{abs(x) * 100:.{d}f}%"

    def add(side, strength, text):
        side.append((strength, text))

    if m.get("series") == "BZ":
        add(bad, 11, "NSE has put it in its BZ group, for companies that have not followed its listing rules")
    elif m.get("series") == "BE":
        add(bad, 5, "NSE allows only delivery trades in it now, so it cannot be bought and sold on the same day")
    if "momentum" in m and not _ok(m["momentum"]):
        add(bad, 9.5, "It has too little price history to judge its trend, often because it was listed recently")
    if "quality" in m and not _ok(m["quality"]):
        add(bad, 9.5, "Its company results are missing, so its quality is not known")
    if m.get("thin"):
        add(bad, 10, f"It hardly trades: about {traded(m['traded'])} a day, so it can be hard to sell" if _ok(m.get("traded"))
            else "It hardly trades, so it can be hard to sell")
    price, s50, s200 = m.get("price"), m.get("sma50"), m.get("sma200")
    if _ok(s50) and _ok(s200):
        if price > s50 and price > s200:
            add(good, 9, f"Price is above its 50-day ({money(s50)}) and 200-day ({money(s200)}) averages")
        elif price < s50 and price < s200:
            add(bad, 9, f"Price is below its 50-day ({money(s50)}) and 200-day ({money(s200)}) averages")
        elif price < s200:
            add(bad, 7, f"Price is below its 200-day average of {money(s200)}")
        else:
            add(bad, 4, f"Price has slipped below its 50-day average of {money(s50)}")
    v = m.get("vs_ret6m")
    if _ok(v) and abs(v) > 0.08:
        add(good if v > 0 else bad, 6 + min(2, abs(v) * 4), f"{'Beat' if v > 0 else 'Behind'} the Nifty 500 by {pct(v, 0)} over 6 months")
    today = m.get("change_pct")
    if _ok(today) and abs(today) >= 5:
        add(good if today > 0 else bad, 6 if today < 0 else 4, f"{'Rose' if today > 0 else 'Fell'} {abs(today):.1f}% in the latest day")
    rsi = m.get("rsi")
    if _ok(rsi):
        if rsi >= 70:
            add(bad, 5, f"RSI is {rsi:.0f}, above the 70 level where rallies often slow")
        elif rsi <= 30:
            add(bad, 5, f"RSI is {rsi:.0f}, which shows heavy selling")
    far = m.get("from_high")
    if _ok(far):
        if far >= -0.02:
            add(good, 4, "Trading at or near its highest price in a year")
        elif far <= -0.3:
            add(bad, 6, f"{pct(far, 0)} below its highest price in a year")
    d, avg = m.get("delivery"), m.get("delivery_avg")
    if _ok(d) and _ok(avg) and avg > 0 and d > 1.2 * avg and d > 45:
        up = (m.get("change_pct") or 0) >= 0
        add(good if up else bad, 3, f"{d:.0f}% of shares traded were kept, against {avg:.0f}% normally, on a {'rising' if up else 'falling'} day")

    sales, profit = m.get("sales_yoy"), m.get("profit_yoy")
    if _ok(sales) and _ok(profit) and sales > 0.05 and profit > 0.05:
        add(good, 7, f"Sales up {pct(sales)} and profit up {pct(profit)} from a year ago")
    elif _ok(profit) and profit <= -0.1:
        add(bad, 7, f"Profit fell {pct(profit)} from a year ago" + (f" while sales rose {pct(sales)}" if _ok(sales) and sales > 0.05 else ""))
    elif _ok(sales) and sales <= -0.05:
        add(bad, 6, f"Sales fell {pct(sales)} from a year ago")
    if m.get("one_time"):
        add(bad, 9.8, f"Its profit is very large for its price (P/E of {m['pe']:.1f}). That is usually a one-time gain, so its Quality and Valuation may be too high")
    elif m.get("odd_year"):
        add(bad, 9.8, "Last year's profit had a one-time jump, so its ROE and Quality are higher than normal")
    if m.get("loss"):
        add(bad, 9, f"The company made a loss over the {m.get('profit_basis', 'last year')}")
    roe, peer = m.get("roe"), m.get("peer_roe")
    if _ok(roe):
        against = f", against an industry middle of {pct(peer)}" if _ok(peer) and peer > 0 else ""
        if roe >= 0.15 and (not _ok(peer) or roe > peer):
            add(good, 6, f"ROE is {pct(roe)}{against}")
        elif 0 <= roe < 0.08:
            add(bad, 6, f"ROE is only {pct(roe)}{against}")
    if not m.get("lender"):
        de = m.get("debt_equity")
        if _ok(de):
            if de <= 0.1:
                add(good, 5, f"Almost no debt: {de:.2f} times equity")
            elif de >= 1.5:
                add(bad, 7, f"High debt: {de:.1f} times equity")
        cover = m.get("interest_cover")
        if _ok(cover) and 0 < cover < 2:
            add(bad, 7, f"Profit covers its interest bill only {cover:.1f} times")
        cash = m.get("cash_conversion")
        if _ok(cash):
            if cash >= 1:
                add(good, 4, "Its profit is backed by cash coming in")
            elif cash < 0.4:
                add(bad, 5, "Little of its profit turned into cash")
    if m.get("negative_equity"):
        add(bad, 9, "It owes more than it owns")
    for col, name in (("pe", "P/E"), ("pb", "P/B")):
        x, peer = m.get(col), m.get("peer_" + col)
        if _ok(x) and _ok(peer) and peer > 0:
            if x > peer * 1.15:
                add(bad, 5 + min(2, x / peer - 1), f"{name} of {x:.1f} is above the industry middle of {peer:.1f}")
                break
            if x < peer * 0.85 and not m.get("loss") and not m.get("one_time"):
                add(good, 5, f"{name} of {x:.1f} is below the industry middle of {peer:.1f}")
                break
    if m.get("demerged"):
        when = date.fromisoformat(m["demerged"])
        add(bad, 8, f"Part of the business was separated in {when:%B %Y}, so its older results and P/E may mislead")
    if m.get("results_old"):
        add(bad, 3, "Its latest results in our data are old, so check them yourself")
    top = lambda side: [t for _, t in sorted(side, key=lambda x: -x[0])[:4]]
    return top(good), top(bad)
