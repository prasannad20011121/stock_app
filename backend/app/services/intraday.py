"""Prices within the day, for the 1D and 1W charts. They are fetched when a chart is opened and never saved."""
import threading
import time
from collections import OrderedDict

from .. import config, db
from ..providers import yahoo

SPANS = {"1D": ("1d", "5m", 5), "1W": ("5d", "15m", 15)}  # Yahoo's range, the size of a bar, and that size in minutes
FRESH, QUIET = 60, 600  # seconds an answer is kept while the market is open, and when it is closed
KEEP = 200
OFF = 0.10  # a day this far from its official close was not corrected for a split
NEAR = 0.05  # the last trade and the official close of a day can be a few percent apart
SIZES = sorted(((a, b) for a in range(1, 21) for b in range(1, 21) if a != b), key=lambda x: (sum(x), x))  # simplest first

_saved: OrderedDict = OrderedDict()
_lock = threading.Lock()


def _simple(ratio: float) -> float:
    """The split behind a rough ratio: 0.242 is really 1 for 4."""
    return next((a / b for a, b in SIZES if abs(a / b / ratio - 1) < NEAR), ratio)


def correct(bars: list[dict], closes: dict[str, float]) -> list[dict]:
    """Yahoo does not correct these prices for a split or bonus within the week, so the days before it would look
    several times higher. The app's own closing prices are corrected, and show by how much."""
    last = {b["day"]: b["close"] for b in bars}
    size = {}
    for day, close in last.items():
        ratio = closes[day] / close if closes.get(day) else 1.0
        if abs(ratio - 1) > OFF:
            size[day] = _simple(ratio)
    return [{**b, **{k: b[k] * size[b["day"]] for k in ("open", "high", "low", "close")}} if b["day"] in size else b for b in bars]


def _daily(con, symbol: str) -> list[dict]:
    """For a share Yahoo does not have: its last five days, one bar each."""
    return db.rows(con, "SELECT date AS day, open, high, low, close, volume FROM prices WHERE symbol=? ORDER BY date DESC LIMIT 5", (symbol,))[::-1]


def get(symbol: str, span: str) -> dict:
    """Bars with their time, the close of the day before, and the size of a bar in minutes (None for whole days).
    Raises yahoo.RateLimited when Yahoo is busy."""
    keep = FRESH if config.market_is_open() else QUIET
    with _lock:
        old = _saved.get((symbol, span))
        if old and time.monotonic() - old[0] < keep:
            return old[1]
    reach, bar, minutes = SPANS[span]
    try:
        bars = yahoo.within_day(symbol, reach, bar)
    except yahoo.NotFound:
        bars = []
    with db.session() as con:
        closes = {r["date"]: r["close"] for r in db.rows(con, "SELECT date, close FROM prices WHERE symbol=? ORDER BY date DESC LIMIT 15", (symbol,))}
        if not bars and span == "1W":
            bars, minutes = _daily(con, symbol), None
    if not bars:
        minutes = None
    if minutes:
        bars = correct(bars, closes)
    before = None
    if bars and span == "1D":
        before = next((c for d, c in closes.items() if d < bars[0]["day"]), None)
        if before and not 0.6 < bars[0]["open"] / before < 1.6:
            before = None  # a split today, which the closing prices do not have yet
    out = {"bars": bars, "minutes": minutes, "before": before}
    with _lock:
        _saved[symbol, span] = (time.monotonic(), out)
        _saved.move_to_end((symbol, span))
        while len(_saved) > KEEP:
            _saved.popitem(last=False)
    return out
