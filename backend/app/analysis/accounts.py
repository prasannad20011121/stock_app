"""A company's accounts laid out as tables: profit and loss, balance sheet, cash flow and ratios.

Figures a company did not report stay empty (None): nothing is guessed. Banks and lenders have no normal sales, and
insurers no operating profit, so each of these gets its own rows."""
from datetime import date
from math import log

SALES, PROFIT = "OperatingRevenue", "NetIncome"
SPANS = (10, 5, 3)  # years of growth to show, when there are that many
Period = dict[str, float]


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _try(work, *args) -> float | None:
    try:
        return work(*args)
    except (KeyError, ZeroDivisionError, IndexError):
        return None


def kind_of(p: Period) -> str:
    return "normal" if "OperatingIncome" in p else "lender" if "NonInterestIncome" in p else "simple"


def _operating(p: Period) -> float:
    return p["OperatingIncome"] + p["ReconciledDepreciation"]


def _whole(p: Period) -> float:
    """Net profit before the part that belongs to other owners of its subsidiaries."""
    return p.get("NetIncomeIncludingNoncontrollingInterests", p[PROFIT])


def _payout(p: Period) -> float | None:
    return -p["CashDividendsPaid"] / _whole(p) if _whole(p) > 0 else None


def _tax(p: Period) -> float | None:
    return p["TaxProvision"] / p["PretaxIncome"] if p["PretaxIncome"] > 0 else None


def _rest(p: Period) -> float:
    return p[PROFIT] - (p["PretaxIncome"] - p["TaxProvision"])


# Yahoo leaves depreciation out of most quarters, so profit before it cannot be known there
AFTER = [("Expenses with depreciation", lambda p: p[SALES] - p["OperatingIncome"], "money", ""), ("Operating profit after depreciation", lambda p: p["OperatingIncome"], "money", "main"),
         ("Operating margin after depreciation", lambda p: p["OperatingIncome"] / p[SALES], "percent", "small")]
TOP = {
    "normal": [("Expenses", lambda p: p[SALES] - _operating(p), "money", ""), ("Operating profit", _operating, "money", "main"),
               ("Operating margin", lambda p: _operating(p) / p[SALES], "percent", "small"),
               ("Other income", lambda p: p["PretaxIncome"] - p["OperatingIncome"] + p["InterestExpense"], "money", ""),
               ("Interest", lambda p: p["InterestExpense"], "money", ""), ("Depreciation", lambda p: p["ReconciledDepreciation"], "money", "")],
    "lender": [("Interest earned", lambda p: p["InterestIncome"], "money", ""), ("Interest paid", lambda p: p["InterestExpense"], "money", ""),
               ("Net interest income", lambda p: p["InterestIncome"] - p["InterestExpense"], "money", "main"), ("Other income", lambda p: p["NonInterestIncome"], "money", ""),
               ("Total income", lambda p: p[SALES], "money", "main"), ("Costs and provisions", lambda p: p[SALES] - p["PretaxIncome"], "money", "")],
    "simple": [("Expenses", lambda p: p[SALES] - p["PretaxIncome"], "money", "")],
}
BALANCE = {
    "normal": [("Fixed assets", lambda p: p["NetPPE"] - p.get("ConstructionInProgress", 0.0) + p.get("GoodwillAndOtherIntangibleAssets", 0.0)), ("Being built", lambda p: p["ConstructionInProgress"]),
               ("Cash and short investments", lambda p: p.get("CashCashEquivalentsAndShortTermInvestments", p.get("CashAndCashEquivalents")))],
    "lender": [("Cash and bank balances", lambda p: p.get("CashCashEquivalentsAndFederalFundsSold", p.get("CashAndCashEquivalents"))),
               ("Investments", lambda p: p["InvestmentsAndAdvances"]), ("Loans given", lambda p: p["NetLoan"])],
}
BALANCE["simple"] = BALANCE["lender"]


