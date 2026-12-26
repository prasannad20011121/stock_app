import { CandlestickSeries, createChart, HistogramSeries, LineSeries } from 'lightweight-charts'
import { useEffect, useRef } from 'react'
import type { Bar } from '../api'
import { useTheme } from './Layout'

/** Daily candles with volume and the two averages, drawn with TradingView's free chart library. */
export function PriceChart({ bars }: { bars: Bar[] }) {
  const box = useRef<HTMLDivElement>(null)
  const { theme } = useTheme()
  useEffect(() => {
    if (!box.current || !bars.length) return
    const css = getComputedStyle(document.documentElement), color = (n: string) => css.getPropertyValue(n).trim()
    const chart = createChart(box.current, {
      autoSize: true,
      layout: { background: { color: 'transparent' }, textColor: color('--ink2'), fontFamily: '"Segoe UI", system-ui, sans-serif', fontSize: 12.5 },
      grid: { vertLines: { visible: false }, horzLines: { color: color('--grid') } },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.06, bottom: 0.24 } }, timeScale: { borderColor: color('--grid'), fixLeftEdge: true, fixRightEdge: true },
      localization: { priceFormatter: (p: number) => p.toLocaleString('en-IN', { maximumFractionDigits: p < 100 ? 2 : 0 }) },
    })
    const volume = chart.addSeries(HistogramSeries, { priceScaleId: 'volume', color: color('--vol'), priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
    chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } })
    volume.setData(bars.map((b) => ({ time: b.date, value: b.volume ?? 0 })))
    const candles = chart.addSeries(CandlestickSeries, { upColor: color('--upf'), downColor: color('--dnf'), wickUpColor: color('--upf'), wickDownColor: color('--dnf'), borderVisible: false, priceLineVisible: false })
    candles.setData(bars.map((b) => ({ time: b.date, open: b.open, high: b.high, low: b.low, close: b.close })))
    for (const [key, name] of [['sma50', '--m'], ['sma200', '--q']] as const) {
      const line = chart.addSeries(LineSeries, { color: color(name), lineWidth: 2, priceLineVisible: false, crosshairMarkerRadius: 4 })
      line.setData(bars.filter((b) => b[key] !== null).map((b) => ({ time: b.date, value: b[key]! })))
    }
    chart.timeScale().fitContent()
    return () => chart.remove()
  }, [bars, theme])
  return <div ref={box} style={{ height: 430 }} />
}
