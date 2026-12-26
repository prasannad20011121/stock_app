"""Company facts from its results, and the Quality and Valuation scores."""
from datetime import date

import numpy as np
import pandas as pd

LENDERS = "Financial Services"
STALE_DAYS = 200  # results older than this are too old to call "latest quarter"
MIN_PEERS = 5
ONE_TIME_PE = 3  # a price this low against the profit nearly always means a one-time gain, such as a sale or a court award


def _ramp(x, low, high):
    return None if x is None else min(1.0, max(0.0, (x - low) / (high - low)))


def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _growth(series: list[float]) -> float | None:
    """Yearly growth rate. None when the starting year is zero or a loss, where a rate has no meaning."""
    if len(series) < 3 or series[0] <= 0:
        return None
    if series[-1] <= 0:
        return -1.0
    return (series[-1] / series[0]) ** (1 / (len(series) - 1)) - 1


def facts(points: list[dict], splits: list[dict], price: float, industry: str, today: date, official: tuple[str, float] | None = None) -> dict:
    """points are rows of the financials table for one company. official is NSE's (date, number of shares)."""
    data: dict[str, dict[str, list]] = {"A": {}, "Q": {}}
    for p in sorted(points, key=lambda p: p["as_of"]):
        data[p["period"]].setdefault(p["metric"], []).append((p["as_of"], p["value"]))
    annual, quarter = data["A"], data["Q"]
    last = lambda name: annual[name][-1][1] if annual.get(name) else None
    values = lambda name: [v for _, v in annual.get(name, [])]
    f = {"annual_date": annual["NetIncome"][-1][0] if annual.get("NetIncome") else None, "lender": industry == LENDERS}

    # Profit over the last 12 months: four quarters if they are recent and in a row, otherwise the last full year
    q = quarter.get("NetIncome", [])[-4:]
    f["quarter_date"] = quarter["NetIncome"][-1][0] if quarter.get("NetIncome") else None
    fresh = bool(q) and (today - date.fromisoformat(q[-1][0])).days <= STALE_DAYS
    in_row = len(q) == 4 and 250 <= (date.fromisoformat(q[-1][0]) - date.fromisoformat(q[0][0])).days <= 290
    if fresh and in_row:
        f["profit_12m"], f["profit_basis"] = sum(v for _, v in q), "last 4 quarters"
    else:
        f["profit_12m"], f["profit_basis"] = last("NetIncome"), "last full year"
    f["results_date"] = f["quarter_date"] if fresh else f["annual_date"]
    f["results_old"] = not fresh and (
        f["annual_date"] is None or (today - date.fromisoformat(f["annual_date"])).days > STALE_DAYS)

    # Shares: NSE's count, or the newest one from Yahoo, corrected for any split after that date
    counts = [official] if official else sorted(annual.get("OrdinarySharesNumber", []) + quarter.get("OrdinarySharesNumber", []))
    shares = counts[-1][1] if counts else None
    if shares:
        for s in splits:
            if s["date"] > counts[-1][0]:
                shares *= s["ratio"]
    # Lenders are measured without goodwill. For HDFC Bank, Yahoo has the figures filed in America, where the
    # merger added about 3 lakh crore of goodwill; counting it would make the bank look cheap and unprofitable.
    own = "TangibleBookValue" if f["lender"] and annual.get("TangibleBookValue") else "StockholdersEquity"
    equity, assets, income = last(own), last("TotalAssets"), last("NetIncome")
    average = lambda series: sum(series[-2:]) / len(series[-2:]) if series and min(series[-2:]) > 0 else (series[-1] if series else None)
    f["market_cap"] = shares * price if shares else None
    f["pe"] = _div(f["market_cap"], f["profit_12m"]) if (f["profit_12m"] or 0) > 0 else None
    f["one_time"] = f["pe"] is not None and 0 < f["pe"] < ONE_TIME_PE
    # A single year far above both the year before and the last 12 months is a one-time gain too (JSW Dulux, 2026)
    years = values("NetIncome")
    f["odd_year"] = (f["profit_basis"] == "last 4 quarters" and len(years) > 1 and years[-1] > 0
                     and max(years[-2], f["profit_12m"]) < 0.4 * years[-1])
    f["loss"] = f["profit_12m"] is not None and f["profit_12m"] <= 0
    f["pb"] = _div(f["market_cap"], equity) if (equity or 0) > 0 else None
    f["roe"] = _div(income, average(values(own))) if (equity or 0) > 0 else None
    f["roa"] = _div(income, assets)
    f["equity_assets"] = _div(equity, assets)
    ebit = last("EBIT") if last("EBIT") is not None else last("OperatingIncome")
    owed = dict(annual.get("CurrentLiabilities", []))
    employed = [v - owed[d] for d, v in annual.get("TotalAssets", []) if d in owed]
    f["roce"] = _div(ebit, average(employed)) if employed and employed[-1] > 0 else None
    f["debt_equity"] = _div(last("TotalDebt") or 0.0, equity) if (equity or 0) > 0 else None
    interest = last("InterestExpense")
    f["interest_cover"] = None if ebit is None else 99.0 if not interest else min(99.0, ebit / abs(interest))
    cash, profits = values("OperatingCashFlow"), values("NetIncome")
    f["cash_conversion"] = _div(sum(cash), sum(profits)) if cash and len(cash) == len(profits) and sum(profits) > 0 else None
    f["sales_growth"], f["profit_growth"] = _growth(values("OperatingRevenue")), _growth(profits)
    f["negative_equity"] = equity is not None and equity <= 0
    f["converted"] = "ExchangeRate" in annual

    # Latest quarter against the same quarter a year earlier
    for name, metric in (("sales_yoy", "OperatingRevenue"), ("profit_yoy", "NetIncome")):
        s = quarter.get(metric, [])
        f[name] = None
        if fresh and s and s[-1][0] == f["quarter_date"]:
            year_ago = [v for d, v in s if 350 <= (date.fromisoformat(s[-1][0]) - date.fromisoformat(d)).days <= 380]
            if year_ago and year_ago[0] > 0:
                f[name] = s[-1][1] / year_ago[0] - 1
    return f


