"""Small online page for Stock Analyser: shows the scores and reasons that your own computer worked out.

It only reads two encrypted files. It has no prices from during the day and no alerts, and it cannot change anything.
"""
import os
from datetime import date, datetime, timedelta, timezone
from html import escape
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import altair as alt
import pandas as pd
import streamlit as st

import look
import news
from sealed import BadFile, WrongPassword, unlock

DATA_URL = os.getenv("DATA_URL") or "https://raw.githubusercontent.com/prasannad20011121/stock_app/streamlit-data/latest.bin"
IST = timezone(timedelta(hours=5, minutes=30))
NO_DATA = "Not enough data"
MOST = 500  # rows sent to the browser at once, to stay quick on a phone
OPS = {"above": "is above", "below": "is below", "at_least": "is at least", "at_most": "is at most"}
TEST = {"above": lambda a, b: a > b, "below": lambda a, b: a < b, "at_least": lambda a, b: a >= b, "at_most": lambda a, b: a <= b}
GOLD, BLUE, GREEN, GREY = "#ffb938", "#338ced", "#00a888", "#9bb4b6"

st.set_page_config(page_title="Stock Analyser", page_icon="📈", layout="wide")


@st.cache_data(ttl=600, show_spinner="Getting the latest results…")
def download(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "StockAnalyser-online"})
    if token := os.getenv("GITHUB_TOKEN"):  # only needed if the repository is made private
        request.add_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=20) as reply:
        return reply.read(20_000_000)


@st.cache_resource(ttl=3600, max_entries=4, show_spinner="Opening the results…")
def read(blob: bytes, password: str) -> dict:
    """Shared by everyone who has the password, so the code below must never change it."""
    return unlock(blob, password)


def details() -> dict | None:
    """The larger file: price lines, company results and the last backtest. Read only when a page needs it."""
    try:
        return read(download(DATA_URL.replace("latest.bin", "details.bin")), st.session_state.password)
    except (HTTPError, URLError, TimeoutError, WrongPassword, BadFile):
        return None


@st.cache_data(ttl=1800, max_entries=200, show_spinner="Reading the news…")
def headlines(company: str) -> list[dict]:
    return news.search(company)


def html(inner: str) -> None:
    st.html(look.wrap(inner))


def day(text: str | None, year=True) -> str:
    if not text:
        return look.DASH
    d = date.fromisoformat(text[:10])
    return f"{d.day} {d:%b %Y}" if year else f"{d.day} {d:%b}"


def results() -> dict:
    """The unlocked results. Until the right password is typed, nothing else on the page runs."""
    try:
        blob = download(DATA_URL)
    except HTTPError as e:
        st.error("No results have been uploaded yet. Run publish.bat on the computer that has the main app." if e.code == 404 else f"GitHub did not send the results (error {e.code}). Try again in a few minutes.")
        st.stop()
    except (URLError, TimeoutError):
        st.error("The results could not be reached. Try again in a few minutes.")
        st.stop()
    word = st.session_state.get("password")
    if word:
        try:
            return read(blob, word)
        except WrongPassword:
            st.session_state.pop("password")
            st.session_state.wrong = True
        except BadFile:
            st.error("The results file is damaged. Run publish.bat again.")
            st.stop()
    _, middle, _ = st.columns([1, 1.1, 1])
    with middle:
        html('<div style="height:7vh"></div><div class="n" style="font-size:32px">Stock Analyser</div><div class="l" style="margin:4px 0 10px">This page is private. Type the password you were given.</div>')
        with st.form("door", border=True):
            typed = st.text_input("Password", type="password")
            if st.form_submit_button("Open", type="primary", width="stretch"):
                st.session_state.password = typed.strip() or "-"
                st.session_state.wrong = False
                st.rerun()
        if st.session_state.get("wrong"):
            st.error("That password is not right.")
    st.stop()


def go_to(symbol: str) -> None:
    st.session_state.symbol = symbol
    st.switch_page(PAGES["stock"])


