"""Yahoo Finance: long price history (already adjusted for splits) and company financials."""
import time
from datetime import datetime

import httpx

from .. import config

CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{}"
FUNDAMENTALS = "https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{}"

# "TotalRevenue" comes back empty for Indian companies, so OperatingRevenue is used instead.
ANNUAL = ["OperatingRevenue", "NetIncome", "EBIT", "OperatingIncome", "InterestExpense", "TotalAssets",
          "CurrentLiabilities", "CurrentAssets", "StockholdersEquity", "TangibleBookValue", "TotalDebt", "OperatingCashFlow",
          "FreeCashFlow", "OrdinarySharesNumber"]
QUARTERLY = ["OperatingRevenue", "NetIncome", "OrdinarySharesNumber"]
BASIC = {("A", m) for m in ANNUAL} | {("Q", m) for m in QUARTERLY}  # the figures the scores use
# more figures, for the full accounts on a company's Financials tab
PROFIT = ["OperatingRevenue", "OperatingIncome", "EBIT", "InterestExpense", "InterestIncome",
          "NonInterestIncome", "ReconciledDepreciation", "PretaxIncome", "TaxProvision", "NetIncome", "NetIncomeIncludingNoncontrollingInterests", "OrdinarySharesNumber"]
OTHER = ["CostOfRevenue", "NetPPE", "ConstructionInProgress", "GoodwillAndOtherIntangibleAssets", "Inventory", "AccountsReceivable", "AccountsPayable",
         "CashAndCashEquivalents", "CashCashEquivalentsAndShortTermInvestments", "CashCashEquivalentsAndFederalFundsSold", "InvestmentsAndAdvances", "NetLoan",
         "TotalDeposits", "CapitalStock", "InvestingCashFlow", "FinancingCashFlow", "ChangesInCash", "CashDividendsPaid"]
TYPES = ["annual" + m for m in dict.fromkeys(ANNUAL + PROFIT + OTHER)] + ["quarterly" + m for m in PROFIT]


class RateLimited(Exception):
    pass


class NotFound(Exception):
    pass


_client = httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=30, follow_redirects=True)
_last = 0.0


def ticker(symbol: str) -> str:
    return symbol if symbol.startswith("^") else f"{symbol}.NS"


def _get(url: str, params: dict) -> dict:
    global _last
    for attempt in range(4):
        wait = _last + config.YAHOO_DELAY - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
        try:
            r = _client.get(url, params=params)
        except httpx.TransportError:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code == 404:
            raise NotFound(url.rsplit("/", 1)[-1])
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep([5, 30, 90, 0][attempt])
            continue
        r.raise_for_status()
        return r.json()
    raise RateLimited("Yahoo is asking us to slow down. The rest will load later.")


def _ask_once(url: str, params: dict) -> dict:
    """For when someone is waiting: asked once, without the long pauses used for loading in the background."""
    try:
        r = _client.get(url, params=params, timeout=12)
    except httpx.TransportError as e:
        raise RateLimited("Yahoo did not answer. Check your internet connection, or try again in a minute.") from e
    if r.status_code in (404, 422):
        raise NotFound(url.rsplit("/", 1)[-1])
    if r.status_code != 200:
        raise RateLimited("Yahoo is busy. Try again in a minute.")
    return r.json()


def parse_chart(payload: dict, needs_volume: bool = True) -> tuple[list[tuple], list[tuple]]:
    """Returns ([(date, open, high, low, close, volume)], [(date, split ratio)])."""
    result = payload["chart"]["result"][0]
    stamps = result.get("timestamp") or []
    if not stamps:
        return [], []
    quote = result["indicators"]["quote"][0]
    is_index = result["meta"].get("instrumentType") == "INDEX"
    day = lambda ts: datetime.fromtimestamp(ts, config.IST).date().isoformat()
    bars = {}
    for i, ts in enumerate(stamps):
        o, h, l, c, v = (quote[k][i] for k in ("open", "high", "low", "close", "volume"))
        if not c or c <= 0:
            continue
        if needs_volume and not is_index and not v:
            continue  # a bar with no trades is a holiday that Yahoo filled in
        o = o or c
        bars[day(ts)] = (day(ts), o, max(h or c, o, c), min(l or c, o, c), c, v or 0)
    splits = [(day(s["date"]), s["numerator"] / s["denominator"])
              for s in (result.get("events", {}).get("splits") or {}).values() if s.get("denominator")]
    return list(bars.values()), splits


