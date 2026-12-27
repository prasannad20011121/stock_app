import { type ReactNode, useState } from 'react'
import { type CallChange, type Horizon, type Level, type LevelResult, type Measured, type TrackData, useGet } from '../api'
import { company, day, num } from '../format'
import { useTab } from '../parts/Layout'
import { Card, Change, levelColor, Loading, Pill, Problem, useOpen } from '../parts/ui'

const LEVELS: Level[] = ['Strong', 'Positive', 'Neutral', 'Weak', 'Avoid']
const TIMES: [Horizon, string][] = [['week', '1 week'], ['month', '1 month'], ['quarter', '3 months']]
const SURE = ['Could be luck', 'Some sign', 'Clear']
/** +0.73% with a real minus sign. Small differences matter here, so two digits. */
const pc = (x: number, digits = 2) => { const size = Math.abs(x).toFixed(digits); return `${Number(size) === 0 ? '' : x > 0 ? '+' : '−'}${size}%` }
const Chips = <T extends string>({ items, on, set, label }: { items: [T, string][]; on: T; set: (k: T) => void; label: string }) => <span className="row wrap" role="group" aria-label={label} style={{ gap: 6 }}>{items.map(([k, name]) => <button key={k} className={`chip ${k === on ? 'on' : ''}`} aria-pressed={k === on} onClick={() => set(k)}>{name}</button>)}</span>

export function Record() {
  const [tab, tabs] = useTab({ past: 'Test on the past', own: "The app's own record" })
  const { data: d, error, refetch } = useGet<TrackData>('/track', 20000)
  if (error) return <>{tabs}<Problem error={error} retry={refetch} /></>
  if (!d) return <>{tabs}<Loading /></>
  return <>{tabs}{tab === 'past' ? <Past d={d} /> : <Own d={d} />}</>
}

function Past({ d }: { d: TrackData }) {
  const [stocks, setStocks] = useState<'all' | 'nifty500'>('all'), [time, setTime] = useState<Horizon>('quarter'), s = d.study
  if (!s || !d.verdict) return <Card title="Do the indications work?"><div className="empty"><b>{d.running ? 'Checking the past now' : 'Not checked yet'}</b><span>{d.running ? 'This takes about 5 minutes. You can keep using the app.' : 'The app checks this by itself after all stocks are loaded, and again about once a month.'}</span></div></Card>
  const m = s[stocks]?.[time], word = TIMES.find(([k]) => k === time)![1]
  return <>
    <Card className="hero"><div className="lab">Do the indications work?</div><h1 style={{ margin: '4px 0 16px', fontSize: 27, lineHeight: 1.25 }}>{d.verdict.title}</h1>
      <ul className="why">{d.verdict.points.map((p) => <li key={p.text}><i style={{ background: p.tone === 'good' ? 'var(--upf)' : 'var(--neutral)' }} aria-hidden>{p.tone === 'good' ? '✓' : '–'}</i><span>{p.text}</span></li>)}</ul>
      <p className="lab" style={{ marginTop: 16 }}>The same rules, tested on {s.weeks} weeks from {day(s.from)} to {day(s.to)}, for every NSE share that trades enough. Only company results that were public in each week were used. Past results do not promise future returns.</p></Card>
    <div className="row wrap" style={{ gap: '8px 22px' }}><Chips label="Stocks" items={[['all', 'Every NSE stock'], ['nifty500', 'Nifty 500']]} on={stocks} set={setStocks} /><Chips label="Time" items={TIMES} on={time} set={setTime} /></div>
    {m ? <><div className="grid wide-left"><Bars m={m} word={word} /><Halves m={m} /></div><Numbers m={m} word={word} /></> : <Card><p className="lab">Not enough weeks for this yet.</p></Card>}
    <Card title="How to read this"><Notes items={[
      <><b className="b">Average share:</b> all rated shares in the same week. If everything rises, a Strong share must rise more to be useful.</>,
      <><b className="b">Could it be luck?</b> The app compares each result with 4,000 made-up records that have no skill at all. “Clear” means that luck does as well in less than 1 of 100 cases, and “some sign” in less than 5. Do not trust a result that could be luck.</>,
      <><b className="b">When it starts:</b> at the close of the next trading day, because indications come out in the evening.</>,
      <><b className="b">Middle share:</b> half of the shares did better than this one, and half did worse. A few big winners can lift the average, but most shares do not do that well.</>,
      <><b className="b">Not exactly like real life:</b> companies that have left NSE since then are missing, and dividends, brokerage and tax are left out. The rules were written at the end of 2026, when this past was already known.</>,
      <><b className="b">Before 2026,</b> only yearly company results were available for most shares, so Quality and Valuation were less up to date than now.</>]} /></Card>
  </>
}