def _table(dates: list[str], rows: list[dict], latest: bool = False) -> dict | None:
    rows = [r for r in rows if any(v is not None for v in r["values"])]
    return {"dates": dates, "latest": latest, "rows": rows} if dates and rows else None


def _row(name: str, periods: list[Period], work, unit: str = "money", look: str = "") -> dict:
    return {"name": name, "values": [_try(work, p) for p in periods], "unit": unit, "look": look}


def _no_debt(periods: dict[str, Period]) -> dict[str, Period]:
    """A company that never reports interest pays none."""
    return periods if any("InterestExpense" in p for p in periods.values()) else {d: {**p, "InterestExpense": 0.0} for d, p in periods.items()}


def last_year(periods: dict[str, Period], day: str) -> Period:
    """The same period a year before."""
    return next((p for d, p in periods.items() if d and 350 <= _days(d, day) <= 380), {})


def last_12_months(years: dict[str, Period], quarters: dict[str, Period]) -> Period | None:
    """The last four quarters added up, when none is missing and they go further than the last full year."""
    four = sorted(quarters)[-4:]
    if len(four) < 4 or not 250 <= _days(four[0], four[-1]) <= 290 or (years and four[-1] <= max(years)):
        return None
    parts = [quarters[d] for d in four]
    return {k: sum(p[k] for p in parts) for k in parts[0] if k != "OrdinarySharesNumber" and all(k in p for p in parts)}


def share_counts(data: dict[str, dict[str, Period]], splits: list[dict], now: float | None) -> dict[str, float]:
    """{day: number of shares in today's terms}. Yahoo has corrected most old counts for later splits, but not all of
    them. Going back from today's count, whichever version fits the next one is right."""
    counts = {d: p["OrdinarySharesNumber"] for periods in data.values() for d, p in periods.items() if p.get("OrdinarySharesNumber", 0) > 0}
    out, after = {}, now
    for day in sorted(counts, reverse=True):
        choices = [counts[day]]
        for s in sorted((s for s in splits if s["date"] > day and s["ratio"] > 0), key=lambda s: s["date"], reverse=True):
            choices.append(choices[-1] * s["ratio"])
        after = out[day] = min(choices, key=lambda c: abs(log(c / after))) if after else choices[0]
    return out


def profit_and_loss(periods: dict[str, Period], shares, extra: Period | None = None, yearly: bool = True) -> dict | None:
    """extra is the last 12 months, shown as one more column. shares(day) gives the number of shares in today's
    terms; day is "" for the last 12 months."""
    periods = _no_debt({**periods, "": extra} if extra else periods)
    if not periods:
        return None
    dates, every = list(periods), list(periods.values())
    kind = kind_of(every[-1])

    def grown(day: str, p: Period) -> float | None:
        before = last_year(periods, day)[SALES]
        return p[SALES] / before - 1 if before > 0 else None
    growth_row = {"name": "Growth on the year before", "values": [_try(grown, d, p) if d else None for d, p in periods.items()], "unit": "change", "look": "small"}
    top = TOP[kind]
    if kind == "normal" and not yearly and "ReconciledDepreciation" not in every[-1]:
        top = AFTER + top[3:-1]
    rows = [_row(name, every, work, unit, look) for name, work, unit, look in top]
    if kind == "lender":
        rows.insert(5, growth_row)
    else:
        rows = [_row("Sales" if kind == "normal" else "Income", every, lambda p: p[SALES], look="main"), growth_row, *rows]
    rows += [_row("Profit before tax", every, lambda p: p["PretaxIncome"]), _row("Tax", every, _tax, "percent", "small")]
    rest = _row("Other owners and other items", every, _rest)
    if any(v is not None and abs(v) > 0.01 * abs(p[PROFIT]) for v, p in zip(rest["values"], every)):
        rows.append(rest)
    rows.append(_row("Net profit", every, lambda p: p[PROFIT], look="main"))
    rows.append({"name": "Profit per share", "values": [_try(lambda: p[PROFIT] / shares(d)) for d, p in periods.items()], "unit": "rupees", "look": ""})
    if yearly:
        rows.append(_row("Paid out as dividends", every, _payout, "percent", "small"))
    return _table([d for d in dates if d], rows, bool(extra))


