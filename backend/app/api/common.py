from fastapi import HTTPException

from .. import db
from ..services import scoring

NOT_FOUND = "That stock is not in the app's list of NSE stocks"


def known(con, symbol: str) -> str:
    symbol = symbol.strip().upper()
    if not db.value(con, "SELECT 1 FROM stocks WHERE symbol=? AND active=1", (symbol,)):
        raise HTTPException(404, NOT_FOUND)
    return symbol


def brief(m: dict) -> dict:
    """The fields that lists and tables need."""
    keys = ("symbol", "name", "industry", "price", "change_pct", "quality", "valuation", "momentum", "overall", "indication",
            "pe", "roe", "rsi", "spark", "market_cap", "in_nifty500", "thin")
    return {k: m.get(k) for k in keys}


def previous_indication(con, symbol: str) -> str | None:
    r = db.rows(con, "SELECT indication FROM scores WHERE symbol=? ORDER BY date DESC LIMIT 2", (symbol,))
    return r[1]["indication"] if len(r) > 1 else None


__all__ = ["known", "brief", "previous_indication", "scoring"]
