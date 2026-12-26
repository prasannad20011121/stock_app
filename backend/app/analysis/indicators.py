"""Price indicators and the Momentum score.

Everything works on wide tables (one row per day, one column per stock) and only looks backwards,
so the daily scores and the backtest use exactly the same numbers.
"""
import numpy as np
import pandas as pd


def ramp(x, low: float, high: float):
    """0 at `low`, 1 at `high`, straight line between. Works with low > high. Missing stays missing."""
    return ((x - low) / (high - low)).clip(0, 1)


def sma(close: pd.DataFrame, days: int) -> pd.DataFrame:
    return close.rolling(days, min_periods=days).mean()


def rsi(close: pd.DataFrame, days: int = 14) -> pd.DataFrame:
    """Wilder's RSI."""
    change = close.diff()
    smooth = dict(alpha=1 / days, min_periods=days, adjust=False)
    gain = change.clip(lower=0).ewm(**smooth).mean()
    loss = (-change.clip(upper=0)).ewm(**smooth).mean()
    total = gain + loss
    return (100 * gain / total).where(total > 0, 50.0).where(gain.notna())


def macd_gap(close: pd.DataFrame) -> pd.DataFrame:
    """MACD line minus its signal line, as a share of price."""
    ema = lambda f, n: f.ewm(span=n, min_periods=n, adjust=False).mean()
    line = ema(close, 12) - ema(close, 26)
    return (line - ema(line, 9)) / close


def compute(close: pd.DataFrame, high: pd.DataFrame, volume: pd.DataFrame, market: pd.Series) -> dict[str, pd.DataFrame]:
    close = close.ffill(limit=5)  # a short trading halt keeps its last price
    market = market.reindex(close.index).ffill()
    out = {"close": close, "sma50": sma(close, 50), "sma200": sma(close, 200), "rsi": rsi(close), "macd": macd_gap(close)}
    out["high52"] = high.rolling(250, min_periods=60).max()
    for name, days in (("ret1m", 21), ("ret3m", 63), ("ret6m", 126), ("ret12m", 250)):
        out[name] = close / close.shift(days) - 1
        out["vs_" + name] = out[name].sub(market / market.shift(days) - 1, axis=0)
    volume = volume.fillna(0)
    rising = volume.where(close.diff() > 0, 0)
    total = volume.rolling(20, min_periods=20).sum()
    out["up_volume"] = (rising.rolling(20, min_periods=20).sum() / total).where(total > 0)
    out["volume20"] = total / 20
    return out


# part of the score, its weight, and how it is worked out
def _parts(i: dict) -> list[tuple[int, pd.DataFrame]]:
    close = i["close"]
    return [
        (10, ramp(close / i["sma50"] - 1, -0.08, 0.10)),
        (12, ramp(close / i["sma200"] - 1, -0.15, 0.20)),
        (8, ramp(i["sma50"] / i["sma200"] - 1, -0.08, 0.10)),
        (10, ramp(i["vs_ret3m"], -0.15, 0.20)),
        (15, ramp(i["vs_ret6m"], -0.20, 0.30)),
        (10, ramp(i["vs_ret12m"], -0.30, 0.45)),
        (10, ramp(i["rsi"], 30, 60) - 0.4 * ramp(i["rsi"], 75, 88)),  # very high RSI is a warning
        (10, ramp(i["macd"], -0.008, 0.008)),
        (10, ramp(close / i["high52"] - 1, -0.35, -0.03)),
        (5, ramp(i["up_volume"], 0.35, 0.65)),
    ]


def momentum(i: dict) -> pd.DataFrame:
    """0 to 100. Needs at least 60% of its parts; the rest are left out for newly listed companies."""
    score = weight = 0
    for w, part in _parts(i):
        known = part.notna()
        score = score + part.where(known, 0) * w
        weight = weight + known * w
    return (100 * score / weight.replace(0, np.nan)).where(weight >= 60)
