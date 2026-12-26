"""Replays the Momentum rule on past prices.

A decision made after one day's close is carried out at the next day's opening price, with costs.
Only the price-based score is tested: free company results have no publish dates, so using them
would let the test see figures before investors could.

To stay close to what a person could really do, it does not buy shares that hardly trade, or a share
that is stuck at one price all day (at its upper limit there is nobody to buy from).
"""
import numpy as np
import pandas as pd

MIN_TRADED = 1e7  # average value traded in a day: ₹1 crore
GIVE_UP = 20  # days without a price before a holding is sold at its last known price


def run(t: dict[str, pd.DataFrame], momentum: pd.DataFrame, volume20: pd.DataFrame, *,
        buy: float, sell: float, start: str, end: str, slots: int, cost: float) -> dict:
    opens, closes, market = t["open"], t["close"], t["market"]
    days = [d for d in closes.index if start <= d <= end]
    if len(days) < 60:
        raise ValueError("Choose a longer period: the test needs at least three months of prices")
    first = closes.index.get_loc(days[0])
    names = list(closes.columns)
    seen = closes.ffill()
    O, C, S = opens.to_numpy(float), seen.to_numpy(float), momentum.reindex(columns=names).to_numpy(float)
    traded = closes.notna().to_numpy()
    liquid = (volume20.reindex(columns=names) * seen >= MIN_TRADED).to_numpy()
    moved = (t["high"] > t["low"]).to_numpy()
    cash, held, trades, equity, invested = 100.0, {}, [], [], []
    to_buy: list[int] = []
    to_sell: list[int] = []
    fee = cost / 100

    def close_trade(i, t, price):
        nonlocal cash
        h = held.pop(i)
        value = h["shares"] * price * (1 - fee)
        cash += value
        trades.append({"symbol": names[i], "bought": h["day"], "sold": closes.index[t], "buy_price": h["price"],
                       "sell_price": price, "return_pct": (value / h["paid"] - 1) * 100, "days": h["age"]})

    total = cash
    for t in range(first, first + len(days)):  # from here on, t is the position of the day
        for i in to_sell:
            if O[t, i] > 0 and traded[t, i]:
                close_trade(i, t, O[t, i])
            elif held[i]["idle"] >= GIVE_UP:
                close_trade(i, t, C[t, i])
        for i in to_buy:
            if len(held) >= slots or not (O[t, i] > 0 and traded[t, i] and moved[t, i]):
                continue
            paid = min(cash, total / slots)
            if paid < total / slots * 0.2:
                break  # not enough cash left for a meaningful holding
            held[i] = {"shares": paid / (O[t, i] * (1 + fee)), "paid": paid, "price": O[t, i],
                       "day": closes.index[t], "age": 0, "idle": 0}
            cash -= paid
        worth = 0.0
        for i, h in held.items():
            worth += h["shares"] * C[t, i]
            h["age"] += 1
            h["idle"] = 0 if traded[t, i] else h["idle"] + 1
        total = cash + worth
        equity.append(total)
        invested.append(worth / total)
        score = S[t]
        to_sell = [i for i, h in held.items() if score[i] < sell or h["idle"] >= GIVE_UP]
        free = slots - len(held) + len(to_sell)
        ready = [i for i in np.flatnonzero(score >= buy) if i not in held and traded[t, i] and liquid[t, i]] if free > 0 else []
        to_buy = sorted(ready, key=lambda i: -score[i])[:free]

    curve = pd.Series(equity, index=days)
    index = market.reindex(closes.index).ffill().loc[days].bfill()
    index = index / index.iloc[0] * 100
    same = hold_all(closes).loc[days]
    same = same / same.iloc[0] * 100
    out = summary(curve, index, trades, len(held), float(np.mean(invested)))
    out.update(list_final=float(same.iloc[-1]), list_cagr=_cagr(same), list_worst_fall=float(_fall(same).min()))
    return {"summary": out, "years": yearly(curve, index, same), "curve": _weekly(curve, index, same), "trades": trades[::-1][:200]}


def hold_all(closes: pd.DataFrame) -> pd.Series:
    """Every stock in the list held in equal amounts, with no rule and no costs. Today's list was chosen
    with hindsight, so this shows how much of a good result comes from the list and not from the rule."""
    return (1 + closes.ffill(limit=5).pct_change(fill_method=None).mean(axis=1).fillna(0)).cumprod()


def _cagr(s: pd.Series) -> float:
    years = (pd.Timestamp(s.index[-1]) - pd.Timestamp(s.index[0])).days / 365.25
    return float(((s.iloc[-1] / 100) ** (1 / years) - 1) * 100)


def _fall(s: pd.Series) -> pd.Series:
    return (s / s.cummax().clip(lower=100) - 1) * 100


def summary(curve, index, trades, open_now, invested) -> dict:
    wins = sum(t["return_pct"] > 0 for t in trades)
    n = len(trades)
    return {"final": float(curve.iloc[-1]), "market_final": float(index.iloc[-1]), "cagr": _cagr(curve), "market_cagr": _cagr(index),
            "worst_fall": float(_fall(curve).min()), "market_worst_fall": float(_fall(index).min()), "trades": n, "wins": int(wins),
            "win_rate": float(100 * wins / n) if n else None, "avg_days": sum(t["days"] for t in trades) / n if n else None,
            "avg_return": float(sum(t["return_pct"] for t in trades) / n) if n else None,
            "open_positions": open_now, "invested_pct": invested * 100}


def yearly(curve, index, same) -> list[dict]:
    out, before = [], (100.0, 100.0, 100.0)
    for year, part in curve.groupby(lambda d: d[:4]):
        last = part.index[-1]
        end = (float(curve[last]), float(index[last]), float(same[last]))
        rule, market, everything = ((e / b - 1) * 100 for e, b in zip(end, before))
        out.append({"year": int(year), "rule": rule, "market": market, "list": everything})
        before = end
    return out


def _weekly(curve, index, same) -> list[dict]:
    fall, m_fall = _fall(curve), _fall(index)
    keep = list(range(0, len(curve), 5))
    if keep[-1] != len(curve) - 1:
        keep.append(len(curve) - 1)
    return [{"date": curve.index[i], "rule": round(curve.iloc[i], 2), "market": round(index.iloc[i], 2),
             "list": round(same.iloc[i], 2),
             "rule_fall": round(fall.iloc[i], 2), "market_fall": round(m_fall.iloc[i], 2)} for i in keep]
