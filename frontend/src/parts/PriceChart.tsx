import { CandlestickSeries, createChart, HistogramSeries, LineSeries, LineStyle, type Time, type UTCTimestamp } from 'lightweight-charts'
import { useEffect, useRef } from 'react'
import type { Bar, DayBar } from '../api'
import { useTheme } from './Layout'

const INDIA = 5.5 * 3600 // the chart library shows times as UTC, so Indian time is added
const isDay = (b: Bar | DayBar): b is DayBar => 'day' in b
const when = (b: Bar | DayBar): Time => (isDay(b) ? (b.time ? ((b.time + INDIA) as UTCTimestamp) : b.day) : b.date)

/** Candles with volume, drawn with TradingView's free chart library. Daily bars also have the two averages, and prices
 *  within the day have a line at the close of the day before. */
export function PriceChart({ bars, before }: { bars: Bar[] | DayBar[]; before?: number | null }) {
  const box = useRef<HTMLDivElement>(null)
  const { theme } = useTheme()
  useEffect(() => {
    if (!box.current || !bars.length) return
    const css = getComputedStyle(document.documentElement), color = (n: string) => css.getPropertyValue(n).trim()
    const inside = isDay(bars[0]) && !!bars[0].time
    const digits = (p: number) => (inside || p < 100 ? 2 : 0)
    const chart = createChart(box.current, {
      autoSize: true,
      layout: { background: { color: 'transparent' }, textColor: color('--ink2'), fontFamily: '"Segoe UI", system-ui, sans-serif', fontSize: 12.5 },
      grid: { vertLines: { visible: false }, horzLines: { color: color('--grid') } },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.06, bottom: 0.24 } }, timeScale: { borderColor: color('--grid'), fixLeftEdge: true, fixRightEdge: true, timeVisible: inside, secondsVisible: false },
      localization: { priceFormatter: (p: number) => p.toLocaleString('en-IN', { minimumFractionDigits: inside ? 2 : 0, maximumFractionDigits: digits(p) }) },
    })
    const volume = chart.addSeries(HistogramSeries, { priceScaleId: 'volume', color: color('--vol'), priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
    chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } })
    volume.setData(bars.map((b) => ({ time: when(b), value: b.volume ?? 0 })))
    const candles = chart.addSeries(CandlestickSeries, { upColor: color('--upf'), downColor: color('--dnf'), wickUpColor: color('--upf'), wickDownColor: color('--dnf'), borderVisible: false, priceLineVisible: false,
      // keep the close of the day before in view, so it is clear if the share is up or down
      autoscaleInfoProvider: (base: () => { priceRange: { minValue: number; maxValue: number } | null } | null) => { const r = base(); return before && r?.priceRange ? { ...r, priceRange: { minValue: Math.min(r.priceRange.minValue, before), maxValue: Math.max(r.priceRange.maxValue, before) } } : r } })
    candles.setData(bars.map((b) => ({ time: when(b), open: b.open, high: b.high, low: b.low, close: b.close })))
    if (before) candles.createPriceLine({ price: before, color: color('--ink2'), lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: '' })
    if (!isDay(bars[0])) for (const [key, name] of [['sma50', '--m'], ['sma200', '--q']] as const) {
      const line = chart.addSeries(LineSeries, { color: color(name), lineWidth: 2, priceLineVisible: false, crosshairMarkerRadius: 4 })
      line.setData((bars as Bar[]).filter((b) => b[key] !== null).map((b) => ({ time: b.date, value: b[key]! })))
    }
    chart.timeScale().fitContent()
    return () => chart.remove()
  }, [bars, before, theme])
  return <div ref={box} style={{ height: 430 }} />
}
