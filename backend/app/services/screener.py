"""Finds stocks that pass a list of rules. Rules can only use the fields listed here."""
from ..analysis.indication import LEVELS

# key: (label, group, unit, multiply stored value by)
FIELDS = {
    "overall": ("Overall score", "Scores", "", 1), "quality": ("Quality score", "Scores", "", 1),
    "valuation": ("Valuation score", "Scores", "", 1), "momentum": ("Momentum score", "Scores", "", 1),
    "price": ("Price", "Price", "₹", 1), "change_pct": ("Change today", "Price", "%", 1),
    "week_pct": ("Change in a week", "Price", "%", 1), "month_pct": ("Change in a month", "Price", "%", 1),
    "ret6m": ("Change in 6 months", "Price", "%", 100), "ret12m": ("Change in a year", "Price", "%", 100),
    "vs_ret6m": ("6 months against Nifty 500", "Price", "%", 100), "above_50": ("Above 50-day average by", "Price", "%", 100),
    "above_200": ("Above 200-day average by", "Price", "%", 100), "from_high": ("Distance from year high", "Price", "%", 100),
    "rsi": ("RSI", "Price", "", 1), "delivery": ("Delivery today", "Price", "%", 1),
    "traded": ("Value traded a day", "Price", "₹ crore", 1e-7), "delivery_times": ("Delivery against normal", "Price", "times", 1),
    "pe": ("P/E", "Company", "", 1), "pb": ("P/B", "Company", "", 1), "roe": ("ROE", "Company", "%", 100),
    "roce": ("ROCE", "Company", "%", 100), "debt_equity": ("Debt / equity", "Company", "", 1),
    "interest_cover": ("Interest cover", "Company", "times", 1), "market_cap": ("Market value", "Company", "₹ crore", 1e-7),
    "sales_growth": ("Sales growth per year", "Company", "%", 100), "profit_growth": ("Profit growth per year", "Company", "%", 100),
    "sales_yoy": ("Latest quarter sales growth", "Company", "%", 100),
    "profit_yoy": ("Latest quarter profit growth", "Company", "%", 100),
}
OPS = {"above": lambda a, b: a > b, "below": lambda a, b: a < b, "at_least": lambda a, b: a >= b, "at_most": lambda a, b: a <= b}
AVERAGES = {"sma50", "sma200"}  # what a price can be compared with, besides a number
GROUPS = {"all": lambda m: True, "nifty500": lambda m: m["in_nifty500"], "nifty50": lambda m: m["in_nifty50"], "banks": lambda m: m["industry"] == "Financial Services",
          "it": lambda m: m["industry"] == "Information Technology"}

PRESETS = [
    {"id": "quality-rising", "name": "Good quality, rising price", "icon": "shield", "rules": [
        {"field": "quality", "op": "at_least", "value": 65}, {"field": "price", "op": "above", "value": "sma200"},
        {"field": "momentum", "op": "at_least", "value": 60}]},
    {"id": "strong-momentum", "name": "Strong momentum", "icon": "zap", "rules": [
        {"field": "momentum", "op": "at_least", "value": 80}]},
    {"id": "low-debt-growing", "name": "Low debt, growing", "icon": "up", "rules": [
        {"field": "debt_equity", "op": "at_most", "value": 0.3}, {"field": "sales_growth", "op": "at_least", "value": 12},
        {"field": "profit_growth", "op": "at_least", "value": 15}]},
    {"id": "high-delivery", "name": "High delivery buying", "icon": "truck", "rules": [
        {"field": "delivery", "op": "at_least", "value": 60}, {"field": "delivery_times", "op": "at_least", "value": 1.2},
        {"field": "change_pct", "op": "above", "value": 0}]},
    {"id": "near-high", "name": "Near year high", "icon": "peak", "rules": [
        {"field": "from_high", "op": "at_least", "value": -3}]},
    {"id": "quality-fallen", "name": "Good quality, price fell", "icon": "dip", "rules": [
        {"field": "quality", "op": "at_least", "value": 65}, {"field": "from_high", "op": "at_most", "value": -25}]},
]


def check(rules: list[dict]) -> None:
    for r in rules:
        if r.get("field") not in FIELDS or r.get("op") not in OPS:
            raise ValueError("One of the rules uses something the screener does not know")
        if isinstance(r.get("value"), str):
            if r["field"] != "price" or r["value"] not in AVERAGES:
                raise ValueError("Only the price can be compared with an average")
        elif not isinstance(r.get("value"), (int, float)):
            raise ValueError("Every rule needs a number")


def field_value(m: dict, field: str):
    if field == "delivery_times":
        return m["delivery"] / m["delivery_avg"] if m.get("delivery") is not None and m.get("delivery_avg") else None
    x = m.get(field)
    return None if x is None else x * FIELDS[field][3]


def passes(m: dict, rules: list[dict]) -> bool:
    for r in rules:
        left = field_value(m, r["field"])
        right = m.get(r["value"]) if isinstance(r["value"], str) else r["value"]
        if left is None or right is None or not OPS[r["op"]](left, right):
            return False
    return True


def run(stocks: list[dict], rules: list[dict], group: str = "all") -> list[dict]:
    check(rules)
    found = [m for m in stocks if GROUPS[group](m) and m["indication"] in LEVELS and passes(m, rules)]
    return sorted(found, key=lambda m: -(m["overall"] or 0))
