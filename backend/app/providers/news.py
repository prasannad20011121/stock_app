"""Headlines from the free Google News feed. Only the title, source, date and link are kept."""
import re
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import httpx

from .. import config

URL = "https://news.google.com/rss/search"


def parse(xml: str, limit: int = 12) -> list[dict]:
    items = []
    for node in ElementTree.fromstring(xml).iter("item"):
        title, link = node.findtext("title") or "", node.findtext("link") or ""
        source = node.findtext("source") or ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        if not title or not link.startswith("https://"):
            continue
        try:
            when = parsedate_to_datetime(node.findtext("pubDate")).astimezone(config.IST).isoformat()
        except (TypeError, ValueError):
            when = None
        items.append({"title": title.strip(), "source": source, "link": link, "published": when})
    items.sort(key=lambda x: x["published"] or "", reverse=True)
    seen, unique = set(), []
    for x in items:  # several sites often carry the same story
        start = re.sub(r"\W+", "", x["title"].lower())[:45]
        if start not in seen:
            seen.add(start)
            unique.append(x)
    return unique[:limit]


def search(company: str) -> list[dict]:
    name = company.removesuffix("Ltd.").removesuffix("Limited").strip()
    r = httpx.get(URL, params={"q": f'"{name}" share when:60d', "hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
                  headers={"User-Agent": config.USER_AGENT}, timeout=20, follow_redirects=True)
    r.raise_for_status()
    return parse(r.text)
