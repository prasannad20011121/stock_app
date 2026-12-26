"""Live prices from Upstox, using the read-only Analytics Token. Cannot place orders.
Upstox does not allow this data to be shown to other people, so each user needs their own key."""
import httpx

from .. import config

URL = "https://api.upstox.com/v3/market-quote/ltp"
MAX_KEYS = 500


class BadToken(Exception):
    pass


def parse(payload: dict, by_key: dict[str, str]) -> dict[str, dict]:
    out = {}
    for quote in (payload.get("data") or {}).values():
        symbol, price = by_key.get(quote.get("instrument_token")), quote.get("last_price")
        if symbol and price:
            prev = quote.get("cp")
            out[symbol] = {"price": price, "change_pct": (price / prev - 1) * 100 if prev else None,
                           "volume": quote.get("volume")}
    return out


def prices(isins: dict[str, str]) -> dict[str, dict]:
    """isins maps symbol to ISIN."""
    by_key = {f"NSE_EQ|{isin}": symbol for symbol, isin in list(isins.items())[:MAX_KEYS] if isin}
    if not by_key:
        return {}
    r = httpx.get(URL, params={"instrument_key": ",".join(by_key)}, timeout=10, headers={
        "Accept": "application/json", "Authorization": f"Bearer {config.UPSTOX_TOKEN}"})
    if r.status_code in (401, 403):
        raise BadToken("Upstox did not accept the key. It may have expired: create a new one and update .env")
    r.raise_for_status()
    return parse(r.json(), by_key)