def _left(total: float | None, parts: list[float | None]) -> float | None:
    """What is left of a total. Below zero, two of Yahoo's figures overlap, and a number would be wrong."""
    if total is None:
        return None
    left = total - sum(p or 0.0 for p in parts)
    return None if left < -0.005 * total else max(0.0, left)


def balance_sheet(years: dict[str, Period], kind: str) -> dict | None:
    years = {d: p for d, p in years.items() if "TotalAssets" in p}
    periods = list(years.values())
    owed = [_row("Share capital", periods, lambda p: p["CapitalStock"]), _row("Reserves", periods, lambda p: p["StockholdersEquity"] - p["CapitalStock"])]
    if kind == "lender":
        owed.append(_row("Deposits", periods, lambda p: p["TotalDeposits"]))
    owed.append(_row("Borrowings", periods, lambda p: p["TotalDebt"]))
    own = [_row(name, periods, work) for name, work in BALANCE[kind]]
    total = [p["TotalAssets"] for p in periods]
    side = lambda name, rows, end: [*rows, {"name": name, "values": [_left(t, [r["values"][i] for r in rows]) for i, t in enumerate(total)], "unit": "money", "look": ""},
                                    {"name": end, "values": total, "unit": "money", "look": "main"}]
    return _table(list(years), side("Other liabilities", owed, "Total liabilities") + side("Other assets", own, "Total assets"))


def cash_flow(years: dict[str, Period], kind: str) -> dict | None:
    years = {d: p for d, p in years.items() if "InvestingCashFlow" in p or "OperatingCashFlow" in p}
    periods = list(years.values())
    rows = [_row("From the business", periods, lambda p: p["OperatingCashFlow"], look="main"), _row("Investing", periods, lambda p: p["InvestingCashFlow"]),
            _row("Financing", periods, lambda p: p["FinancingCashFlow"]), _row("Change in cash", periods, lambda p: p["ChangesInCash"])]
    if kind == "normal":
        rows.append(_row("Free cash flow", periods, lambda p: p["FreeCashFlow"], look="main"))
    return _table(list(years), rows)


def _average(now: float, before: float | None) -> float:
    return (now + before) / 2 if before is not None and min(now, before) > 0 else now


def ratios(years: dict[str, Period], kind: str, lender: bool) -> dict | None:
    """ROE and ROCE are worked out as in the scores, so the last year matches the numbers at the top of the page."""
    dates, periods = list(years), list(years.values())
    own = "TangibleBookValue" if lender and any("TangibleBookValue" in p for p in periods) else "StockholdersEquity"
    used = lambda p: p["TotalAssets"] - p["CurrentLiabilities"]
    pairs = [(p, periods[i - 1] if i else {}) for i, p in enumerate(periods)]

    def against_average(top, base):
        def work(pair):
            now, before = pair
            size = base(now)
            return top(now) / _average(size, _try(base, before)) if size > 0 else None
        return [_try(work, pair) if pair[1] else None for pair in pairs]
    line = lambda name, values, unit="percent": {"name": name, "values": values, "unit": unit, "look": ""}
    rows = []
    if kind == "normal":
        rows += [_row("Days to get paid", periods, lambda p: 365 * p["AccountsReceivable"] / p[SALES], "days")]
        if any((_try(lambda p: p["Inventory"] / p[SALES], p) or 0) > 0.01 for p in periods):
            rows += [_row("Days goods stay in stock", periods, lambda p: 365 * p["Inventory"] / p["CostOfRevenue"], "days"),
                     _row("Days to pay suppliers", periods, lambda p: 365 * p["AccountsPayable"] / p["CostOfRevenue"], "days")]
        rows.append(_row("Working capital, days of sales", periods, lambda p: 365 * (p["CurrentAssets"] - p["CashCashEquivalentsAndShortTermInvestments"] - p["CurrentLiabilities"]) / p[SALES], "days"))
    if not lender:
        rows.append(line("ROCE", against_average(lambda p: p["EBIT"] if "EBIT" in p else p["OperatingIncome"], used)))
    rows.append(line("ROE", against_average(lambda p: p[PROFIT], lambda p: p[own])))
    if lender:
        rows += [_row("Return on assets", periods, lambda p: p[PROFIT] / p["TotalAssets"], "percent"), _row("Own capital / assets", periods, lambda p: p[own] / p["TotalAssets"], "percent")]
    else:
        rows.append(_row("Debt / equity", periods, lambda p: p.get("TotalDebt", 0.0) / p[own] if p[own] > 0 else None, "times"))
    return _table(dates, rows)


