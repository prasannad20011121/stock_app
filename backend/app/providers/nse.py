"""NSE's free public files: the Nifty 500 list and the end-of-day price file."""
import csv
import io
from datetime import date, datetime

import httpx

from .. import config

BASE = "https://nsearchives.nseindia.com"
DAILY = BASE + "/products/content/sec_bhavdata_full_{:%d%m%Y}.csv"
LISTS = {500: BASE + "/content/indices/ind_nifty500list.csv", 50: BASE + "/content/indices/ind_nifty50list.csv"}
SERIES = ("EQ", "BE", "BZ")  # normal, trade-to-trade and restricted shares, in order of preference


def _get(url: str) -> httpx.Response:
    return httpx.get(url, headers={"User-Agent": config.USER_AGENT}, timeout=30, follow_redirects=True)


def index_members(size: int) -> list[dict]:
    r = _get(LISTS[size])
    r.raise_for_status()
    found = [{"symbol": x["Symbol"].strip(), "name": x["Company Name"].strip(),
              "industry": x["Industry"].strip(), "isin": x["ISIN Code"].strip()}
             for x in csv.DictReader(io.StringIO(r.text.lstrip("\ufeff")))
             if x.get("Symbol") and not x["Symbol"].strip().upper().startswith("DUMMY")]
    if len(found) < size * 0.9:
        raise ValueError(f"NSE's Nifty {size} list looks wrong: only {len(found)} companies")
    return found


def _num(text: str) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None  # NSE writes "-" for missing values


def parse_daily(text: str) -> dict[str, dict]:
    """Rows by date, then symbol. The date comes from inside the file, never from its name:
    on a holiday NSE serves the previous day's file again under the holiday's name."""
    out: dict[str, dict] = {}
    for raw in csv.DictReader(io.StringIO(text), skipinitialspace=True):
        row = {(k or "").strip(): (v or "").strip() for k, v in raw.items() if isinstance(v, str) or v is None}
        series = row.get("SERIES")
        close = _num(row.get("CLOSE_PRICE"))
        if series not in SERIES or not close:
            continue
        day = datetime.strptime(row["DATE1"], "%d-%b-%Y").date().isoformat()
        rows = out.setdefault(day, {})
        old = rows.get(row["SYMBOL"])
        if old and SERIES.index(old["series"]) <= SERIES.index(series):
            continue
        rows[row["SYMBOL"]] = {
            "series": series, "prev_close": _num(row["PREV_CLOSE"]), "open": _num(row["OPEN_PRICE"]),
            "high": _num(row["HIGH_PRICE"]), "low": _num(row["LOW_PRICE"]), "close": close,
            "volume": _num(row["TTL_TRD_QNTY"]), "delivery_pct": _num(row["DELIV_PER"])}
    return out


def daily_file(day: date) -> dict[str, dict] | None:
    """None when NSE has no file for that day yet."""
    r = _get(DAILY.format(day))
    if r.status_code == 404:
        return None
    r.raise_for_status()
    if not r.text.lstrip().startswith("SYMBOL"):
        raise ValueError("NSE sent something other than the daily price file")
    return parse_daily(r.text)
