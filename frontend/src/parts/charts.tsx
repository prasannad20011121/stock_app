import { type PointerEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { day, month, signed } from '../format'

/** Width of the space a chart has, so it can redraw to fit. */
export function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setWidth(e.contentRect.width))
    if (ref.current) watch.observe(ref.current)
    return () => watch.disconnect()
  }, [])
  return [ref, width] as const
}
const path = (points: [number, number][]) => points.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join('')

function useHover(count: number, left: number, right: number) {
  const [at, setAt] = useState<number | null>(null)
  return {
    at: at !== null && at < count ? at : null,
    events: {
      onPointerMove: (e: PointerEvent<SVGSVGElement>) => {
        const x = e.clientX - e.currentTarget.getBoundingClientRect().left
        setAt(Math.max(0, Math.min(count - 1, Math.round(((x - left) / (right - left)) * (count - 1)))))
      },
      onPointerLeave: () => setAt(null),
    },
  }
}
const Tip = ({ x, width, children }: { x: number; width: number; children: ReactNode }) => (
  <div className="tip" style={x > width / 2 ? { right: width - x + 12, top: 8 } : { left: x + 12, top: 8 }}>{children}</div>
)

export function Spark({ values, up, width = 130, height = 40 }: { values: number[] | null; up: boolean; width?: number | '100%'; height?: number }) {
  const [ref, measured] = useWidth()
  if (!values || values.length < 2) return <span className="lab">–</span>
  const w = width === '100%' ? measured : width
  const lo = Math.min(...values), span = Math.max(...values) - lo || 1
  const points = values.map((v, i): [number, number] => [2 + (i / (values.length - 1)) * (w - 8), 4 + (1 - (v - lo) / span) * (height - 8)])
  const color = up ? 'var(--upf)' : 'var(--dnf)', [ex, ey] = points[points.length - 1]
  return (
    <div ref={ref} style={{ width, height }}>
      {w > 0 && <svg width={w} height={height} aria-hidden>
        <path d={`${path(points)}L${ex} ${height}L2 ${height}Z`} fill={color} opacity=".12" />
        <path d={path(points)} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" /><circle cx={ex} cy={ey} r="3.5" fill={color} />
      </svg>}
    </div>
  )
}

export function MarketLine({ line, height = 150 }: { line: { date: string; close: number }[]; height?: number }) {
  const [ref, w] = useWidth(), id = useId()
  const right = w - 14, hover = useHover(line.length, 0, right)
  const values = line.map((p) => p.close), lo = Math.min(...values) * 0.997, hi = Math.max(...values) * 1.003
  const x = (i: number) => (i / (line.length - 1)) * right, y = (v: number) => 6 + ((hi - v) / (hi - lo)) * (height - 30)
  const points = line.map((p, i): [number, number] => [x(i), y(p.close)]), last = line.length - 1
  const months = line.flatMap((p, i) => (i && p.date.slice(0, 7) !== line[i - 1].date.slice(0, 7) ? [i] : []))
  return (
    <div className="chart" ref={ref} style={{ height }}>
      {w > 0 && <svg width={w} height={height} {...hover.events} role="img" aria-label="Nifty 50 over the last three months">
        <defs><linearGradient id={id} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--v)" stopOpacity=".3" /><stop offset="1" stopColor="var(--v)" stopOpacity="0" /></linearGradient></defs>
        <path d={`${path(points)}L${x(last)} ${height - 24}L0 ${height - 24}Z`} fill={`url(#${id})`} />
        <path d={path(points)} fill="none" stroke="var(--v)" strokeWidth="2.5" strokeLinejoin="round" />
        <line x1="0" x2={right} y1={height - 24} y2={height - 24} stroke="var(--grid)" />
        {months.map((i) => <text key={i} x={x(i)} y={height - 6}>{month(line[i].date).slice(0, 3)}</text>)}
        {hover.at !== null && <line x1={x(hover.at)} x2={x(hover.at)} y1="0" y2={height - 24} stroke="var(--ink2)" />}
        <circle cx={x(hover.at ?? last)} cy={y(values[hover.at ?? last])} r="5" fill="var(--v)" stroke="var(--card)" strokeWidth="2" />
      </svg>}
      {hover.at !== null && <Tip x={x(hover.at)} width={w}><b className="num">{line[hover.at].close.toLocaleString('en-IN')}</b><div className="lab">{day(line[hover.at].date)}</div></Tip>}
    </div>
  )
}