def _rate(first: float, last: float, years: int) -> float | None:
    """Growth a year. From a loss, a rate has no meaning."""
    return None if first <= 0 else -1.0 if last <= 0 else (last / first) ** (1 / years) - 1


def growth(years: dict[str, Period], metric: str) -> list[dict]:
    """[{years, value}], the longest first. 1 is the last year alone."""
    points = [(d, p[metric]) for d, p in years.items() if metric in p]
    if len(points) < 2:
        return []
    end, last = points[-1]
    back = {round(gap): v for d, v in points[:-1] if abs((gap := _days(d, end) / 365.25) - round(gap)) < 0.05}
    longest = max(back, default=0)
    wanted = [n for n in SPANS if n in back] or ([longest] if longest > 1 else [])
    return [{"years": n, "value": _rate(back[n], last, n)} for n in [*wanted, *([1] if 1 in back else [])]]


def average_roe(table: dict | None) -> list[dict]:
    found = [v for r in (table or {"rows": []})["rows"] if r["name"] == "ROE" for v in r["values"] if v is not None]
    if not found:
        return []
    longest = next((n for n in SPANS if len(found) >= n), len(found))
    return [*([{"years": longest, "value": sum(found[-longest:]) / longest}] if longest > 1 else []), {"years": 1, "value": found[-1]}]


def build(data: dict[str, dict[str, Period]], lender: bool, splits: list[dict], shares_now: float | None) -> dict | None:
    """data is {"A": {day: figures}, "Q": {day: figures}} in rupees. shares_now is today's number of shares."""
    has_profit = lambda p: SALES in p and PROFIT in p
    order = lambda periods: dict(sorted(periods.items()))
    every, quarters = order(data["A"]), {d: p for d, p in order(data["Q"]).items() if has_profit(p)}
    years = {d: p for d, p in every.items() if has_profit(p)}
    if not years and not quarters:
        return None
    kind = kind_of([*years.values(), *quarters.values()][len(years) - 1 if years else -1])
    latest = last_12_months(years, quarters)

    counts = share_counts(data, splits, shares_now)

    def shares(day: str) -> float:
        """Many quarters come without a count, so the nearest one is used."""
        return shares_now or 0.0 if not day else counts[min(counts, key=lambda d: abs(_days(d, day)))] if counts else shares_now or 0.0
    table = ratios(years, kind, lender)
    yearly = profit_and_loss(years, shares, latest)
    per_share = next((r["values"] for r in yearly["rows"] if r["name"] == "Profit per share"), []) if yearly else []
    return {
        "kind": kind, "yearly": yearly, "quarterly": profit_and_loss(dict(list(quarters.items())[-8:]), shares, yearly=False),
        "balance": balance_sheet(years, kind), "cash": cash_flow(years, kind), "ratios": table,
        "growth": {"sales": growth(years, SALES), "profit": growth(years, PROFIT), "roe": average_roe(table)},
        "per_share": per_share[-1] if per_share else None, "per_share_of": "last 12 months" if latest else "last full year",
    }
