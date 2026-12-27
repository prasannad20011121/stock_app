import { AreaSeries, CandlestickSeries, createChart, HistogramSeries, type IChartApi, type IPrimitivePaneRenderer, type ISeriesApi, type ISeriesPrimitive, LineSeries, LineStyle, type SeriesAttachedParameter, type Time, type UTCTimestamp } from 'lightweight-charts'
import { type PointerEvent, type ReactNode, useEffect, useRef } from 'react'
import type { Bar, DayBar } from '../api'
import { useTheme } from './Layout'

const INDIA = 5.5 * 3600 // the chart library shows times as UTC, so Indian time is added
type Canvas = Parameters<IPrimitivePaneRenderer['draw']>[0]
const isDay = (b: Bar | DayBar): b is DayBar => 'day' in b
const when = (b: Bar | DayBar): Time => (isDay(b) ? (b.time ? ((b.time + INDIA) as UTCTimestamp) : b.day) : b.date)

export type ChartKind = 'line' | 'trading'
/** How much the price moved over the bars shown, in %. A single day starts at the close of the day before. */
export const moved = (bars: Bar[] | DayBar[], before?: number | null) => {
  const first = before ?? (isDay(bars[0]) ? bars[0].open : bars[0].close)
  return (bars[bars.length - 1].close / first - 1) * 100
}

/** The part between two chosen points: a band with a line and a dot at each end. The chart draws it, so it follows zooming. */
class Band implements ISeriesPrimitive<Time> {
  private on: SeriesAttachedParameter<Time> | null = null
  ends: [Time, number][] = []
  color = ''
  rim = ''
  attached(p: SeriesAttachedParameter<Time>) { this.on = p }
  detached() { this.on = null }
  show(ends: [Time, number][], color: string, rim: string) { Object.assign(this, { ends, color, rim }); this.on?.requestUpdate() }
  paneViews() {
    return [{ zOrder: () => 'top' as const, renderer: () => ({ draw: (target: Canvas) => target.useBitmapCoordinateSpace(({ context: c, bitmapSize, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
      const at = this.ends.map(([time, price]) => [this.on?.chart.timeScale().timeToCoordinate(time), this.on?.series.priceToCoordinate(price)] as const)
      if (at.length < 2 || at.some(([x, y]) => typeof x !== 'number' || typeof y !== 'number')) return
      const [[x1, y1], [x2, y2]] = at as unknown as [[number, number], [number, number]]
      c.fillStyle = this.color + '16'
      c.fillRect(x1 * h, 0, (x2 - x1) * h, bitmapSize.height)
      c.fillStyle = this.color
      for (const x of [x1, x2]) c.fillRect(Math.round(x * h - h), 0, Math.round(2 * h), bitmapSize.height)
      for (const [x, y] of [[x1, y1], [x2, y2]]) for (const [size, fill] of [[8, this.rim], [5.5, this.color]] as const) { c.beginPath(); c.arc(x * h, y * v, size * h, 0, 2 * Math.PI); c.fillStyle = fill; c.fill() }
    }) }) }]
  }
}

interface Parts { chart: IChartApi; price: ISeriesApi<'Area'> | ISeriesApi<'Candlestick'>; rest: (ISeriesApi<'Line'> | ISeriesApi<'Histogram'>)[]; chosen?: ISeriesApi<'Area'>; band: Band }

/** Prices with volume, drawn with TradingView's free chart library: candles, or one line through the closing prices.
 *  Daily bars also have the two averages, and prices within the day have a line at the close of the day before.
 *  On the line, sliding from one point to another calls onCompare. 'compare' has the two bars to show, and the children
 *  are the label above them. */
export function PriceChart({ bars, before, kind, compare, onCompare, children }: { bars: Bar[] | DayBar[]; before?: number | null; kind: ChartKind; compare?: [number, number] | null; onCompare?: (from: number, to: number) => void; children?: ReactNode }) {
  const box = useRef<HTMLDivElement>(null), tag = useRef<HTMLDivElement>(null), parts = useRef<Parts | null>(null), place = useRef(() => {}), start = useRef<number | null>(null)
  const { theme } = useTheme(), line = kind === 'line', [from, to] = (line && compare) || [undefined, undefined]
  useEffect(() => {
    if (!box.current || !bars.length) return
    const css = getComputedStyle(document.documentElement), color = (n: string) => css.getPropertyValue(n).trim()
    const inside = isDay(bars[0]) && !!bars[0].time
    const digits = (p: number) => (inside || p < 100 ? 2 : 0)
    const chart = createChart(box.current, {
      autoSize: true,
      layout: { background: { color: 'transparent' }, textColor: color('--ink2'), fontFamily: '"Segoe UI", system-ui, sans-serif', fontSize: 12.5 },
      grid: { vertLines: { visible: false }, horzLines: { color: color('--grid') } },
      rightPriceScale: { borderVisible: false }, timeScale: { borderColor: color('--grid'), fixLeftEdge: true, fixRightEdge: true, timeVisible: inside, secondsVisible: false },
      localization: { priceFormatter: (p: number) => p.toLocaleString('en-IN', { minimumFractionDigits: inside ? 2 : 0, maximumFractionDigits: digits(p) }) },
      // a finger moving up or down scrolls the page. On the line, sliding sideways compares two points
      handleScroll: { vertTouchDrag: false, ...(line && { pressedMouseMove: false, horzTouchDrag: false }) },
    })
    const volume = chart.addSeries(HistogramSeries, { priceScaleId: 'volume', color: color('--vol'), priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
    chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } })
    volume.setData(bars.map((b) => ({ time: when(b), value: b.volume ?? 0 })))
    const common = { priceLineVisible: false,
      // keep the close of the day before in view, so it is clear if the share is up or down
      autoscaleInfoProvider: (base: () => { priceRange: { minValue: number; maxValue: number } | null } | null) => { const r = base(); return before && r?.priceRange ? { ...r, priceRange: { minValue: Math.min(r.priceRange.minValue, before), maxValue: Math.max(r.priceRange.maxValue, before) } } : r } }
    const price = line ? chart.addSeries(AreaSeries, common)
      : chart.addSeries(CandlestickSeries, { ...common, upColor: color('--upf'), downColor: color('--dnf'), wickUpColor: color('--upf'), wickDownColor: color('--dnf'), borderVisible: false })
    price.setData(bars.map((b) => (line ? { time: when(b), value: b.close } : { time: when(b), open: b.open, high: b.high, low: b.low, close: b.close })))
    if (before) price.createPriceLine({ price: before, color: color('--ink2'), lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: '' })
    const rest: Parts['rest'] = [volume]
    if (!isDay(bars[0])) for (const [key, name] of [['sma50', '--m'], ['sma200', '--q']] as const) {
      const average = chart.addSeries(LineSeries, { color: color(name), lineWidth: line ? 1 : 2, priceLineVisible: false, lastValueVisible: !line, crosshairMarkerRadius: 4 })
      average.setData((bars as Bar[]).filter((b) => b[key] !== null).map((b) => ({ time: b.date, value: b[key]! })))
      rest.push(average)
    }
    chart.timeScale().fitContent()
    chart.timeScale().subscribeVisibleLogicalRangeChange(() => place.current())
    chart.timeScale().subscribeSizeChange(() => place.current())
    parts.current = { chart, price, rest, band: new Band() }
    return () => { parts.current = null; chart.remove() }
  }, [bars, before, line, theme])

