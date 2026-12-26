"""NSE gives an industry only for its larger companies. For the rest, Yahoo's names are translated to NSE's,
so that every company can be compared with the right group."""
UNKNOWN = "Not known"

# Yahoo's industry (words it must contain) -> NSE's name. The first match wins.
BY_WORDS = [
    (("auto", "vehicle"), "Automobile and Auto Components"),
    (("textile", "apparel", "footwear"), "Textiles"),
    (("steel", "alumin", "copper", "gold", "silver", "coking", "industrial metals", "precious metals", "metals & mining"), "Metals & Mining"),
    (("building materials", "cement"), "Construction Materials"),
    (("chemical", "agricultural inputs"), "Chemicals"),
    (("paper", "lumber", "wood"), "Forest Materials"),
    (("engineering & construction", "infrastructure"), "Construction"),
    (("logistics", "freight", "shipping", "airport", "airline", "railroad", "trucking", "consulting", "staffing", "security & protection",
      "rental", "waste", "business services", "industrial distribution"), "Services"),
    (("conglomerate",), "Diversified"),
    (("packaging",), "Capital Goods"),
    (("residential construction",), "Realty"),
    (("furnish", "luxury", "consumer electronics", "appliance"), "Consumer Durables"),
    (("restaurant", "lodging", "resort", "travel", "gambling", "leisure", "education", "personal services", "retail", "stores", "distribution"), "Consumer Services"),
    (("solar",), "Capital Goods"),
    (("thermal coal", "uranium", "oil", "gas"), "Oil Gas & Consumable Fuels"),
    (("telecom",), "Telecommunication"),
]
BY_SECTOR = {
    "Technology": "Information Technology", "Financial Services": "Financial Services", "Healthcare": "Healthcare", "Real Estate": "Realty",
    "Consumer Defensive": "Fast Moving Consumer Goods", "Consumer Cyclical": "Consumer Services", "Industrials": "Capital Goods", "Basic Materials": "Chemicals",
    "Energy": "Oil Gas & Consumable Fuels", "Utilities": "Power", "Communication Services": "Media Entertainment & Publication",
}
WHOLE = {"Technology", "Financial Services", "Healthcare", "Real Estate"}  # the whole sector is one NSE industry


def translate(sector: str | None, industry: str | None) -> str:
    if sector in WHOLE:
        if sector == "Technology" and any(w in (industry or "").lower() for w in ("electronic", "communication equipment", "hardware", "semiconductor", "solar", "instrument")):
            return "Capital Goods"
        return BY_SECTOR[sector]
    low = (industry or "").lower()
    if sector == "Utilities":
        return "Oil Gas & Consumable Fuels" if "gas" in low else "Power"
    if sector == "Consumer Defensive" and "education" not in low:
        return BY_SECTOR[sector]
    for words, name in BY_WORDS:
        if any(w in low for w in words):
            return name
    return BY_SECTOR.get(sector or "", UNKNOWN)