def market() -> None:
    shown = st.segmented_control("Stocks", ["Nifty 500", "Every NSE stock"], default="Nifty 500", label_visibility="collapsed") if SMALLER else "Nifty 500"
    stocks = STOCKS if shown == "Every NSE stock" else [s for s in STOCKS if s.get("nifty500", True)]
    first, second = st.columns([1.6, 1])
    with first:
        nifty, wide = DATA["markets"][0], DATA["markets"][-1]
        up = sum((s["change"] or 0) > 0 for s in stocks)
        down = sum((s["change"] or 0) < 0 for s in stocks)
        html(f'<div class="c hero"><div class="r"><div><div class="l">{nifty["name"]}</div><div class="n" style="font-size:42px;line-height:1.1">{look.number(nifty["value"])}</div>{look.change(nifty["change"])} <span class="l">on {day(DATA["date"], False)}</span></div>'
             f'<div style="text-align:right"><div class="l">{wide["name"]}</div><div class="n" style="font-size:20px">{look.number(wide["value"])}</div>{look.change(wide["change"])}</div></div>'
             f'<div style="margin:12px 0">{look.spark([p[1] for p in nifty["line"]], 700, 110)}</div><div class="l">The line shows the last three months. On {day(DATA["date"], False)}, <b class="n up">{up}</b> stocks rose and <b class="n dn">{down}</b> fell.</div></div>')
    with second:
        count = {k: sum(s["indication"] == k for s in stocks) for k in look.COLORS}
        most = max(count.values()) or 1
        rows = "".join(f'<div style="display:grid;grid-template-columns:104px 1fr 38px;gap:12px;align-items:center;margin-bottom:13px"><span>{look.pill(k)}</span><div style="height:15px;border-radius:0 5px 5px 0;width:{100 * n / most:.1f}%;background:{look.COLORS[k]}"></div><span class="n" style="text-align:right;font-size:18px">{n}</span></div>' for k, n in count.items())
        html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:16px">Stocks by indication</div>{rows}<div class="l">{look.number(sum(count.values()), 0)} of {look.number(len(stocks), 0)} stocks have enough data.</div></div>')

    st.subheader("Top rated now")
    top = sorted((s for s in stocks if s["score"] is not None), key=lambda s: (DATA["levels"].index(s["indication"]), -s["score"]))[:4]
    for box, s in zip(st.columns(4), top):
        with box:
            html(f'<div class="c"><div class="r" style="align-items:flex-start"><div style="min-width:0"><b style="display:block;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{escape(look.company(s["name"]))}</b><div class="l">{escape(look.industry(s["industry"]))}</div><div style="margin-top:10px">{look.pill(s["indication"])}</div></div>{look.ring(s)}</div>'
                 f'<div style="margin:10px 0 6px">{look.spark(s["line"])}</div><div class="r"><span class="n" style="font-size:18px">{look.rupees(s["price"])}</span>{look.change(s["change"])}</div></div>')
            if st.button("See why", key="top" + s["symbol"], width="stretch"):
                go_to(s["symbol"])
    st.caption("In the ring: Quality is blue (outside), Valuation is green, Momentum is gold (inside). The number is the overall score out of 100.")

    changed = [s for s in stocks if s["was"] in look.COLORS and s["indication"] in look.COLORS and s["was"] != s["indication"]]
    st.subheader(f"Indication changed on {day(DATA['date'], False)}")
    if not changed:
        st.write("No stock changed its indication.")
    order = DATA["levels"].index
    changed.sort(key=lambda s: (-abs(order(s["was"]) - order(s["indication"])), order(s["indication"]), s["name"]))
    if len(changed) > 60:
        st.caption(f"The 60 biggest changes of {len(changed)}.")
        changed = changed[:60]
    if changed:
        rows = "".join(f'<div class="r c" style="padding:11px 14px"><b style="font-weight:600;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{escape(look.company(s["name"]))}</b><span style="flex:none">{look.pill(s["was"])} <span class="l">to</span> {look.pill(s["indication"])}</span></div>' for s in changed)
        html(f'<div class="g" style="grid-template-columns:repeat(auto-fill,minmax(min(100%,390px),1fr));gap:10px">{rows}</div>')