def quality(f: dict) -> tuple[float | None, float]:
    """Returns (score 0 to 100, share of its inputs that were available)."""
    bad = f["negative_equity"]
    growth = f["profit_growth"]
    if growth is None and f["loss"]:
        growth = -1.0  # losing money now, and the start year gives no rate
    if f["lender"]:
        parts = [(35, 0.0 if bad else _ramp(f["roe"], 0.05, 0.20)), (20, _ramp(f["roa"], 0.003, 0.02)),
                 (20, _ramp(growth, 0, 0.20)), (10, _ramp(f["sales_growth"], 0, 0.20)),
                 (15, 0.0 if bad else _ramp(f["equity_assets"], 0.05, 0.16))]
    else:
        cash = 0.0 if f["loss"] else _ramp(f["cash_conversion"], 0.3, 1.1)
        parts = [(20, 0.0 if bad else _ramp(f["roe"], 0.05, 0.25)), (20, _ramp(f["roce"], 0.06, 0.28)),
                 (15, 0.0 if bad else _ramp(f["debt_equity"], 2.0, 0.1)), (10, _ramp(f["interest_cover"], 1.5, 10)),
                 (15, cash), (10, _ramp(f["sales_growth"], 0, 0.20)), (10, _ramp(growth, 0, 0.20))]
    known = sum(w for w, p in parts if p is not None)
    if known < 50:
        return None, known / 100
    return 100 * sum(w * p for w, p in parts if p is not None) / known, known / 100


def _middle_rank(values: np.ndarray, group: np.ndarray) -> np.ndarray:
    """Share of the group that is lower than each value; equal ones count half."""
    group = np.sort(group)
    low, high = np.searchsorted(group, values, "left"), np.searchsorted(group, values, "right")
    return np.where(np.isnan(values), np.nan, (low + high) / 2 / len(group))


def valuation(table: pd.DataFrame) -> pd.DataFrame:
    """Adds 'valuation' and the industry middle for the main ratios. 100 means the cheapest in its industry.

    Every company is compared with the Nifty 500 companies of its industry (column 'core'). Smaller companies are
    measured on the same scale, so adding them never changes the scores of the larger ones."""
    out = table.copy()
    core = out["core"].astype(bool) if "core" in out else pd.Series(True, index=out.index)

    def cheapness(col: str) -> pd.Series:
        values = pd.to_numeric(out[col]).astype(float)
        everyone = values[core].dropna().to_numpy()
        ranks = pd.Series(np.nan, index=out.index)
        for name, rows in out.groupby("industry").groups.items():
            peers = values[rows][core[rows]].dropna().to_numpy()
            group = peers if len(peers) >= MIN_PEERS else everyone
            if len(group):
                ranks[rows] = _middle_rank(values[rows].to_numpy(), group)
        return 1 - ranks

    pe = cheapness("pe").where(~out["loss"].fillna(False).astype(bool), 0.0)  # a loss is not "cheap"
    pb = cheapness("pb")
    w = np.where(out["lender"], 0.4, 0.6)  # book value matters more for banks and lenders
    both = pe * w + pb * (1 - w)
    out["valuation"] = 100 * both.where(both.notna(), pe.where(pe.notna(), pb))
    for col in ("pe", "pb", "roe", "roce", "debt_equity"):
        groups = out[core].groupby("industry")[col]
        middle = groups.median().where(groups.count() >= MIN_PEERS)
        out["peer_" + col] = out["industry"].map(middle)
    return out
