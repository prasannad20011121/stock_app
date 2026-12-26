"""Headlines from the free Google News feed: title, source, date and link only."""
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

IST = timezone(timedelta(hours=5, minutes=30))


def parse(xml: str, limit: int = 12) -> list[dict]:
    items, seen = [], set()
    for node in ElementTree.fromstring(xml).iter("item"):
        title, link, source = (node.findtext(k) or "" for k in ("title", "link", "source"))
        title = title.removesuffix(" - " + source).strip()
        try:
            when = parsedate_to_datetime(node.findtext("pubDate")).astimezone(IST)
        except (TypeError, ValueError):
            when = datetime(2000, 1, 1, tzinfo=IST)
        if title and link.startswith("https://"):
            items.append({"title": title, "source": source, "link": link, "when": when})
    out = []
    for x in sorted(items, key=lambda x: x["when"], reverse=True):
        start = re.sub(r"\W+", "", x["title"].lower())[:45]  # several sites often carry the same story
        if start not in seen:
            seen.add(start)
            out.append(x)
    return out[:limit]


def search(company: str) -> list[dict]:
    query = urlencode({"q": f'"{company}" share when:60d', "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    with urlopen(Request(f"https://news.google.com/rss/search?{query}", headers={"User-Agent": "StockAnalyser-online"}), timeout=20) as reply:
        return parse(reply.read(5_000_000).decode("utf-8", "replace"))