def show_table(found: list[dict], name: str) -> None:
    """A table of stocks. Ticking a row opens that stock."""
    if len(found) > MOST:
        st.caption(f"Showing the first {MOST}, best scores first. Use the filters to narrow the list.")
        found = found[:MOST]
    table = pd.DataFrame([{"Company": look.company(s["name"]), "Indication": f'{look.MARKS.get(s["indication"], "")} {s["indication"]}'.strip(), "Score": s["score"], "Quality": s["quality"], "Valuation": s["valuation"], "Momentum": s["momentum"],
                           "Last 3 months": s["line"], "Price ₹": s["price"], "Change %": s["change"], "Hardly trades": bool(s.get("thin")), "P/E": s["pe"], "ROE %": None if s["roe"] is None else s["roe"] * 100, "Industry": look.industry(s["industry"])} for s in found])
    bar = lambda color: st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f", color=color)
    chosen = st.dataframe(table, hide_index=True, height=620, on_select="rerun", selection_mode="single-row", key="table-" + name, column_config={
        "Company": st.column_config.TextColumn(pinned=True), "Score": st.column_config.NumberColumn(format="%.0f"), "Quality": bar(look.Q), "Valuation": bar(look.V), "Momentum": bar(look.M),
        "Last 3 months": st.column_config.LineChartColumn(), "Price ₹": st.column_config.NumberColumn(format="%.2f"), "Change %": st.column_config.NumberColumn(format="%+.2f"),
        "P/E": st.column_config.NumberColumn(format="%.1f"), "ROE %": st.column_config.NumberColumn(format="%.1f")})
    if chosen.selection.rows:
        go_to(found[chosen.selection.rows[0]]["symbol"])


def listing() -> None:
    a, b, c, d = st.columns([1.4, 1.5, 1.2, 1], vertical_alignment="bottom")
    text = a.text_input("Search", placeholder="Company or symbol").strip().lower()
    levels = b.multiselect("Indication", [*DATA["levels"], NO_DATA], placeholder="All")
    kinds = c.multiselect("Industry", sorted({look.industry(s["industry"]) for s in STOCKS}), placeholder="All")
    size = d.selectbox("Stocks", ["Every NSE stock", "Nifty 500", "Nifty 50"] if SMALLER else ["Nifty 500", "Nifty 50"])
    fits = {"Nifty 500": lambda s: s.get("nifty500", True), "Nifty 50": lambda s: s["nifty50"]}.get(size, lambda s: True)
    found = [s for s in STOCKS if (not text or text in s["name"].lower() or text in s["symbol"].lower()) and (not levels or s["indication"] in levels)
             and (not kinds or look.industry(s["industry"]) in kinds) and fits(s)]
    found.sort(key=lambda s: -(s["score"] if s["score"] is not None else -1))
    st.caption(f"{look.number(len(found), 0)} stocks. Tick the box beside a stock to see its reasons. Click a heading to sort.")
    if not found:
        st.info("No stock matches. Clear one of the filters.")
        return
    show_table(found, "all")


def stock() -> None:
    by_symbol = {s["symbol"]: s for s in sorted(STOCKS, key=lambda s: s["name"])}
    names = list(by_symbol)
    # keep the choice under a name of its own: Streamlit forgets a box's value when another page is opened
    now = st.session_state.get("symbol")
    picked = st.selectbox("Company", names, index=names.index(now) if now in by_symbol else None, format_func=lambda x: f"{look.company(by_symbol[x]['name'])} ({x})", placeholder="Type a company name")
    if not picked:
        st.info("Choose a company to see its indication and the reasons.")
        return
    st.session_state.symbol = picked
    s = by_symbol[picked]
    since = f'{s["indication"]} since {"at least " if s["since_start"] else ""}{day(s["since"])}'
    parts = "".join(f'<div class="r" style="margin-bottom:10px"><span><span style="display:inline-block;width:11px;height:11px;border-radius:4px;background:{color};margin-right:9px"></span>{name}</span><span class="n" style="font-size:22px">{look.number(s[key], 0)}</span></div>'
                    for name, key, color in (("Quality", "quality", look.Q), ("Valuation", "valuation", look.V), ("Momentum", "momentum", look.M)))
    color = {"Strong": "#3ddc8e", "Positive": "#3ddc8e", "Weak": "#f0a878", "Avoid": "#ff7d7d"}.get(s["indication"], "#eef6f5")
    html(f'<div class="c hero" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,270px),1fr));gap:28px;align-items:center">'
         f'<div><div class="n" style="font-size:27px;line-height:1.2">{escape(look.company(s["name"]))}</div><div class="l">NSE: {escape(s["symbol"])} · {escape(look.industry(s["industry"]))}</div><div class="n" style="font-size:40px;margin-top:8px">{look.rupees(s["price"])}</div>{look.change(s["change"])} <span class="l">close on {day(DATA["date"], False)}</span><div class="l" style="margin-top:8px">Year low {look.rupees(s["low"], 0)}, high {look.rupees(s["high"], 0)}</div></div>'
         f'<div style="display:flex;gap:22px;align-items:center;flex-wrap:wrap">{look.ring(s, 150, 11.5, 40)}<div style="flex:1;min-width:130px">{parts}</div></div>'
         f'<div><div class="l">Indication</div><div class="n" style="font-size:{44 if s["score"] is not None else 27}px;line-height:1.15;color:{color}">{escape(s["indication"])}</div>{look.scale(s["score"]) if s["score"] is not None else ""}<div class="l" style="margin-top:10px">{escape(since)}</div></div></div>')
    view = st.segmented_control("View", ["Overview", "Results", "News"], default="Overview", label_visibility="collapsed") or "Overview"
    if view == "Results":
        return company_results(s)
    if view == "News":
        return company_news(s)
    good, bad = st.columns(2)
    with good:
        html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:12px">Reasons for</div>{look.reasons(s["for"] or [], True)}</div>')
    with bad:
        html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:12px">Reasons against</div>{look.reasons(s["against"] or [], False)}</div>')
    left, right = st.columns([1.5, 1])
    with left, st.container(border=True):
        price_chart(s)
    with right:
        rows = [("P/E", "Loss" if s["loss"] else look.number(s["pe"], 1), look.number(s["peer_pe"], 1)), ("P/B", look.number(s["pb"], 1), look.number(s["peer_pb"], 1)), ("ROE", look.percent(s["roe"]), look.percent(s["peer_roe"]))]
        if not s["lender"]:
            rows += [("ROCE", look.percent(s["roce"]), look.percent(s["peer_roce"])), ("Debt / equity", look.number(s["debt"]), look.number(s["peer_debt"]))]
        rows += [("RSI", look.number(s["rsi"], 0), ""), ("Market value", look.DASH if s["value"] is None else f"₹{look.number(s['value'] / 1e7, 0)} Cr", "")]
        body = "".join(f'<tr><td>{a}</td><td class="n">{b}</td><td class="l">{c}</td></tr>' for a, b, c in rows)
        note = f"Industry shows the middle company. Results up to {day(s['results'])}." if s["results"] else "No company results are available."
        html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:8px">Key numbers</div><table><tr><th></th><th>Company</th><th>Industry</th></tr>{body}</table><div class="l" style="margin-top:8px">{note}{" These results are old." if s["old"] else ""}</div></div>')


