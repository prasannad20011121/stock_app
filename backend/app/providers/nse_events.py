"""Reads the company events in NSE's daily report: dividends, splits and bonus shares, and board meetings for results.

The two lists work differently. The first repeats every event until its day has passed, so an event that disappears
was withdrawn. The second has only the meetings announced that day, so every day's report must be read."""
import csv
import io
import re
from datetime import date, datetime
from fractions import Fraction

SERIES = ("EQ", "BE", "BZ")
NUMBER = r"\d+(?:\.\d+)?"
MONEY = rf"R[ES]\.?\s?({NUMBER})"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def rupees(x: float) -> str:
    return f"₹{x:,.0f}" if x == int(x) else f"₹{x:,.2f}"


def _count(n, word="share") -> str:
    return f"{n} {word}" + ("" if str(n) == "1" else "s")


# ---- dividends, splits, bonus shares ----
def describe(purpose: str) -> list[dict]:
    """NSE's short code in plain words, such as 'INT DIV - RS 8.50 PER SH'. One line can hold two events."""
    text, out = " ".join(purpose.upper().split()), []

    def add(kind, title, detail="", amount=None):
        out.append({"kind": kind, "title": title, "detail": detail, "amount": amount})

    def take(pattern):
        nonlocal text
        m = re.search(pattern, text)
        if m:
            text = text[:m.start()] + " " + text[m.end():]
        return m
    if m := take(rf"SPLI?T\D*?{MONEY} TO {MONEY}"):
        size = Fraction(m[1]) / Fraction(m[2])
        if size > 1:
            each = f"each share becomes {size}" if size.denominator == 1 else f"every {size.denominator} shares become {size.numerator}"
            add("split", f"Share split: {each}", f"The price falls to match, so the total value stays the same. Face value goes from ₹{m[1]} to ₹{m[2]}.")
    if m := take(rf"C(?:NSLDATN|ONSOLIDATION)\D*?{MONEY} TO {MONEY}"):
        size = Fraction(m[2]) / Fraction(m[1])
        if size > 1:
            before = size.numerator if size.denominator == 1 else size
            add("split", f"Shares joined: every {before} become 1", "The price rises to match, so the total value stays the same.")
    if m := take(r"BONUS\D*?(\d+)\s?:\s?(\d+)"):
        add("bonus", f"Bonus: {_count(m[1], 'free share')} for every {m[2]}", "The price falls to match, so the total value stays the same. You must own the share before this day.")
    if m := take(rf"RI?GHTS\D*?(\d+)\s?:\s?(\d+)(?:\s?@?\s?PRM {MONEY})?"):
        price = f"{rupees(float(m[3]))} above the face value" if m[3] else "a fixed price"
        add("rights", f"Rights issue: {_count(m[1], 'new share')} for every {m[2]}", f"Shareholders may buy the new shares at {price}. You must own the share before this day.")
    if take(r"BUY\s?BACK"):
        add("buyback", "Buyback: the day that decides who can take part", "The company buys back some of its own shares. You must own the share before this day.")
    if m := take(r"DEMERGER|MERGER|AMALGAMATION|SCHEME OF ARRANGEMENT"):
        both = m[0] != "DEMERGER" and "DEMERGER" in purpose.upper()
        add("other", "Merger or demerger" if both else "Demerger" if m[0] == "DEMERGER" else "Merger", "Read the company's notice for what shareholders get.")
        take("DEMERGER")
    if take(r"CAPITAL REDUCTION"):
        add("other", "Capital reduction", "The company cancels part of its share capital. Read its notice for the effect on your shares.")
    if re.search(r"DI?V", text):
        kinds = [k for k, found in (("interim", re.search(r"INT|^NTDI?V", text)), ("special", "SP" in text)) if found]
        if "special" in kinds and "interim" not in kinds and len(re.findall(r"DI?V", text)) > 1:
            kinds = ["final", "special"]
        name = " and ".join(kinds) + " dividend" if kinds else "dividend"
        numbers = [] if "%" in text else [float(x) for x in re.findall(NUMBER, text)]
        amount = round(sum(numbers), 4) or None
        add("dividend", name.capitalize() + (f" of {rupees(amount)} a share" if amount else ""), "You must own the share before this day to get it.", amount)
    return out or [{"kind": "other", "title": purpose.strip().capitalize(), "detail": "", "amount": None}]


