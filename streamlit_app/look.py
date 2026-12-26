"""Small pieces of HTML that give the page the same look as the main app. All text is escaped."""
import math
from base64 import b64encode
from html import escape

COLORS = {"Strong": "#1fae69", "Positive": "#5cc08f", "Neutral": "#7b9296", "Weak": "#e88a4f", "Avoid": "#e0504f"}
MARKS = {"Strong": "▲▲", "Positive": "▲", "Neutral": "■", "Weak": "▼", "Avoid": "▼▼"}
Q, V, M = "#338ced", "#00a888", "#d28e05"
DASH = "–"
SHORT = {"Information Technology": "IT", "Fast Moving Consumer Goods": "FMCG", "Automobile and Auto Components": "Automobile",
         "Oil Gas & Consumable Fuels": "Oil and gas", "Media Entertainment & Publication": "Media", "Telecommunication": "Telecom"}

CSS = """<style>
.sa{font-family:"Segoe UI",system-ui,sans-serif;color:#eef6f5;line-height:1.45}
.sa .n{font-family:Bahnschrift,"DIN Alternate","Segoe UI",sans-serif;font-variant-numeric:tabular-nums;font-weight:600}
.sa .c{background:#0f262d;border:1px solid rgba(214,240,238,.12);border-radius:14px;padding:18px 20px}
.sa .hero{background:linear-gradient(115deg,#0e5058 0%,#0f343c 46%,#0f262d 100%)}
.sa .l{color:#9bb4b6;font-size:14px}.sa .up{color:#3ddc8e}.sa .dn{color:#ff7d7d}
.sa .p{display:inline-block;border-radius:8px;padding:3px 11px;font-weight:600;font-size:14px;white-space:nowrap}
.sa .g{display:grid;gap:16px}.sa .r{display:flex;align-items:center;justify-content:space-between;gap:10px}
.sa .w{display:grid;grid-template-columns:22px 1fr;gap:10px;margin-bottom:10px}
.sa .w i{width:22px;height:22px;border-radius:7px;display:grid;place-items:center;font-style:normal;font-size:10px;color:#fff}
.sa table{width:100%;border-collapse:collapse}.sa td,.sa th{padding:8px 6px;border-bottom:1px solid rgba(214,240,238,.1);text-align:right;font-weight:400}
.sa td:first-child,.sa th:first-child{text-align:left;padding-left:0}.sa th{color:#9bb4b6;font-size:13px}.sa tr:last-child td{border-bottom:0}
[data-testid^="stBaseButton-primary"],[data-testid^="stBaseButton-primary"] *{color:#241800!important;font-weight:600}
.block-container{padding-top:4.5rem}
</style>"""


def wrap(inner: str) -> str:
    return f'{CSS}<div class="sa">{inner}</div>'


def company(name: str) -> str:
    for end in (" Ltd.", " Ltd", " Limited"):
        name = name.removesuffix(end)
    return name


def industry(name: str) -> str:
    return SHORT.get(name, name)


def number(x, digits=2) -> str:
    """Indian commas: 12,34,567.80"""
    if x is None:
        return DASH
    size = math.floor(abs(x) + 0.5) if digits == 0 else abs(x)  # 84.5 is 85, as in the main app
    whole, _, part = f"{size:.{digits}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ("−" if x < 0 and float(whole + "." + (part or "0")) else "") + ",".join(groups + [tail]) + (f".{part}" if part else "")


def rupees(x, digits=2) -> str:
    return DASH if x is None else "₹" + number(x, digits)


def percent(x, digits=1) -> str:
    return DASH if x is None else number(x * 100, digits) + "%"


def change(x) -> str:
    if x is None:
        return f'<span class="l">{DASH}</span>'
    sign = "+" if x > 0 else "−" if x < 0 else ""
    return f'<span class="n {"up" if x > 0 else "dn" if x < 0 else "l"}">{sign}{abs(x):.2f}%</span>'