def line_chart(frame: pd.DataFrame, colors: dict[str, str], height: int, money: str = ",.0f", zero: bool = False) -> None:
    """frame has a 'Day' column of dates, and one column for each name in colors."""
    long = frame.melt("Day", value_vars=list(colors), var_name="Line", value_name="Value").dropna()
    chart = alt.Chart(long).mark_line(strokeWidth=2.2).encode(
        x=alt.X("Day:T", title=None, axis=alt.Axis(grid=False, tickCount=6, format="%b %y")), y=alt.Y("Value:Q", title=None, scale=alt.Scale(zero=zero), axis=alt.Axis(format=money, tickCount=5)),
        color=alt.Color("Line:N", title=None, scale=alt.Scale(domain=list(colors), range=list(colors.values())), legend=alt.Legend(orient="top") if len(colors) > 1 else None),
        tooltip=[alt.Tooltip("Day:T", format="%d %b %Y"), "Line:N", alt.Tooltip("Value:Q", format=",.2f")]).properties(height=height)
    st.altair_chart(chart, width="stretch")


def price_chart(s: dict) -> None:
    more = details()
    line = (more or {}).get("prices", {}).get(s["symbol"])
    if not line:
        st.markdown("**Closing price**")
        st.write("No price history is available for this stock.")
        return
    span = st.segmented_control("Closing price", ["3 months", "6 months", "1 year"], default="1 year") or "1 year"
    frame = pd.DataFrame({"Day": pd.to_datetime(more["days"]), "Price": line})
    frame["50-day average"] = frame["Price"].ffill().rolling(50, min_periods=50).mean()
    line_chart(frame.tail({"3 months": 63, "6 months": 125, "1 year": 250}[span]), {"Price": GOLD, "50-day average": BLUE}, 290)