def history(symbol: str, span: str = f"{config.HISTORY_YEARS}y"):
    return parse_chart(_get(CHART.format(ticker(symbol)), {"range": span, "interval": "1d", "events": "split"}))


def parse_within_day(payload: dict) -> list[dict]:
    """[{time (seconds since 1970), day, open, high, low, close, volume}], oldest first."""
    result = (payload["chart"].get("result") or [None])[0] or {}
    quote, out = (result.get("indicators", {}).get("quote") or [{}])[0], {}
    for i, ts in enumerate(result.get("timestamp") or []):
        o, h, l, c, v = ((quote.get(k) or [])[i] if i < len(quote.get(k) or []) else None for k in ("open", "high", "low", "close", "volume"))
        if not c or c <= 0:
            continue  # nobody traded in these minutes
        o = o or c
        out[ts] = {"time": ts, "day": datetime.fromtimestamp(ts, config.IST).date().isoformat(), "open": o, "high": max(h or c, o, c), "low": min(l or c, o, c), "close": c, "volume": v or 0}
    return [out[ts] for ts in sorted(out)]


def within_day(symbol: str, span: str, bar: str) -> list[dict]:
    return parse_within_day(_ask_once(CHART.format(ticker(symbol)), {"range": span, "interval": bar}))


def parse_fundamentals(payload: dict) -> list[tuple]:
    """Returns [(period 'A' or 'Q', date, metric, value, currency)]."""
    out = []
    for block in payload["timeseries"].get("result") or []:
        kind = block["meta"]["type"][0]
        period, metric = ("A", kind[6:]) if kind.startswith("annual") else ("Q", kind[9:])
        for point in block.get(kind) or []:
            if point and point.get("reportedValue", {}).get("raw") is not None:
                money = "" if metric == "OrdinarySharesNumber" else point.get("currencyCode") or "INR"
                out.append((period, point["asOfDate"], metric, float(point["reportedValue"]["raw"]), money))
    return out


def currency_of(points: list[tuple]) -> str | None:
    """The currency a company reports in, going by the main figures. None when it cannot be told."""
    kinds = {p[4] for p in points if p[4] and (p[0], p[2]) in BASIC}
    return "INR" if "INR" in kinds or not kinds else kinds.pop() if len(kinds) == 1 else None


def in_rupees(points: list[tuple], rate_for) -> list[tuple]:
    """A few companies, such as Infosys, report in dollars. Everything is converted at one rate, so growth and
    ratios stay right. If only some figures are in another currency, those are left out: mixing gives nonsense."""
    currency = currency_of(points)
    if currency is None:
        return []
    points = [p for p in points if (p[0], p[2]) in BASIC and p[4] in ("", currency)]
    if currency == "INR":
        return [p[:4] for p in points]
    rate = rate_for(currency)
    return [(*p[:3], p[3] * rate if p[4] else p[3]) for p in points] + [("A", max(p[1] for p in points), "ExchangeRate", rate)]


_rates: dict[str, float] = {}


def exchange_rate(currency: str) -> float:
    if currency not in _rates:
        bars, _ = parse_chart(_get(CHART.format(f"{currency}INR=X"), {"range": "5d", "interval": "1d"}), needs_volume=False)
        _rates[currency] = bars[-1][4]
    return _rates[currency]


def industry(symbol: str) -> tuple[str | None, str | None]:
    """Yahoo's (sector, industry) for a company."""
    name = ticker(symbol)
    found = _get("https://query1.finance.yahoo.com/v1/finance/search", {"q": name, "quotesCount": 5, "newsCount": 0}).get("quotes") or []
    hit = next((x for x in found if x.get("symbol") == name), None)
    if not hit or not hit.get("sector"):
        raise NotFound(name)
    return hit.get("sector"), hit.get("industry")


def results(symbol: str, waiting: bool = False) -> list[tuple]:
    """Everything Yahoo has from a company's accounts, in the currency it reports in. See parse_fundamentals."""
    name = ticker(symbol)
    return parse_fundamentals((_ask_once if waiting else _get)(FUNDAMENTALS.format(name), {
        "symbol": name, "type": ",".join(TYPES), "period1": 1420070400, "period2": int(time.time()) + 86400}))


def dividends(symbol: str) -> float:
    """₹ a share paid out in the last 12 months, corrected for splits. Someone is waiting for it."""
    result = _ask_once(CHART.format(ticker(symbol)), {"range": "1y", "interval": "1mo", "events": "div"})["chart"].get("result") or [{}]
    return sum(d["amount"] for d in (result[0].get("events", {}).get("dividends") or {}).values())
