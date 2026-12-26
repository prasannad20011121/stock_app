"""Small online page for Stock Analyser: shows the scores and reasons that your own computer worked out.

It only reads one encrypted file. It has no live prices and no alerts, and it cannot change anything.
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
from sealed import BadFile, WrongPassword, unlock

DATA_URL = os.getenv("DATA_URL") or "https://raw.githubusercontent.com/prasannad20011121/stock_app/streamlit-data/latest.bin"
IST = timezone(timedelta(hours=5, minutes=30))
NO_DATA = "Not enough data"

st.set_page_config(page_title="Stock Analyser", page_icon="📈", layout="wide")


@st.cache_data(ttl=600, show_spinner="Getting the latest results…")
def download(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "StockAnalyser-online"})
    if token := os.getenv("GITHUB_TOKEN"):  # only needed if the repository is made private
        request.add_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=20) as reply:
        return reply.read(20_000_000)


@st.cache_data(ttl=3600, max_entries=3, show_spinner="Opening the results…")
def read(blob: bytes, password: str) -> dict:
    return unlock(blob, password)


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
    first, second = st.columns([1.6, 1])
    with first:
        nifty, wide = DATA["markets"][0], DATA["markets"][-1]
        up = sum((s["change"] or 0) > 0 for s in STOCKS)
        down = sum((s["change"] or 0) < 0 for s in STOCKS)
        html(f'<div class="c hero"><div class="r"><div><div class="l">{nifty["name"]}</div><div class="n" style="font-size:42px;line-height:1.1">{look.number(nifty["value"])}</div>{look.change(nifty["change"])} <span class="l">on {day(DATA["date"], False)}</span></div>'
             f'<div style="text-align:right"><div class="l">{wide["name"]}</div><div class="n" style="font-size:20px">{look.number(wide["value"])}</div>{look.change(wide["change"])}</div></div>'
             f'<div style="margin:12px 0">{look.spark([p[1] for p in nifty["line"]], 700, 110)}</div><div class="l">The line shows the last three months. On {day(DATA["date"], False)}, <b class="n up">{up}</b> stocks rose and <b class="n dn">{down}</b> fell.</div></div>')
    with second:
        count = {k: sum(s["indication"] == k for s in STOCKS) for k in look.COLORS}
        most = max(count.values()) or 1
        rows = "".join(f'<div style="display:grid;grid-template-columns:104px 1fr 38px;gap:12px;align-items:center;margin-bottom:13px"><span>{look.pill(k)}</span><div style="height:15px;border-radius:0 5px 5px 0;width:{100 * n / most:.1f}%;background:{look.COLORS[k]}"></div><span class="n" style="text-align:right;font-size:18px">{n}</span></div>' for k, n in count.items())
        html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:16px">Stocks by indication</div>{rows}<div class="l">{sum(count.values())} of {len(STOCKS)} stocks have enough data.</div></div>')

    st.subheader("Top rated now")
    top = sorted((s for s in STOCKS if s["score"] is not None), key=lambda s: (DATA["levels"].index(s["indication"]), -s["score"]))[:4]
    for box, s in zip(st.columns(4), top):
        with box:
            html(f'<div class="c"><div class="r" style="align-items:flex-start"><div style="min-width:0"><b style="display:block;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{escape(look.company(s["name"]))}</b><div class="l">{escape(look.industry(s["industry"]))}</div><div style="margin-top:10px">{look.pill(s["indication"])}</div></div>{look.ring(s)}</div>'
                 f'<div style="margin:10px 0 6px">{look.spark(s["line"])}</div><div class="r"><span class="n" style="font-size:18px">{look.rupees(s["price"])}</span>{look.change(s["change"])}</div></div>')
            if st.button("See why", key="top" + s["symbol"], width="stretch"):
                go_to(s["symbol"])
    st.caption("In the ring: Quality is blue (outside), Valuation is green, Momentum is gold (inside). The number is the overall score out of 100.")

    changed = [s for s in STOCKS if s["was"] in look.COLORS and s["indication"] in look.COLORS and s["was"] != s["indication"]]
    st.subheader(f"Indication changed on {day(DATA['date'], False)}")
    if not changed:
        st.write("No stock changed its indication.")
    order = DATA["levels"].index
    changed.sort(key=lambda s: (-abs(order(s["was"]) - order(s["indication"])), order(s["indication"]), s["name"]))
    if changed:
        rows = "".join(f'<div class="r c" style="padding:11px 14px"><b style="font-weight:600;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{escape(look.company(s["name"]))}</b><span style="flex:none">{look.pill(s["was"])} <span class="l">to</span> {look.pill(s["indication"])}</span></div>' for s in changed)
        html(f'<div class="g" style="grid-template-columns:repeat(auto-fill,minmax(min(100%,390px),1fr));gap:10px">{rows}</div>')


def listing() -> None:
    a, b, c, d = st.columns([1.4, 1.6, 1.3, 0.8], vertical_alignment="bottom")
    text = a.text_input("Search", placeholder="Company or symbol").strip().lower()
    levels = b.multiselect("Indication", [*DATA["levels"], NO_DATA], placeholder="All")
    kinds = c.multiselect("Industry", sorted({look.industry(s["industry"]) for s in STOCKS}), placeholder="All")
    only50 = d.toggle("Nifty 50 only")
    found = [s for s in STOCKS if (not text or text in s["name"].lower() or text in s["symbol"].lower()) and (not levels or s["indication"] in levels)
             and (not kinds or look.industry(s["industry"]) in kinds) and (not only50 or s["nifty50"])]
    found.sort(key=lambda s: -(s["score"] if s["score"] is not None else -1))
    st.caption(f"{len(found)} stocks. Tick the box beside a stock to see its reasons. Click a heading to sort.")
    if not found:
        st.info("No stock matches. Clear one of the filters.")
        return
    table = pd.DataFrame([{"Company": look.company(s["name"]), "Indication": f'{look.MARKS.get(s["indication"], "")} {s["indication"]}'.strip(), "Score": s["score"], "Quality": s["quality"], "Valuation": s["valuation"], "Momentum": s["momentum"],
                           "Last 3 months": s["line"], "Price ₹": s["price"], "Change %": s["change"], "P/E": s["pe"], "ROE %": None if s["roe"] is None else s["roe"] * 100, "Industry": look.industry(s["industry"])} for s in found])
    bar = lambda color: st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f", color=color)
    chosen = st.dataframe(table, hide_index=True, height=620, on_select="rerun", selection_mode="single-row", key="table", column_config={
        "Company": st.column_config.TextColumn(pinned=True), "Score": st.column_config.NumberColumn(format="%.0f"), "Quality": bar(look.Q), "Valuation": bar(look.V), "Momentum": bar(look.M),
        "Last 3 months": st.column_config.LineChartColumn(), "Price ₹": st.column_config.NumberColumn(format="%.2f"), "Change %": st.column_config.NumberColumn(format="%+.2f"),
        "P/E": st.column_config.NumberColumn(format="%.1f"), "ROE %": st.column_config.NumberColumn(format="%.1f")})
    if chosen.selection.rows:
        go_to(found[chosen.selection.rows[0]]["symbol"])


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
    good, bad = st.columns(2)
    with good:
        html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:12px">Reasons for</div>{look.reasons(s["for"] or [], True)}</div>')
    with bad:
        html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:12px">Reasons against</div>{look.reasons(s["against"] or [], False)}</div>')
    left, right = st.columns([1.5, 1])
    with left, st.container(border=True):
        st.markdown("**Closing price, last 60 trading days**")
        if s["line"]:
            frame = pd.DataFrame({"Day": range(1 - len(s["line"]), 1), "Price": s["line"]})
            chart = alt.Chart(frame).mark_line(color="#ffb938", strokeWidth=2.4).encode(
                x=alt.X("Day:Q", title="Trading days before the latest close", axis=alt.Axis(grid=False)), y=alt.Y("Price:Q", title=None, scale=alt.Scale(zero=False), axis=alt.Axis(format=",.0f", tickCount=5)),
                tooltip=[alt.Tooltip("Day:Q", title="Trading day"), alt.Tooltip("Price:Q", format=",.2f")]).properties(height=270)
            st.altair_chart(chart, width="stretch")
    with right:
        rows = [("P/E", "Loss" if s["loss"] else look.number(s["pe"], 1), look.number(s["peer_pe"], 1)), ("P/B", look.number(s["pb"], 1), look.number(s["peer_pb"], 1)), ("ROE", look.percent(s["roe"]), look.percent(s["peer_roe"]))]
        if not s["lender"]:
            rows += [("ROCE", look.percent(s["roce"]), look.percent(s["peer_roce"])), ("Debt / equity", look.number(s["debt"]), look.number(s["peer_debt"]))]
        rows += [("RSI", look.number(s["rsi"], 0), ""), ("Market value", look.DASH if s["value"] is None else f"₹{look.number(s['value'] / 1e7, 0)} Cr", "")]
        body = "".join(f'<tr><td>{a}</td><td class="n">{b}</td><td class="l">{c}</td></tr>' for a, b, c in rows)
        note = f"Industry shows the middle company. Results up to {day(s['results'])}." if s["results"] else "No company results are available."
        html(f'<div class="c"><div class="n" style="font-size:17px;margin-bottom:8px">Key numbers</div><table><tr><th></th><th>Company</th><th>Industry</th></tr>{body}</table><div class="l" style="margin-top:8px">{note}{" These results are old." if s["old"] else ""}</div></div>')


DATA = results()
STOCKS = DATA["stocks"]
PAGES = {"market": st.Page(market, title="Market", icon=":material/dashboard:", default=True), "stocks": st.Page(listing, title="All stocks", icon=":material/list:", url_path="stocks"),
         "stock": st.Page(stock, title="One stock", icon=":material/query_stats:", url_path="stock")}
page = st.navigation(list(PAGES.values()), position="top")

title, leave = st.columns([5, 1], vertical_alignment="center")
with title:
    html(f'<div class="n" style="font-size:26px;line-height:1.2">Stock Analyser</div><div class="l">Closing prices from {day(DATA["date"])}. This page has no live prices.</div>')
if leave.button("Lock", icon=":material/lock:", width="stretch"):
    st.session_state.clear()
    st.rerun()
if (datetime.now(IST).date() - date.fromisoformat(DATA["date"])).days > 5:
    st.warning(f"These results are from {day(DATA['date'])}. The computer that updates them may be switched off.")
page.run()
st.caption("Indications come from fixed rules and free data. They can be wrong and are not investment advice. Please keep this page and its password private.")
