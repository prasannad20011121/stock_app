"""Finds breaks in a price history that are not real gains or losses.

Two causes: a demerger (the holder also gets shares in the new company, but the old price drops), and
splits that Yahoo applied to only part of the history. NSE does not let a share open more than 20%
away from its last close on a normal day, so a larger opening gap is a corporate action.
Genuine crashes happen during the day, after a normal open, and are left alone.
"""
FALL, RISE = -0.21, 0.33  # opening gaps beyond these are treated as corporate actions
SETTLED = 0.12  # the day must also close near its open; otherwise the opening price is just a bad figure
SPLIT_MATCH = 0.01


def find_breaks(bars: list[dict], splits: list[dict]) -> list[tuple[int, float, str]]:
    """bars are in date order. Returns [(position, factor for every earlier price, reason)]."""
    out = []
    for i in range(1, len(bars)):
        before, now = bars[i - 1]["close"], bars[i]
        ratio = now["open"] / before
        if abs(ratio - 1) < 0.08:
            continue
        later = 1.0
        for s in splits:
            if s["date"] > now["date"]:
                later /= s["ratio"]
        if later < 0.95 and abs(ratio / later - 1) <= SPLIT_MATCH:
            out.append((i, later, "split"))
        elif (ratio - 1 < FALL or ratio - 1 > RISE) and abs(now["close"] / now["open"] - 1) < SETTLED:
            out.append((i, ratio, "corporate action"))
    return out


def apply_breaks(bars: list[dict], breaks: list[tuple[int, float, str]]) -> list[dict]:
    """Returns only the bars that changed. Volume moves the other way, so traded value stays the same."""
    factors, changed, at = 1.0, [], len(breaks) - 1
    for i in range(len(bars) - 1, -1, -1):
        while at >= 0 and breaks[at][0] == i + 1:
            factors *= breaks[at][1]
            at -= 1
        if factors != 1.0:
            b = bars[i]
            changed.append({**b, **{k: b[k] * factors for k in ("open", "high", "low", "close")}, "volume": (b["volume"] or 0) / factors})
    return changed
