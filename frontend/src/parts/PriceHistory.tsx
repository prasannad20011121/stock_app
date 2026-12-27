import { useEffect, useState } from 'react'
import { type Bar, type DayBar, useGet, type WithinDay } from '../api'
import { day, moment, num, rupees } from '../format'
import { type ChartKind, moved, PriceChart } from './PriceChart'
import { Card, Change, Icon } from './ui'

const KINDS = [['line', 'Line', 'line'], ['trading', 'Trading', 'candles']] as const
const SPANS = ['1D', '1W', '1M', '6M', '1Y', '5Y', '10Y'] as const
type Span = (typeof SPANS)[number]
const LONG: Record<Span, string> = { '1D': 'on this day', '1W': 'in 5 trading days', '1M': 'in 1 month', '6M': 'in 6 months', '1Y': 'in 1 year', '5Y': 'in 5 years', '10Y': 'in 10 years' }
const DAYS: Partial<Record<Span, number>> = { '1M': 31, '6M': 183, '1Y': 366, '5Y': 1827, '10Y': 3660 }

/** What a point on the chart is known by: its day, or its time in seconds for prices within the day. */
type Key = string | number
const keyOf = (b: Bar | DayBar): Key => ('day' in b ? b.time ?? b.day : b.date)
/** The last bar at or before a moment. For a weekend or a holiday, that is the last trading day before it. */
function find(bars: (Bar | DayBar)[], key: Key) {
  let i = bars.length - 1
  while (i > 0 && keyOf(bars[i]) > key) i--
  return i
}

/** Times are always shown as they are in India, wherever the browser is. */
const india = (time: number) => new Date((time + 5.5 * 3600) * 1000).toISOString()
const box = (k: Key, span: Span) => (typeof k === 'string' ? k : span === '1D' ? india(k).slice(11, 16) : india(k).slice(0, 16))
const unbox = (text: string, span: Span, today: string): Key => (span !== '1D' && span !== '1W' ? text : Date.parse(`${span === '1D' ? `${today}T${text}` : text}:00+05:30`) / 1000)
const hour = (time: number) => `${Number(india(time).slice(11, 13)) % 12 || 12}:${india(time).slice(14, 16)} ${Number(india(time).slice(11, 13)) < 12 ? 'am' : 'pm'}`

/** A date or time box. What is typed counts only when it is complete and on the chart. */
function When({ label, type, value, min, max, set }: { label: string; type: string; value: string; min: string; max: string; set: (v: string) => void }) {
  const [text, setText] = useState(value)
  useEffect(() => setText(value), [value])
  return <input className="fld num" type={type} aria-label={label} value={text} min={min} max={max} onBlur={() => setText(value)}
    onChange={(e) => { const v = e.target.value; setText(v); if (v && v >= min && v <= max) set(v) }} />
}

/** The price chart. 1D and 1W show prices within the day, and longer spans one bar for each day. On the line, two points
 *  can be compared by sliding from one to the other, or with the boxes below. */
export function PriceHistory({ base, open }: { base: string; open: boolean }) {
  const [span, setSpan] = useState<Span>('6M'), inside = span === '1D' || span === '1W'
  const days = useGet<Bar[]>(inside ? null : `${base}/prices?span=${span}`), hours = useGet<WithinDay>(inside ? `${base}/intraday?span=${span}` : null, open ? 60000 : undefined)
  const bars: Bar[] | DayBar[] | undefined = inside ? hours.data?.bars : days.data, minutes = inside ? hours.data?.minutes : null, before = span === '1D' ? hours.data?.before : null
  // the choice is remembered for the next stock
  const [kind, setKind] = useState<ChartKind>(() => (localStorage.getItem('chart') === 'line' ? 'line' : 'trading')), choose = (k: ChartKind) => { setKind(k); localStorage.setItem('chart', k) }
  const query = inside ? hours : days, waiting = query.isPlaceholderData, last = bars?.at(-1), line = kind === 'line'

  // two chosen points, kept while the same stock is open and both are on the chart
  const [picked, setPicked] = useState<{ base: string; from: Key; to: Key } | null>(null)
  const fits = line && picked && bars?.length && !waiting && picked.base === base && typeof picked.from === typeof keyOf(bars[0]) && picked.from >= keyOf(bars[0]) && picked.to <= keyOf(bars[bars.length - 1])
  const pair: [number, number] | null = fits ? [find(bars, picked.from), find(bars, picked.to)] : null
  const pick = (from: number, to: number) => setPicked({ base, from: keyOf(bars![Math.min(from, to)]), to: keyOf(bars![Math.max(from, to)]) })
  const a = pair && bars![pair[0]], b = pair && bars![pair[1]]

  const change = bars?.length ? moved(bars, before) : null, first = !inside && days.data?.length ? days.data[0].date : null
  // a company that was listed later has a shorter history than the button says
  const over = first && (Date.now() - Date.parse(first)) / 864e5 < DAYS[span]! - 20 ? `since ${day(first)}` : LONG[span]
  const key = (color: string, text: string, thin?: boolean) => <span><i className={thin ? 'ln' : ''} style={{ background: color }} />{text}</span>
  return (
    <Card title={<span className="row wrap" style={{ gap: 14 }}>Price chart<span className="seg" role="group" aria-label="Kind of chart">{KINDS.map(([k, name, icon]) => <button key={k} className={kind === k ? 'on' : ''} aria-pressed={kind === k} onClick={() => choose(k)}><Icon name={icon} size={17} />{name}</button>)}</span></span>}
      right={<span className="row wrap" style={{ gap: 6 }}>{SPANS.map((k) => <button key={k} className={`chip ${k === span ? 'on' : ''}`} aria-pressed={k === span} onClick={() => setSpan(k)}>{k}</button>)}</span>}>
      {query.error && !bars ? <div className="empty" style={{ minHeight: 430, alignContent: 'center' }}><span>{query.error.message}</span><button className="btn line" onClick={() => query.refetch()}>Try again</button></div>
        : !bars ? <div style={{ height: 430 }} aria-label="Loading" />
        : bars.length ? <div style={{ opacity: waiting ? 0.45 : 1 }}><PriceChart bars={bars} before={before} kind={kind} compare={pair} onCompare={waiting ? undefined : pick}>{a && b && <Gain a={a} b={b} label />}</PriceChart></div>
        : <div className="empty" style={{ minHeight: 430, alignContent: 'center' }}><span>{span === '1D' ? 'There are no prices within the day for this share. Choose 1W or longer.' : 'No price history is available for this stock.'}</span></div>}
      <div className="key" style={{ marginTop: 10 }}>{!pair && <>
        {!line ? <>{key('var(--upf)', minutes ? 'Went up' : 'Closed up')}{key('var(--dnf)', minutes ? 'Went down' : 'Closed down')}</>
          : change !== null && !waiting && <span><i className="ln" style={{ background: change >= 0 ? 'var(--upf)' : 'var(--dnf)' }} />Price, <Change value={change} digits={1} /> {over}</span>}
        {!inside && <>{key('var(--m)', '50-day average', true)}{key('var(--q)', '200-day average', true)}</>}</>}
        {before && <span><i className="dash" />Close of the day before, {rupees(before)}</span>}
        {inside && last && <span>{'time' in last && last.time ? `Each bar is ${minutes} minutes, up to ${moment(new Date(last.time * 1000).toISOString())}` : 'Each bar is one day, because there are no prices within the day for this share'}</span>}</div>
      {line && bars && bars.length > 1 && !waiting && <Compare bars={bars} span={span} pair={pair} pick={pick} clear={() => setPicked(null)} />}
    </Card>
  )
}

