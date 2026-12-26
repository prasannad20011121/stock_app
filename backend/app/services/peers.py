"""Finds companies in the same line of business, closest in size."""
import math
from statistics import median

from . import scoring

FEW = 4  # with fewer companies than this in a group, NSE's broader industry is used instead
# Plain names. Two of Yahoo's groups with the same plain name are treated as one.
PLAIN = {
    "Banks—Regional": "Banks", "Banks—Diversified": "Banks", "Credit Services": "Loans and credit", "Capital Markets": "Stock market services", "Asset Management": "Fund managers",
    "Drug Manufacturers—Specialty & Generic": "Medicine makers", "Drug Manufacturers—General": "Medicine makers", "Medical Care Facilities": "Hospitals and clinics",
    "Information Technology Services": "IT services", "Software—Application": "Software", "Software—Infrastructure": "Software", "Auto Manufacturers": "Vehicle makers", "Auto Parts": "Vehicle parts",
    "Luxury Goods": "Jewellery and luxury goods", "Internet Retail": "Online shopping", "Apparel Retail": "Clothing shops", "Utilities—Regulated Electric": "Electricity",
    "Utilities—Independent Power Producers": "Electricity", "Utilities—Renewable": "Renewable energy", "Specialty Chemicals": "Chemicals", "Farm Products": "Farm products",
    "Real Estate—Development": "Property developers", "Marine Shipping": "Ports and shipping", "Electrical Equipment & Parts": "Electrical equipment", "Specialty Industrial Machinery": "Machinery",
}

def label(business: str | None) -> str | None:
    if not business:
        return None
    return PLAIN.get(business, business.replace("—", ", "))


def find(con, symbol: str, most: int = 8) -> dict:
    stocks = {m["symbol"]: m for m in scoring.snapshots(con)}
    me = stocks[symbol]
    kinds = {r[0]: label(r[1]) for r in con.execute("SELECT symbol, business FROM stocks WHERE active=1")}
    mine = kinds.get(symbol)
    others = [m for m in stocks.values() if m["symbol"] != symbol and m.get("market_cap") and m.get("price")]
    same = [m for m in others if mine and kinds.get(m["symbol"]) == mine]
    group = mine
    if len(same) < FEW:
        same, group = [m for m in others if m["industry"] == me["industry"]], None
    size = me.get("market_cap")
    # shares that hardly trade come last, because their prices say little
    far = (lambda m: abs(math.log(m["market_cap"] / size))) if size else (lambda m: -m["market_cap"])
    shown = sorted(same, key=lambda m: (m["thin"], far(m)))[:most]
    keys = ("symbol", "name", "price", "change_pct", "market_cap", "ret12m", "pe", "pb", "roe", "sales_yoy", "overall", "indication", "thin")
    rows = [{**{k: m.get(k) for k in keys}, "self": m["symbol"] == symbol} for m in sorted([me, *shown], key=lambda m: -(m.get("market_cap") or 0))]
    middle = {}
    for k in ("ret12m", "pe", "pb", "roe", "sales_yoy"):
        values = [m[k] for m in shown if m.get(k) is not None]
        middle[k] = median(values) if len(values) >= 3 else None
    return {"group": group, "industry": me["industry"], "total": len(same), "rows": rows, "middle": middle}

