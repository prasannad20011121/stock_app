from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.analysis import backtest, indicators, indication, scores

WEIGHTS = {"momentum": 40, "quality": 35, "valuation": 25}
TODAY = date(2026, 12, 24)


def frame(values, name="A"):
    return pd.DataFrame({name: [float(v) for v in values]}, index=pd.bdate_range("2020-01-01", periods=len(values)).strftime("%Y-%m-%d"))


# ---- indicators ----
def test_average_and_ramp():
    assert indicators.sma(frame([1, 2, 3, 4]), 3)["A"].tolist()[2:] == [2, 3]
    assert indicators.ramp(pd.Series([0, 5, 20]), 0, 10).tolist() == [0, 0.5, 1]
    assert indicators.ramp(pd.Series([2.0, 0.1]), 2.0, 0.1).tolist() == [0, 1]  # lower is better


def test_rsi_matches_a_hand_worked_value():
    # 14 changes: gains add up to 7, losses to 3.5. The first Wilder average weighs recent days more, so compute it step by step.
    closes = [100, 101, 100.5, 101.5, 101, 102, 101.5, 102.5, 102, 103, 102.5, 103.5, 103, 104, 103.5]
    gain = loss = None
    for a, b in zip(closes, closes[1:]):
        up, down = max(b - a, 0), max(a - b, 0)
        gain = up if gain is None else gain + (up - gain) / 14
        loss = down if loss is None else loss + (down - loss) / 14
    assert indicators.rsi(frame(closes))["A"].iloc[-1] == pytest.approx(100 * gain / (gain + loss), abs=0.01)
    assert indicators.rsi(frame(range(1, 40)))["A"].iloc[-1] == 100
    assert indicators.rsi(frame([5] * 40))["A"].iloc[-1] == 50


def prices(seed=1, days=420, drift=0.001):
    r = np.random.default_rng(seed)
    close = frame(100 * np.cumprod(1 + drift + r.normal(0, 0.015, days)))
    return close, close * 1.01, close * 0 + 1e6, pd.Series(np.linspace(100, 110, days), index=close.index)


def test_momentum_rises_with_the_price_and_stays_in_range():
    up = indicators.momentum(indicators.compute(*prices(drift=0.004)))["A"].iloc[-1]
    down = indicators.momentum(indicators.compute(*prices(drift=-0.004)))["A"].iloc[-1]
    assert 0 <= down < 30 < 70 < up <= 100


def test_momentum_never_uses_later_prices():
    close, high, volume, market = prices()
    whole = indicators.momentum(indicators.compute(close, high, volume, market))["A"]
    cut = 330
    part = indicators.momentum(indicators.compute(close[:cut], high[:cut], volume[:cut], market[:cut]))["A"]
    pd.testing.assert_series_equal(whole[:cut], part)


def test_momentum_needs_enough_history():
    c, h, v, m = prices(days=40)
    assert indicators.momentum(indicators.compute(c, h, v, m))["A"].isna().all()


# ---- company results ----
def points(annual, quarterly=()):
    rows = [{"period": "A", "as_of": f"{y}-03-31", "metric": k, "value": v} for k, vals in annual.items() for y, v in zip(range(2027 - len(vals), 2027), vals)]
    return rows + [{"period": "Q", "as_of": d, "metric": k, "value": v} for k, d, v in quarterly]


GOOD = {"NetIncome": [80, 100, 120, 150], "OperatingRevenue": [700, 800, 900, 1000], "StockholdersEquity": [300, 400, 500, 600], "TotalAssets": [500, 600, 700, 800],
        "CurrentLiabilities": [100] * 4, "EBIT": [120, 140, 170, 200], "InterestExpense": [2] * 4, "TotalDebt": [30] * 4, "OperatingCashFlow": [90, 110, 130, 160], "OrdinarySharesNumber": [10] * 4}