def pill(level: str | None) -> str:
    if level not in COLORS:
        return f'<span class="p" style="background:#17343c;color:#9bb4b6">{escape(level or DASH)}</span>'
    solid = {"Strong": "#0b7a45", "Avoid": "#b93035"}.get(level)
    style = f"background:{solid};color:#fff" if solid else f"background:{COLORS[level]}33;color:{COLORS[level] if level != 'Neutral' else '#b9cbce'}"
    return f'<span class="p" style="{style}"><span style="font-size:9px;letter-spacing:-1px;margin-right:6px">{MARKS[level]}</span>{level}</span>'


def picture(svg: str, about: str, style: str) -> str:
    """Streamlit removes drawings from HTML, but it keeps images, so each drawing is sent as an image."""
    return f'<img alt="{escape(about)}" style="{style}" src="data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}">'


def _arc(c, r, value, width, color) -> str:
    around = 2 * math.pi * r
    base = f'<circle cx="{c}" cy="{c}" r="{r:.1f}" fill="none" stroke-width="{width}"'
    line = f'{base} stroke="{color}" stroke-linecap="{"butt" if value > 95 else "round"}" stroke-dasharray="{around * min(100, value) / 100:.1f} {around:.1f}" transform="rotate(-90 {c} {c})"/>' if value > 0 else ""
    return f'{base} stroke="#21424a"/>{line}'


def ring(s: dict, size=92, width=6.5, font=23) -> str:
    """Quality outside, Valuation in the middle, Momentum inside, overall score in the centre."""
    c, gap, r = size / 2, width + max(2, width * 0.42), size / 2 - width / 2 - 1
    arcs = "".join(_arc(c, r - i * gap, s[k] or 0, width, color) for i, (k, color) in enumerate((("quality", Q), ("valuation", V), ("momentum", M))))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">{arcs}'
            f'<text x="{c}" y="{c + font * 0.35:.1f}" text-anchor="middle" fill="#eef6f5" font-size="{font}" font-weight="600" font-family="Bahnschrift,Segoe UI,sans-serif">{number(s["score"], 0)}</text></svg>')
    about = f'Overall score {number(s["score"], 0)}, quality {number(s["quality"], 0)}, valuation {number(s["valuation"], 0)}, momentum {number(s["momentum"], 0)}'
    return picture(svg, about, f"flex:none;width:{size}px;height:{size}px")


def spark(values, width=220, height=48) -> str:
    if not values or len(values) < 2:
        return ""
    low, span = min(values), (max(values) - min(values)) or 1
    color = "#1fae69" if values[-1] >= values[0] else "#e0504f"
    points = " ".join(f"{2 + i / (len(values) - 1) * (width - 8):.1f},{4 + (1 - (v - low) / span) * (height - 8):.1f}" for i, v in enumerate(values))
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" preserveAspectRatio="none"><polyline points="{points}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/></svg>'
    return picture(svg, "Price line, " + ("up" if values[-1] >= values[0] else "down") + " over the period", f"display:block;width:100%;height:{height}px")


def scale(score) -> str:
    """The bar from Avoid to Strong, with a marker at the score."""
    parts = (("Avoid", 25), ("Weak", 15), ("Neutral", 15), ("Positive", 15), ("Strong", 30))
    bar = "".join(f'<div style="flex:{w};height:9px;background:{COLORS[k]}"></div>' for k, w in parts)
    names = "".join(f'<div style="flex:{w};text-align:center">{k}</div>' for k, w in parts)
    return (f'<div style="position:relative;margin-top:18px"><div style="display:flex;gap:3px">{bar}</div>'
            f'<div style="position:absolute;top:-8px;left:calc({score:.1f}% - 2px);width:4px;height:25px;border-radius:2px;background:#eef6f5"></div></div>'
            f'<div class="l" style="display:flex;gap:3px;margin-top:9px;font-size:12px">{names}</div>')


def reasons(items: list[str], good: bool) -> str:
    if not items:
        return f'<div class="l">Nothing stands out {"in its favour" if good else "against it"} right now.</div>'
    color, mark = ("#1fae69", "▲") if good else ("#e0504f", "▼")
    return "".join(f'<div class="w"><i style="background:{color}">{mark}</i><span>{escape(t)}</span></div>' for t in items)
