"""Near-live prices from NSE's own free data server (https://www.nseindia.in/nse-mcp). No key is needed.

Prices are about 1 to 3 minutes behind the market. NSE offers this for information and learning, not for trading,
advice or commercial products, and its terms do not allow showing the data to other people. So the app asks only for
stocks that are being looked at or followed, never saves the answers, and never sends them to the online page."""
import json
from datetime import datetime

import httpx

from .. import config

URL = "https://mcp.nseindia.in/cmmkt/mcp"


def _message(text: str) -> dict:
    """The server may answer with plain JSON or as an event stream."""
    if not text.lstrip().startswith("{"):
        text = next((line[5:] for line in text.splitlines() if line.startswith("data:")), "{}")
    return json.loads(text)


def parse(text: str) -> dict | None:
    """One stock's price, with the time NSE gives for it. None when NSE does not know the stock."""
    result = _message(text).get("result") or {}
    content = result.get("content") or []
    if not content or result.get("isError"):
        raise ValueError("NSE's price server sent an answer the app does not understand")
    stock = json.loads(content[0]["text"]).get("stock")
    if not stock:
        return None
    price, before = stock.get("lastTradedPrice"), stock.get("preClosePrice")
    if not price:
        return None
    when = datetime.strptime(stock["latestTimestamp"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=config.IST)
    return {"price": price, "change_pct": (price / before - 1) * 100 if before else None, "time": when.isoformat()}


def prices(symbols: list[str]) -> dict[str, dict]:
    out = {}
    with httpx.Client(timeout=15, headers={"User-Agent": config.USER_AGENT, "Accept": "application/json, text/event-stream"}) as client:
        for symbol in symbols:
            r = client.post(URL, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": "cm_get_stock_quote", "arguments": {"symbol": symbol}}})
            r.raise_for_status()
            found = parse(r.text)
            if found:
                out[symbol] = found
    return out