/** Columns that also handle losses, which hang below the line. */
export function Columns({ values, labels, color, format, height = 124 }: { values: (number | null)[]; labels: string[]; color: string; format: (v: number) => string; height?: number }) {
  const [ref, w] = useWidth()
  const real = values.filter((v): v is number => v !== null), top = Math.max(0, ...real), low = Math.min(0, ...real)
  const inner = height - 24, padTop = 22, padLow = low < 0 ? 20 : 0, y = (v: number) => padTop + ((top - v) / (top - low || 1)) * (inner - padTop - padLow)
  const each = w / values.length, wide = Math.min(24, each * 0.6)
  return (
    <div ref={ref} style={{ height }}>
      {w > 0 && <svg width={w} height={height} role="img" aria-label={values.map((v, i) => `${labels[i]}: ${v === null ? 'no data' : format(v)}`).join(', ')}>
        {values.map((v, i) => {
          const c = i * each + each / 2, left = c - wide / 2, zero = y(0)
          if (v === null) return <text key={i} x={c} y={zero - 6} textAnchor="middle">–</text>
          const h = Math.abs(y(v) - zero), r = Math.min(5, h, wide / 2), dir = v >= 0 ? -1 : 1
          return <g key={i}>
            <path d={`M${left} ${zero}V${zero + dir * (h - r)}q0 ${dir * r} ${r} ${dir * r}h${wide - 2 * r}q${r} 0 ${r} ${-dir * r}V${zero}Z`} fill={v < 0 ? 'var(--dnf)' : color} />
            <text className="v" x={c} y={v >= 0 ? zero - h - 7 : zero + h + 16} textAnchor="middle" style={{ fontSize: each < 58 ? 12 : 14 }}>{format(v)}</text>
          </g>
        })}
        <line x1="0" x2={w} y1={y(0)} y2={y(0)} stroke="var(--grid)" />
        {labels.map((l, i) => <text key={l} x={i * each + each / 2} y={height - 5} textAnchor="middle" style={{ fontSize: each < 58 ? 11.5 : 13 }}>{l}</text>)}
      </svg>}
    </div>
  )
}

function ticks(lo: number, hi: number) {
  const rough = (hi - lo) / 4, unit = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 2.5, 5, 10].map((m) => m * unit).find((s) => s >= rough)!
  const out = []
  for (let t = Math.ceil(lo / step) * step; t <= hi + 1e-9; t += step) out.push(Math.round(t * 100) / 100)
  return out
}

export interface Line { name: string; end: string; color: string; values: number[] }