QUARTERS = ["2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]


def test_ratios_from_the_last_four_quarters():
    q = [("NetIncome", d, v) for d, v in zip(QUARTERS, [30, 35, 40, 45, 50])] + [("OperatingRevenue", d, v) for d, v in zip(QUARTERS, [200, 210, 220, 230, 240])]
    f = scores.facts(points(GOOD, q), [], 340.0, "Chemicals", TODAY)
    assert f["profit_12m"] == 170 and f["profit_basis"] == "last 4 quarters"
    assert f["pe"] == pytest.approx(3400 / 170) and f["pb"] == pytest.approx(3400 / 600)
    assert f["roe"] == pytest.approx(150 / 550) and f["roce"] == pytest.approx(200 / 650) and f["debt_equity"] == 0.05  # yearly averages
    assert f["profit_yoy"] == pytest.approx(50 / 30 - 1) and f["sales_yoy"] == pytest.approx(0.2)
    assert scores.quality(f)[0] > 90


def test_old_quarters_fall_back_to_the_full_year():
    """HDFCBANK's newest quarter on Yahoo was June 2025."""
    f = scores.facts(points(GOOD, [("NetIncome", "2025-03-31", 40), ("NetIncome", "2025-06-30", 40)]), [], 300.0, "Financial Services", TODAY)
    assert f["profit_12m"] == 150 and f["profit_basis"] == "last full year"
    assert f["profit_yoy"] is None


def test_a_gap_between_quarters_is_not_counted_as_a_year():
    f = scores.facts(points(GOOD, [("NetIncome", d, 40) for d in ("2025-06-30", "2025-12-31", "2026-06-30", "2026-09-30")]), [], 300.0, "Chemicals", TODAY)
    assert f["profit_basis"] == "last full year"


def test_shares_are_corrected_for_a_later_split():
    before = scores.facts(points(GOOD), [{"date": "2026-01-14", "ratio": 5.0}], 100.0, "Chemicals", TODAY)
    after = scores.facts(points(GOOD), [{"date": "2026-08-01", "ratio": 5.0}], 20.0, "Chemicals", TODAY)
    assert before["market_cap"] == after["market_cap"] == 1000


def test_loss_making_and_indebted_company_scores_low():
    bad = {**GOOD, "NetIncome": [50, 20, -10, -80], "EBIT": [60, 30, 5, -20], "TotalDebt": [900] * 4, "OperatingRevenue": [900, 800, 700, 600], "OperatingCashFlow": [10, 5, -5, -20]}
    f = scores.facts(points(bad), [], 100.0, "Chemicals", TODAY)
    assert f["loss"] and f["pe"] is None
    assert scores.quality(f)[0] < 15


def test_banks_are_scored_without_ebit():
    bank = {k: v for k, v in GOOD.items() if k not in ("EBIT", "CurrentLiabilities")} | {"TotalAssets": [6000, 7000, 8000, 9000], "TotalDebt": [4000] * 4}
    q, known = scores.quality(scores.facts(points(bank), [], 100.0, "Financial Services", TODAY))
    assert known == 1 and q > 70  # heavy borrowing is normal for a lender


def test_goodwill_is_left_out_for_lenders():
    """HDFC Bank: 816,740 crore of equity on Yahoo, but 518,769 without the merger's goodwill."""
    bank = {"NetIncome": [673, 704], "StockholdersEquity": [7676, 8167], "TangibleBookValue": [4676, 5187], "TotalAssets": [48187, 52621], "OrdinarySharesNumber": [15.4] * 2}
    f = scores.facts(points(bank), [], 860.0, "Financial Services", TODAY)
    assert f["roe"] == pytest.approx(0.143, abs=0.001) and f["pb"] == pytest.approx(2.55, abs=0.01)
    assert scores.facts(points(bank), [], 860.0, "Chemicals", TODAY)["roe"] == pytest.approx(0.0889, abs=0.001)


def test_no_results_means_no_quality_score():
    f = scores.facts([], [], 100.0, "Chemicals", TODAY)
    assert scores.quality(f)[0] is None and f["results_old"]


def test_valuation_ranks_inside_the_industry_and_a_loss_is_not_cheap():
    t = pd.DataFrame({"industry": ["X"] * 6, "pe": [10, 20, 30, 40, 50, None], "pb": [1, 2, 3, 4, 5, 0.5], "roe": [0.1] * 6, "roce": [0.1] * 6, "debt_equity": [0.1] * 6,
                      "loss": [False] * 5 + [True], "lender": [False] * 6}, index=list("abcdef"))
    out = scores.valuation(t)
    assert out["valuation"][list("abcde")].is_monotonic_decreasing
    assert out["valuation"]["f"] < out["valuation"]["b"]
    assert out["peer_pe"]["a"] == 30


# ---- indication ----
def test_levels_and_limits():
    assert [indication.decide(s, 60, True) for s in (70, 69.9, 55, 40, 25, 24.9)] == ["Strong", "Positive", "Positive", "Neutral", "Weak", "Avoid"]
    assert indication.decide(90, 30, True) == "Neutral"  # weak company
    assert indication.decide(90, 80, False) == "Positive"  # below its 200-day average
    assert indication.decide(30, 30, False) == "Weak"  # limits never raise a result
    assert indication.decide(80, 80, None) == "Strong"


def test_small_moves_around_a_cut_do_not_change_the_indication():
    day = lambda score, before: indication.decide(score, 80, True, before)
    assert day(71, "Positive") == "Positive" and day(72, "Positive") == "Strong"
    assert day(69, "Strong") == "Strong" and day(67.9, "Strong") == "Positive"
    assert day(30, "Strong") == "Weak"  # a big move counts at once
    assert day(71, None) == "Strong" and day(71, indication.NO_DATA) == "Strong"
    assert indication.decide(69, 80, False, "Strong") == "Positive"  # limits still apply at once


def test_overall_needs_most_of_the_scores():
    assert indication.overall(80, 60, 70, WEIGHTS) == pytest.approx(71)
    assert indication.overall(None, None, 90, WEIGHTS) is None
    assert indication.overall(None, 50, 90, WEIGHTS) == pytest.approx((25 * 50 + 40 * 90) / 65)
    assert indication.overall(float("nan"), None, 90, WEIGHTS) is None


def test_money_uses_indian_commas():
    assert [indication.money(x) for x in (999, 1842.6, 123456, 12345678)] == ["₹999", "₹1,843", "₹1,23,456", "₹1,23,45,678"]


def test_reasons_cover_both_sides():
    good, bad = indication.reasons({"price": 110, "sma50": 100, "sma200": 90, "rsi": 74, "pe": 40, "peer_pe": 25, "roe": 0.24, "peer_roe": 0.18, "debt_equity": 0.02, "lender": False})
    assert good[0].startswith("Price is above") and any("ROE is 24.0%" in g for g in good)
    assert any("RSI is 74" in b for b in bad) and any("P/E of 40.0 is above" in b for b in bad)


# ---- backtest ----
def table(opens, closes, scores_, volume=1e9):
    o, c, s = frame(opens), frame(closes), frame(scores_)
    return {"open": o, "close": c, "high": c + 1, "low": c - 1, "volume": c * 0 + volume, "market": c["A"] * 0 + 100.0}, s, c * 0 + volume


def play(t, s, v, **k):
    return backtest.run(t, s, v, **{"buy": 70, "sell": 45, "start": "2020-01-01", "end": "2030-01-01", "slots": 1, "cost": 0, **k})


def test_a_signal_is_traded_at_the_next_open():
    n = 80
    opens, closes, s = [100.0] * n, [100.0] * n, [50.0] * n
    s[10], opens[11], closes[10] = 90, 120, 100  # decided on day 10, bought at 120 on day 11
    s[20], opens[21] = 10, 150  # sold at 150 on day 21
    trade = play(*table(opens, closes, s))["trades"][0]
    assert (trade["buy_price"], trade["sell_price"], trade["days"]) == (120, 150, 10)
    assert trade["return_pct"] == pytest.approx(25)


def test_costs_are_charged_both_ways():
    n = 80
    s = [50.0] * n
    s[10], s[20] = 90, 10
    r = play(*table([100.0] * n, [100.0] * n, s), cost=1)
    assert r["summary"]["final"] == pytest.approx(100 * 0.99 / 1.01)


def test_frozen_and_thinly_traded_shares_are_not_bought():
    n = 80
    s = [90.0] * n
    t, sc, v = table([100.0] * n, [100.0] * n, s)
    assert play({**t, "high": t["close"], "low": t["close"]}, sc, v)["summary"]["open_positions"] == 0
    assert play(t, sc, v * 0 + 10)["summary"]["open_positions"] == 0
    assert play(t, sc, v)["summary"]["open_positions"] == 1


def test_changing_the_future_does_not_change_the_past():
    close, high, volume, market = prices(days=500)
    t = {"open": close.shift(1).bfill(), "close": close, "high": high, "low": close * 0.99, "volume": volume * 1000, "market": market}
    run = lambda t: play(t, indicators.momentum(indicators.compute(t["close"], t["high"], t["volume"], t["market"])), t["volume"], buy=60, start=close.index[250])["curve"]
    later = {k: v.copy() for k, v in t.items()}
    for k in ("open", "close", "high", "low"):
        later[k].iloc[400:] *= 3
    then = close.index[399]
    before, after = run(t), run(later)
    assert [p for p in before if p["date"] <= then] == [p for p in after if p["date"] <= then]
    assert before[-1] != after[-1]


def test_fair_comparison_is_the_average_of_the_list():
    c = pd.DataFrame({"A": [100.0, 110, 110], "B": [100.0, 100, 90]}, index=["2020-01-01", "2020-01-02", "2020-01-03"])
    assert backtest.hold_all(c).tolist() == pytest.approx([1, 1.05, 1.05 * 0.95])