def company_results(s: dict) -> None:
    found = (details() or {}).get("results", {}).get(s["symbol"])
    if not found:
        st.info("No company results are available for this stock.")
        return
    month = lambda d: f"{date.fromisoformat(d):%b %y}"
    for title, period in (("Quarterly results", "Q"), ("Yearly results", "A")):
        data = found.get(period)
        if not data or not any(k in data for k in ("Sales", "Net profit")):
            continue
        with st.container(border=True):
            st.markdown(f"**{title}** (₹ crore)")
            for box, name, color in zip(st.columns(2), ("Sales", "Net profit"), (BLUE, GREEN)):
                frame = pd.DataFrame({"Period": [month(d) for d in data["days"]], name: data.get(name) or [None] * len(data["days"])}).dropna()
                if len(frame):
                    base = alt.Chart(frame).encode(x=alt.X("Period:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)), y=alt.Y(f"{name}:Q", title=None, axis=None))
                    bars = base.mark_bar(size=26, cornerRadiusEnd=4).encode(color=alt.condition(alt.datum[name] >= 0, alt.value(color), alt.value("#e0504f")))
                    text = base.mark_text(dy=-9, color="#eef6f5", fontSize=13).encode(text=alt.Text(f"{name}:Q", format=",.0f"))
                    box.caption(name)
                    box.altair_chart((bars + text).properties(height=170), width="stretch")
    data = found.get("A")
    if data:
        rows = "".join(f'<tr><td>{escape(k)}</td>{"".join(f"<td class=n>{look.number(v, 0)}</td>" for v in values)}</tr>' for k, values in data.items() if k != "days")
        html(f'<div class="c" style="overflow-x:auto"><div class="n" style="font-size:17px;margin-bottom:8px">Yearly figures <span class="l">₹ crore</span></div><table><tr><th>Year ending</th>{"".join(f"<th>{month(d)}</th>" for d in data["days"])}</tr>{rows}</table></div>')


def company_news(s: dict) -> None:
    try:
        items = headlines(look.company(s["name"]))
    except Exception:  # the news is an extra: a problem there must not break the page
        st.info("The news could not be reached. Try again later.")
        return
    if not items:
        st.write("No news in the last two months.")
    for x in items:
        with st.container(border=True):
            st.link_button(x["title"], x["link"], type="tertiary")
            st.caption(f'{x["source"]} · {x["when"].day} {x["when"]:%b %Y}')


def screen() -> None:
    fields = DATA.get("fields")
    if not fields:
        st.info("The screener appears after the next upload from your computer.")
        return
    labels = {f"{f['label']} ({f['unit']})" if f["unit"] else f["label"]: i for i, f in enumerate(fields)}
    names, at = list(labels), {f["key"]: i for i, f in enumerate(fields)}
    presets = {p["name"]: p["rules"] for p in DATA["presets"]}
    chosen = st.pills("Ready-made screens", list(presets), default=next(iter(presets)))
    rules = presets.get(chosen, [])
    st.caption("Your rules. A stock must pass all of them. Add a row at the bottom, or tick a row to delete it.")
    start = pd.DataFrame([{"Check": names[at[r["field"]]], "Condition": OPS[r["op"]], "Value": float(r["value"])} for r in rules] or [{"Check": None, "Condition": None, "Value": None}])
    edited = st.data_editor(start, key=f"rules-{chosen}", num_rows="dynamic", hide_index=True, width="stretch", column_config={
        "Check": st.column_config.SelectboxColumn(options=names, required=True, width="medium"), "Condition": st.column_config.SelectboxColumn(options=list(OPS.values()), required=True),
        "Value": st.column_config.NumberColumn(required=True, format="%.2f")})
    sizes = {"Every NSE stock": lambda s: True, "Nifty 500": lambda s: s.get("nifty500", True), "Nifty 50": lambda s: s["nifty50"]}
    size = st.segmented_control("Stocks", list(sizes), default="Nifty 500") or "Nifty 500"
    back = {text: key for key, text in OPS.items()}
    ready = [(labels[r.Check], TEST[back[r.Condition]], float(r.Value)) for r in edited.dropna().itertuples() if r.Check in labels and r.Condition in back]
    found = [s for s in STOCKS if s["score"] is not None and sizes[size](s) and all(s["facts"][i] is not None and passes(s["facts"][i], value) for i, passes, value in ready)]
    found.sort(key=lambda s: -s["score"])
    st.subheader(f"{look.number(len(found), 0)} {'stock matches' if len(found) == 1 else 'stocks match'}")
    if found:
        show_table(found, "screen")
    else:
        st.write("No stock passes all these rules. Remove one, or use a lower number.")


def backtest() -> None:
    test = (details() or {}).get("backtest")
    if not test:
        st.info("No backtest yet. Run one in the main app on your computer, and it appears here after the next upload.")
        return
    s, p = test["summary"], test["params"]
    pc = lambda x: look.DASH if x is None else look.number(x, 1) + "%"
    st.write(f"Buy when Momentum is at least {p['buy']:g}, sell when it drops below {p['sell']:g}, up to {p['slots']} stocks, {p['cost']:g}% cost per trade. {day(test['from'])} to {day(test['to'])}. To run a new test, use the main app.")
    st.warning(f"**Read this before trusting the result.** The test uses today's Nifty 500 list, and many of these stocks are in it because they already rose. Just holding all of them equally would have made {pc(s['list_cagr'])} a year, "
               f"against {pc(s['market_cagr'])} for the real Nifty 500. Compare our rule with the \"Same stocks\" line, and expect much less in real life. Dividends and tax are left out.")
    boxes = st.columns(4)
    boxes[0].metric("Return per year", pc(s["cagr"]), border=True, help=f"Same stocks, all held: {pc(s['list_cagr'])}. Nifty 500: {pc(s['market_cagr'])}")
    boxes[1].metric("Worst fall", pc(s["worst_fall"]), border=True, help=f"Same stocks, all held: {pc(s['list_worst_fall'])}. Nifty 500: {pc(s['market_worst_fall'])}")
    boxes[2].metric("Trades that made money", look.DASH if s["win_rate"] is None else f"{look.number(s['win_rate'], 0)}%", border=True, help=f"{s['wins']} of {s['trades']} trades")
    boxes[3].metric("Average holding time", look.DASH if s["avg_days"] is None else f"{look.number(s['avg_days'], 0)} days", border=True)
    curve = pd.DataFrame(test["curve"])
    with st.container(border=True):
        st.markdown("**Growth of ₹100**")
        line_chart(pd.DataFrame({"Day": pd.to_datetime(curve["date"]), "Our rule": curve["rule"], "Same stocks, all held": curve["list"], "Nifty 500": curve["market"]}), {"Our rule": GOLD, "Same stocks, all held": BLUE, "Nifty 500": GREY}, 300, zero=True)
    with st.container(border=True):
        st.markdown("**Fall from the highest point (%)**")
        line_chart(pd.DataFrame({"Day": pd.to_datetime(curve["date"]), "Our rule": curve["rule_fall"], "Nifty 500": curve["market_fall"]}), {"Our rule": GOLD, "Nifty 500": GREY}, 200)
    signed = lambda x: f'<td class="n {"up" if x >= 0 else "dn"}">{"+" if x >= 0 else "−"}{abs(x):.0f}%</td>'
    rows = "".join(f'<tr><td>{y["year"]}</td>{signed(y["rule"])}{signed(y["list"])}{signed(y["market"])}</tr>' for y in test["years"])
    html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:8px">Year by year</div><table><tr><th>Year</th><th>Our rule</th><th>Same stocks</th><th>Nifty 500</th></tr>{rows}</table></div>')
    with st.expander("Latest trades"):
        st.dataframe(pd.DataFrame([{"Company": look.company(t.get("name", t["symbol"])), "Bought": day(t["bought"]), "Sold": day(t["sold"]), "Days held": t["days"], "Result %": t["return_pct"]} for t in test["trades"]]),
                     hide_index=True, width="stretch", column_config={"Result %": st.column_config.NumberColumn(format="%+.1f")})


DATA = results()
STOCKS = DATA["stocks"]
SMALLER = any(not s.get("nifty500", True) for s in STOCKS)  # results made before every NSE stock was added have only the Nifty 500
PAGES = {"market": st.Page(market, title="Market", icon=":material/dashboard:", default=True), "stocks": st.Page(listing, title="All stocks", icon=":material/list:", url_path="stocks"),
         "screener": st.Page(screen, title="Screener", icon=":material/filter_alt:", url_path="screener"),
         "stock": st.Page(stock, title="One stock", icon=":material/query_stats:", url_path="stock"),
         "backtest": st.Page(backtest, title="Backtest", icon=":material/history:", url_path="backtest")}
page = st.navigation(list(PAGES.values()), position="top")

title, leave = st.columns([5, 1], vertical_alignment="center")
with title:
    html(f'<div class="n" style="font-size:26px;line-height:1.2">Stock Analyser</div><div class="l">Closing prices from {day(DATA["date"])}. This page has no prices from during the day.</div>')
if leave.button("Lock", icon=":material/lock:", width="stretch"):
    st.session_state.clear()
    st.rerun()
if (datetime.now(IST).date() - date.fromisoformat(DATA["date"])).days > 5:
    st.warning(f"These results are from {day(DATA['date'])}. The computer that updates them may be switched off.")
page.run()
st.caption("Indications come from fixed rules and free data. They can be wrong and are not investment advice. Please keep this page and its password private.")