/** Each indication against the average share, as bars to the left or right of the middle. */
function Bars({ m, word }: { m: Measured; word: string }) {
  const most = Math.max(...LEVELS.map((k) => Math.abs(m.levels[k]?.versus ?? 0)), 0.2)
  return <Card title={`After ${word}, against the average share`}>
    <div className="versus">{LEVELS.map((k) => { const r = m.levels[k]; return <div key={k}><Pill level={k} />{r ? <><div className="axis" role="img" aria-label={`${k}: ${pc(r.versus)}, ${SURE[r.sure].toLowerCase()}`}><i style={{ background: levelColor(k), opacity: r.sure ? 1 : 0.42, width: `${(50 * Math.abs(r.versus)) / most}%`, [r.versus < 0 ? 'right' : 'left']: '50%' }} /></div>
      <span className="num b">{pc(r.versus)}</span><Sure n={r.sure} /></> : <span className="lab">Too few shares</span>}</div> })}</div>
    <div className="sides">{([['warning', 'Weak and Avoid together'], ['good', 'Strong and Positive together']] as const).map(([k, name]) => { const x = m.sides[k]; return x && <p key={k}><b className="b">{name}:</b> <Change value={x.versus} />. Luck alone does this in {luck(x.chance)} of 100 cases. <Sure n={x.sure} /></p> })}</div>
    <p className="lab">The average share changed by {pc(m.all)} and the Nifty 500 by {pc(m.market)}. Pale bars could be luck.</p></Card>
}
const luck = (chance: number) => (chance < 1 ? 'less than 1' : String(Math.round(chance)))
const Sure = ({ n }: { n: number }) => <span className={`sure s${n}`}>{SURE[n]}</span>

function Halves({ m }: { m: Measured }) {
  const most = Math.max(...m.halves.flatMap((h) => Object.values(h.levels).map(Math.abs)), 0.5)
  return <Card title="Was it always the same?" note="against the average share"><div className="scroll"><table className="years tight"><thead><tr><th />{LEVELS.map((k) => <th key={k}>{k}</th>)}</tr></thead>
    <tbody>{m.halves.map((h) => <tr key={h.name}><td>{h.name}</td>{LEVELS.map((k) => { const v = h.levels[k]; return <td key={k} className="num b" style={v === undefined ? undefined : { background: `color-mix(in srgb, ${v >= 0 ? 'var(--upf)' : 'var(--dnf)'} ${Math.round(10 + 45 * Math.min(1, Math.abs(v) / most))}%, var(--card))` }}>{v === undefined ? '–' : pc(v, 1)}</td> })}</tr>)}</tbody></table></div>
    <p className="lab" style={{ marginTop: 12 }}>If an indication works, its column should have the same colour in most rows.</p></Card>
}

const Numbers = ({ m, word }: { m: Measured; word: string }) => <Card title="All the numbers" note={`after ${word}, average of ${m.weeks} weeks`}><div className="scroll"><table>
  <thead><tr><th>Indication</th><th>Shares each week</th><th>Average change</th><th>Against the average share</th><th>Middle share</th><th>Beat the Nifty 500</th><th>Luck alone</th><th>How sure</th></tr></thead>
  <tbody>{LEVELS.filter((k) => m.levels[k]).map((k) => { const r: LevelResult = m.levels[k]!; return <tr key={k}><td><Pill level={k} /></td><td className="num">{num(r.count, 0)}</td><td><Change value={r.mean} /></td><td><Change value={r.versus} /></td><td><Change value={r.middle} /></td><td className="num">{num(r.beat, 0)} of 100</td><td className="num">{luck(r.chance)} of 100</td><td><Sure n={r.sure} /></td></tr> })}
    <tr><td className="b">Average share</td><td /><td><Change value={m.all} /></td><td /><td /><td /><td /><td /></tr><tr><td className="b">Nifty 500</td><td /><td><Change value={m.market} /></td><td /><td /><td /><td /><td /></tr></tbody></table></div></Card>