/** Lines over time on one scale. The first line is the main one, and is drawn on top. */
export function Lines({ dates, lines, height, format, base }: { dates: string[]; lines: Line[]; height: number; format: (v: number) => string; base: 'zero' | 'top' | 'fit' }) {
  const [ref, w] = useWidth()
  const all = lines.flatMap((l) => l.values), most = Math.max(...all), least = Math.min(...all), room = Math.max((most - least) * 0.12, Math.abs(most) * 0.01, 1)
  const lo = base === 'zero' ? 0 : base === 'fit' ? least - room : least * 1.06, hi = base === 'zero' ? most * 1.04 : base === 'fit' ? most + room : 0, marks = ticks(lo, hi)
  const narrow = w < 560, left = Math.max(58, 16 + 8.2 * Math.max(...marks.map((t) => format(t).length), 0)), right = w - (narrow ? 12 : 178), low = 26, hover = useHover(dates.length, left, right), last = dates.length - 1
  const x = (i: number) => left + (i / last) * (right - left), y = (v: number) => 10 + ((hi - v) / (hi - lo || 1)) * (height - low - 10)
  const trace = (l: Line) => path(l.values.map((v, i) => [x(i), y(v)])), back = [...lines].reverse(), main = lines[0]
  const labels = lines.map((l) => ({ l, y: y(l.values[last]) })).sort((a, b) => a.y - b.y)
  labels.forEach((n, i) => { if (i) n.y = Math.max(n.y, labels[i - 1].y + 19) })
  const over = labels.length ? Math.max(0, labels[labels.length - 1].y - (height - low - 4)) : 0
  const years = dates.flatMap((d, i) => (i && d.slice(0, 4) !== dates[i - 1].slice(0, 4) ? [i] : [])), every = Math.max(1, Math.ceil(years.length / Math.max(1, (right - left) / 90)))
  const at = hover.at ?? last
  return (
    <div className="chart" ref={ref} style={{ height }}>
      {w > 0 && <svg width={w} height={height} {...hover.events} role="img" aria-label={lines.map((l) => `${l.name} ends at ${format(l.values[last])}`).join(', ')}>
        {marks.map((t) => <g key={t}><line x1={left} x2={right} y1={y(t)} y2={y(t)} stroke="var(--grid)" /><text x={left - 9} y={y(t) + 5} textAnchor="end">{format(t)}</text></g>)}
        {base !== 'fit' && <path d={`${trace(main)}L${x(last)} ${y(0)}L${x(0)} ${y(0)}Z`} fill={main.color} opacity=".1" />}
        {back.map((l) => <path key={l.name} d={trace(l)} fill="none" stroke={l.color} strokeWidth={l === main ? 2.6 : 2} strokeLinejoin="round" />)}
        {years.filter((_, i) => i % every === 0).map((i) => <text key={i} x={x(i)} y={height - 5}>{dates[i].slice(0, 4)}</text>)}
        {!years.length && <><text x={left} y={height - 5}>{day(dates[0], false)}</text><text x={right} y={height - 5} textAnchor="end">{day(dates[last], false)}</text></>}
        {hover.at !== null && <line x1={x(at)} x2={x(at)} y1="8" y2={height - low} stroke="var(--ink2)" />}
        {back.map((l) => <circle key={l.name} cx={x(at)} cy={y(l.values[at])} r="5" fill={l.color} stroke="var(--card)" strokeWidth="2" />)}
        {!narrow && labels.map((n) => <text key={n.l.name} className="v" x={right + 13} y={n.y - over + 5}>{n.l.end}</text>)}
      </svg>}
      {hover.at !== null && <Tip x={x(at)} width={w}><div className="lab">{day(dates[at])}</div>{lines.map((l) => <div key={l.name}>{l.name} <b className="num">{format(l.values[at])}</b></div>)}</Tip>}
    </div>
  )
}

export const shade = (v: number, full: number) => ({
  background: `color-mix(in srgb, ${v >= 0 ? 'var(--upf)' : 'var(--dnf)'} ${Math.round(12 + Math.min(1, Math.abs(v) / full) * 46)}%, var(--card))`,
})
export const Boxes = ({ items }: { items: { name: string; change_pct: number; count: number }[] }) => {
  const full = Math.max(...items.map((i) => Math.abs(i.change_pct)), 0.5)
  return <div className="boxes">{items.map((i) => <div key={i.name} style={{ flex: `${i.count + 14} 1 0`, ...shade(i.change_pct, full) }} title={`${i.count} companies`}><div className="trim" style={{ fontSize: 13.5 }}>{i.name}</div><div className="num">{signed(i.change_pct)}</div></div>)}</div>
}