def parse_actions(text: str) -> list[dict]:
    out, rows = {}, 0
    for raw in csv.DictReader(io.StringIO(text)):
        x = {(k or "").strip(): (v or "").strip() for k, v in raw.items() if isinstance(v, str)}
        rows += 1
        if x.get("SERIES") not in SERIES or not re.fullmatch(r"\d{4}-\d\d-\d\d", x.get("EX_DT", "")):
            continue  # bonds, or no date yet
        for e in describe(x["PURPOSE"]):
            out[x["SYMBOL"], x["EX_DT"], e["title"]] = {"symbol": x["SYMBOL"], "date": x["EX_DT"], **e}
    if not rows:
        raise ValueError("NSE's list of dividends and splits is empty")
    return list(out.values())


# ---- board meetings ----
HEAD = re.compile(r"^(.*?) ([A-Z0-9&\-]+) : (\d\d-[A-Z]{3}-\d{4}) : (.*)$")
TOPICS = {"Financial Results": "results", "Dividend": "a dividend", "Fund Raising": "raising money", "Bonus": "bonus shares", "Buyback": "a buyback",
          "Stock Split": "a share split", "Voluntary Delisting": "leaving the stock exchange", "Other business matters": None}
TOPIC = "|".join(TOPICS)
MOVED = r"has been (?:re-?scheduled|postponed|preponed|advanced|adjourned|cancelled)"
DATE = re.compile(r"(?P<d1>\d{1,2})(?:st|nd|rd|th)?[ \-]+(?:of )?(?P<m1>[A-Za-z]{3,9})[ ,\-]+(?P<y1>20\d\d)|(?P<m2>[A-Za-z]{3,9})\.? (?P<d2>\d{1,2})(?:st|nd|rd|th)?,? ?(?P<y2>20\d\d)")


def _dates(text: str) -> list[str]:
    out = []
    for m in DATE.finditer(text):
        month = next((i for i, name in enumerate(MONTHS, 1) if name.lower().startswith((m["m1"] or m["m2"]).lower()[:3])), None)
        try:
            out.append(date(int(m["y1"] or m["y2"]), month or 0, int(m["d1"] or m["d2"])).isoformat())
        except ValueError:
            pass  # not a real date
    return out


def _period(text: str) -> str | None:
    """The last day of the results period: '... for the quarter ended December 31, 2026'."""
    for m in re.finditer(r"\b(?:ended|ending|end)\b", text, re.I):
        found = DATE.search(text[m.end():m.end() + 40])
        if found:
            return (_dates(found[0]) or [None])[0]
    return None


def results_title(period: str | None) -> str:
    if not period:
        return "Company results"
    end = date.fromisoformat(period)
    if end.month == 3:
        return f"Yearly results, to March {end.year}"
    if end.month in (6, 9, 12):
        return f"Results for {MONTHS[end.month - 3]} to {MONTHS[end.month - 1]} {end.year}"
    return f"Results to {MONTHS[end.month - 1]} {end.year}"


def _join(words: list[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def parse_meetings(text: str) -> list[dict]:
    """In the order announced. 'cancel' has dates that no longer hold; 'date' is None when there is no new date."""
    entries: list[list] = []
    for line in text.splitlines():
        m = HEAD.match(line)
        if m:
            entries.append([m[2], datetime.strptime(m[3].title(), "%d-%b-%Y").date().isoformat(), m[4]])
        elif entries:
            entries[-1][2] += " " + line.strip()  # long notices run over several lines
    out = []
    for symbol, day, words in entries:
        if words.lower().startswith("board meeting rescheduled"):
            out.append({"symbol": symbol, "cancel": [day], "date": None})
            continue
        m = re.match(rf"(?:{TOPIC})(?:/(?:{TOPIC}))*", words)
        if not m:
            continue  # the outcome of a past meeting, or a routine notice
        topics, rest, cancel = m[0].split("/"), words[m.end():], []
        inner = re.match(rf"\s*{re.escape(symbol)}\s*:\s*(\d\d-[A-Za-z]{{3}}-\d{{4}})\s*:", rest)
        moved = re.search(MOVED, rest, re.I)
        if inner:  # the date in front is the old one
            cancel, day = [day], _dates(inner[1])[0]
        elif moved and "meeting" in rest[:moved.start()].lower():
            old, new = _dates(rest[:moved.start()]), _dates(rest[moved.end():])[:1]
            cancel = [d for d in {*old, day} if d not in new]
            day = new[0] if new else None
        also = [TOPICS[t] for t in topics if TOPICS[t] and t != "Financial Results"]
        if "Financial Results" in topics:
            period = _period(rest)
            event = {"kind": "results", "title": results_title(period), "detail": f"The board may also decide on {_join(also)}." if also else "", "period": period}
        elif also:
            event = {"kind": "meeting", "title": f"Board meeting about {_join(also)}", "detail": "", "period": None}
        else:
            event = None  # only "other business matters": nothing to tell
        if event or cancel:
            out.append({"symbol": symbol, "cancel": cancel, "date": day if event else None, **(event or {})})
    return out