function Own({ d }: { d: TrackData }) {
  const [stocks, setStocks] = useState<'all' | 'nifty500'>('nifty500'), [level, setLevel] = useState<Level | 'any'>('any'), [time, setTime] = useState<Horizon>('week'), [more, setMore] = useState(40)
  const list = useGet<CallChange[]>('/track/changes?stocks=' + stocks), open = useOpen(), o = d.own, rows = (list.data ?? []).filter((r) => level === 'any' || r.indication === level), m = o.result?.[time]
  return <>
    <Card title="What the app really said">{o.since ? <><p>Since <b className="b">{day(o.since)}</b>, the app saves every indication as you see it and never changes it afterwards. This is the best proof, but it needs time.</p>
      {!o.result && <><div className="progress" role="img" aria-label={`${o.weeks} of ${o.needed} weeks`}><i style={{ width: `${(100 * o.weeks) / o.needed}%` }} /></div><p className="lab">{o.weeks} of {o.needed} finished weeks. After that, the averages show here. A result over 3 months needs about 5 months.</p></>}</> : <p className="lab">The record starts with the next evening update.</p>}</Card>
    {o.result && <><Chips label="Time" items={TIMES.filter(([k]) => o.result![k])} on={time} set={setTime} />{m && <Numbers m={m} word={TIMES.find(([k]) => k === time)![1]} />}</>}
    <Card title="Indications that changed" right={<Chips label="Stocks" items={[['nifty500', 'Nifty 500'], ['all', 'Every NSE stock']]} on={stocks} set={(k) => { setStocks(k); setMore(40) }} />}>
      <div style={{ marginBottom: 14 }}><Chips<Level | 'any'> label="Changed to" items={[['any', 'All changes'], ...LEVELS.map((k): [Level, string] => [k, 'To ' + k])]} on={level} set={(k) => { setLevel(k); setMore(40) }} /></div>
      {list.error ? <p className="error">{list.error.message}</p> : !list.data ? <p className="lab">Loading…</p> : !rows.length ? <p className="lab">No changes of this kind yet.</p> : <div className="scroll"><table>
        <thead><tr><th>Company</th><th>Day</th><th className="left" style={{ paddingLeft: 26 }}>Change</th><th>Next day's close ₹</th><th>Now ₹</th><th>Since then</th><th>Nifty 500</th></tr></thead>
        <tbody>{rows.slice(0, more).map((r) => <tr key={r.symbol + r.date} className="go" onClick={() => open(r.symbol)}><td><button className="b" style={{ padding: 0, textAlign: 'left' }} onClick={(e) => { e.stopPropagation(); open(r.symbol) }}>{company(r.name)}</button></td><td>{day(r.date, false)}{!r.live && <span className="lab" title="Worked out later, before the app started its own record"> *</span>}</td>
          <td className="left" style={{ paddingLeft: 26 }}><span className="row" style={{ gap: 8 }}><Pill level={r.was} /><span className="lab">to</span><Pill level={r.indication} /></span></td><td className="num">{num(r.then)}</td><td className="num">{num(r.now)}</td><td>{r.change === null ? <span className="lab">Too new</span> : <Change value={r.change} digits={1} />}</td><td><Change value={r.market} digits={1} /></td></tr>)}</tbody></table></div>}
      {rows.length > more && <button className="btn line" style={{ marginTop: 16 }} onClick={() => setMore(more + 60)}>Show more</button>}
      {rows.some((r) => !r.live) && <p className="lab" style={{ marginTop: 14 }}>* Worked out later, before the app started its own record. A few days say very little about a share, so use this list for examples and not as proof.</p>}</Card>
  </>
}

const Notes = ({ items }: { items: ReactNode[] }) => <ul style={{ paddingLeft: 18, display: 'grid', gap: 9 }}>{items.map((x, i) => <li key={i}>{x}</li>)}</ul>
