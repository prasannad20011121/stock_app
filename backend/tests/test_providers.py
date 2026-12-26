from app.providers import news, nse, upstox, yahoo

HEAD = ("SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, "
        "TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n")


def test_daily_file_uses_the_date_inside_the_file():
    # NSE's file named 15-Jan-2026 (a holiday) really holds 14 January
    rows = nse.parse_daily(HEAD + "KOTAKBANK, EQ, 14-Jan-2026, 2132.60, 426.00, 427.60, 418.80, 420.20, 421.00, 424.04, 100, 1, 1, 60, 60.5\n")
    assert list(rows) == ["2026-01-14"]
    k = rows["2026-01-14"]["KOTAKBANK"]
    assert (k["prev_close"], k["open"], k["close"], k["delivery_pct"]) == (2132.60, 426.0, 421.0, 60.5)


def test_daily_file_handles_dashes_and_prefers_the_normal_series():
    rows = nse.parse_daily(HEAD
                           + "ABC, BE, 24-Dec-2026, 10, 11, 12, 9, 11, 11, 11, 50, 1, 1, -, -\n"
                           + "ABC, EQ, 24-Dec-2026, 10, 10, 12, 9, 10.5, 10.5, 11, 70, 1, 1, 7, 10\n"
                           + "ABC, N1, 24-Dec-2026, 900, 900, 900, 900, 900, 900, 900, 5, 1, 1, 5, 100\n"
                           + "XYZ, BE, 24-Dec-2026, 10, 11, 12, 9, 11, 11, 11, 50, 1, 1, -, -\n")["2026-12-24"]
    assert rows["ABC"]["close"] == 10.5
    assert rows["XYZ"]["delivery_pct"] is None


def chart(stamps, closes, volumes, kind="EQUITY", events=None):
    q = {"open": closes, "high": closes, "low": closes, "close": closes, "volume": volumes}
    return {"chart": {"result": [{"meta": {"instrumentType": kind}, "timestamp": stamps, "indicators": {"quote": [q]}, "events": events or {}}]}}


def test_yahoo_drops_holiday_bars_and_missing_prices():
    day = 86400
    start = 1768362300  # 14 January 2026, 9:15 am in India
    bars, splits = yahoo.parse_chart(chart([start, start + day, start + 2 * day], [421.0, 421.0, None], [500, 0, 10],
                                           events={"splits": {"x": {"date": start, "numerator": 5, "denominator": 1}}}))
    assert [b[0] for b in bars] == ["2026-01-14"]
    assert splits == [("2026-01-14", 5.0)]


def test_yahoo_keeps_index_days_without_volume():
    bars, _ = yahoo.parse_chart(chart([1768362300], [26000.0], [0], kind="INDEX"))
    assert len(bars) == 1


def test_results_in_dollars_are_converted_but_never_mixed():
    point = lambda cur, v: {"asOfDate": "2026-03-31", "currencyCode": cur, "reportedValue": {"raw": v}}
    parse = lambda *blocks: yahoo.parse_fundamentals({"timeseries": {"result": [{"meta": {"type": [k]}, k: v} for k, v in blocks]}})
    shares = ("annualOrdinarySharesNumber", [point("INR", 7.0)])
    rate = lambda currency: {"USD": 90.0}[currency]
    infosys = yahoo.in_rupees(parse(("annualNetIncome", [None, point("USD", 2.0)]), shares), rate)
    assert infosys == [("A", "2026-03-31", "NetIncome", 180.0), ("A", "2026-03-31", "OrdinarySharesNumber", 7.0), ("A", "2026-03-31", "ExchangeRate", 90.0)]
    mixed = yahoo.in_rupees(parse(("annualNetIncome", [point("INR", 5.0)]), ("quarterlyNetIncome", [point("USD", 1.0)]), shares), rate)
    assert [p[2:] for p in mixed] == [("NetIncome", 5.0), ("OrdinarySharesNumber", 7.0)]


def test_news_keeps_only_safe_links_newest_first():
    item = lambda t, link, d: f"<item><title>{t} - Paper</title><link>{link}</link><pubDate>{d}</pubDate><source url='x'>Paper</source></item>"
    items = news.parse("<rss><channel>" + item("Old", "https://a.in/1", "Mon, 21 Dec 2026 05:00:00 GMT")
                       + item("New", "https://a.in/2", "Thu, 24 Dec 2026 05:00:00 GMT") + item("Bad", "javascript:alert(1)", "Thu, 24 Dec 2026 05:00:00 GMT")
                       + "</channel></rss>")
    assert [(i["title"], i["source"]) for i in items] == [("New", "Paper"), ("Old", "Paper")]


def test_upstox_reply_is_matched_by_key():
    # the reply format is copied from Upstox's documentation
    reply = {"status": "success", "data": {"NSE_EQ:KOTAKBANK": {"last_price": 430.0, "instrument_token": "NSE_EQ|INE237A01036", "ltq": 75, "volume": 170325, "cp": 421.0}}}
    out = upstox.parse(reply, {"NSE_EQ|INE237A01036": "KOTAKBANK"})
    assert out["KOTAKBANK"]["price"] == 430.0
    assert round(out["KOTAKBANK"]["change_pct"], 2) == 2.14