function Compare({ bars, span, pair, pick, clear }: { bars: (Bar | DayBar)[]; span: Span; pair: [number, number] | null; pick: (from: number, to: number) => void; clear: () => void }) {
  const last = bars.length - 1, ends = [keyOf(bars[0]), keyOf(bars[last])], daily = typeof ends[0] === 'string', real: Span = daily ? '6M' : span
  const type = daily ? 'date' : span === '1D' ? 'time' : 'datetime-local', today = 'day' in bars[last] ? bars[last].day : ''
  const [min, max] = ends.map((k) => box(k, real)), shown = pair?.map((i) => box(keyOf(bars[i]), real)) ?? ['', '']
  // a date stays in the box it was put in. If the other box is empty, or would be on the wrong side, it becomes the end of the chart
  const set = (which: 0 | 1) => (text: string) => {
    const i = find(bars, unbox(text, real, today))
    if (which) pick(pair && pair[0] < i ? pair[0] : 0, i)
    else pick(i, pair && pair[1] > i ? pair[1] : last)
  }
  const point = daily ? 'day' : 'time'
  return <div className="compare">
    <span className="lab">Compare</span><When label={`First ${point}`} type={type} value={shown[0]} min={min} max={max} set={set(0)} /><span className="lab">to</span><When label={`Second ${point}`} type={type} value={shown[1]} min={min} max={max} set={set(1)} />
    {pair ? <><Gain a={bars[pair[0]]} b={bars[pair[1]]} />{daily && <span className="lab">{pair[1] - pair[0]} trading {pair[1] - pair[0] === 1 ? 'day' : 'days'}</span>}<button className="link" style={{ marginLeft: 'auto' }} onClick={clear}><Icon name="close" size={13} /> Clear</button></>
      : <span className="lab">or slide on the chart from one {point} to another</span>}
  </div>
}

/** The gain or loss between two closing prices, in rupees and percent. */
function Gain({ a, b, label }: { a: Bar | DayBar; b: Bar | DayBar; label?: boolean }) {
  const rise = b.close - a.close, percent = (b.close / a.close - 1) * 100, sign = rise > 0 ? '+' : rise < 0 ? '−' : '', tone = rise > 0 ? 'up' : rise < 0 ? 'down' : ''
  const text = <>{sign}₹{num(Math.abs(rise))}<i aria-hidden>|</i>{sign}{Math.abs(percent).toFixed(Math.abs(percent) < 1 ? 2 : 1)}%</>
  if (!label) return <span className={`num b result ${tone}`} role="status">{rise > 0 ? 'Gain ' : rise < 0 ? 'Loss ' : 'No change '}{text}</span>
  const from = keyOf(a), to = keyOf(b), year = typeof from === 'string' && typeof to === 'string' && (from.slice(0, 4) !== to.slice(0, 4) || Number(to.slice(0, 4)) < new Date().getFullYear())
  const same = typeof from === 'number' && typeof to === 'number' && india(from).slice(0, 10) === india(to).slice(0, 10)
  const name = (k: Key) => (typeof k === 'string' ? day(k, year) : same ? hour(k) : `${day(india(k).slice(0, 10), false)}, ${hour(k)}`)
  return <><div className={`num b result ${tone}`}>{text}</div><div className="lab">{name(from)}: {rupees(a.close)} <span aria-hidden>→</span> {name(to)}: {rupees(b.close)}</div></>
}