  useEffect(() => {
    const p = parts.current
    if (!p) return
    const css = getComputedStyle(document.documentElement), color = (n: string) => css.getPropertyValue(n).trim()
    const two = from !== undefined && to !== undefined && !!bars[from] && !!bars[to], tint = (up: boolean) => color(up ? '--upf' : '--dnf')
    // while comparing, everything but the chosen part steps back
    p.chart.priceScale('right').applyOptions({ scaleMargins: two ? { top: 0.27, bottom: 0.08 } : { top: 0.06, bottom: 0.24 } })
    p.rest.forEach((s) => s.applyOptions({ visible: !two }))
    if (line) {
      const all = tint(moved(bars, before) >= 0)
      p.price.applyOptions(two ? { lineColor: color('--ink2') + '99', topColor: 'transparent', bottomColor: 'transparent', lineWidth: 2, lastValueVisible: false } : { lineColor: all, topColor: all + '55', bottomColor: all + '00', lineWidth: 3, lastValueVisible: true })
    }
    if (!two) { if (p.chosen) { p.chart.removeSeries(p.chosen); p.chosen = undefined } place.current = () => {}; return }
    const a = bars[from], b = bars[to], own = tint(b.close >= a.close)
    if (!p.chosen) { p.chosen = p.chart.addSeries(AreaSeries, { priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, lineWidth: 4 }); p.band = new Band(); p.chosen.attachPrimitive(p.band) }
    p.chosen.applyOptions({ lineColor: own, topColor: own + '50', bottomColor: own + '08' })
    p.chosen.setData(bars.slice(from, to + 1).map((x) => ({ time: when(x), value: x.close })))
    p.band.show([[when(a), a.close], [when(b), b.close]], own, color('--card'))
    place.current = () => { // the label sits above the chosen part, but never outside the chart
      const scale = parts.current?.chart.timeScale(), x1 = scale?.timeToCoordinate(when(a)), x2 = scale?.timeToCoordinate(when(b)), half = (tag.current?.offsetWidth ?? 0) / 2
      if (tag.current && scale && typeof x1 === 'number' && typeof x2 === 'number') tag.current.style.left = Math.max(half, Math.min(scale.width() - half, (x1 + x2) / 2)) + 'px'
    }
    place.current()
    const later = requestAnimationFrame(() => place.current())
    return () => cancelAnimationFrame(later)
  }, [bars, before, line, theme, from, to])

  const bar = (e: PointerEvent) => {
    const scale = parts.current?.chart.timeScale(), x = e.clientX - box.current!.getBoundingClientRect().left, i = scale?.coordinateToLogical(x) ?? null
    return i === null || !scale ? null : { x, i: Math.max(0, Math.min(bars.length - 1, Math.round(i))), edge: scale.width() }
  }
  const sliding = line && onCompare ? {
    onPointerDown: (e: PointerEvent) => { const p = bar(e); start.current = e.isPrimary && e.button === 0 && p && p.x <= p.edge ? p.i : null },
    onPointerMove: (e: PointerEvent) => {
      if (start.current === null) return
      if (!e.isPrimary || !(e.buttons & 1)) { start.current = null; return } // a second finger, or the button was let go outside
      const p = bar(e)
      if (p && p.i !== start.current) onCompare(Math.min(start.current, p.i), Math.max(start.current, p.i))
    },
    onPointerUp: () => { start.current = null }, onPointerCancel: () => { start.current = null },
  } : {}
  return <div className={line && onCompare ? 'sliding' : ''} style={{ position: 'relative' }} {...sliding}><div ref={box} style={{ height: 430 }} />{from !== undefined && children && <div ref={tag} className="gain">{children}</div>}</div>
}
