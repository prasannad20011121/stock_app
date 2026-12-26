import { Link } from 'react-router-dom'
import { type Dashboard as Data, type Level, type Mover, useGet } from '../api'
import { company, day, industry, num, rupees } from '../format'
import { Boxes, MarketLine, Spark } from '../parts/charts'
import { useTab } from '../parts/Layout'
import { Card, Change, levelColor, Loading, Pill, Problem, ScoreRing } from '../parts/ui'
import { useState } from 'react'

const WORD = { week: 'in a week', month: 'in a month' }

export function Dashboard() {
  const [period, tabs] = useTab({ today: 'Latest day', week: 'One week', month: 'One month' })
  const [stocks, setStocks] = useState(() => (localStorage.getItem('stocks') === 'all' ? 'all' : 'nifty500'))
  const choose = (s: string) => { localStorage.setItem('stocks', s); setStocks(s) }
  const { data: d, error, refetch } = useGet<Data>(`/dashboard?period=${period}&stocks=${stocks}`)
  const [all, setAll] = useState(false)
  if (error) return <>{tabs}<Problem error={error} retry={refetch} /></>
  if (!d) return <>{tabs}<Loading /></>
  if (!d.ready) return <>{tabs}<div className="card empty"><b>Getting your data ready</b><span>The first load reads 10 years of prices and the company results for the Nifty 500. It takes about 20 minutes, and only happens once. The smaller NSE companies follow in the background.<br />You can leave this page open. If you close the app, it carries on from where it stopped.</span></div></>
  const word = period === 'today' ? `on ${day(d.date, false)}` : WORD[period], [nifty, wide] = d.markets, most = Math.max(...Object.values(d.levels))
  const shown = all ? d.changed : d.changed.slice(0, 5)
  return <>
    {tabs}
    <div className="row wrap" style={{ gap: 6 }} role="group" aria-label="Which stocks to show">{([['nifty500', 'Nifty 500'], ['all', 'Every NSE stock']] as const).map(([k, name]) => <button key={k} className={`chip ${stocks === k ? 'on' : ''}`} aria-pressed={stocks === k} onClick={() => choose(k)}>{name}</button>)}</div>
    <div className="grid wide-left">
      <Card className="hero">
        {nifty && <><div className="row spread" style={{ alignItems: 'flex-start' }}>
          <div><div className="lab">Nifty 50</div><div className="big">{num(nifty.value)}</div><Change value={nifty.change_pct} /> <span className="lab">{word}</span></div>
          {wide && <div style={{ textAlign: 'right' }}><div className="lab">Nifty 500</div><div className="num b" style={{ fontSize: 21 }}>{num(wide.value)}</div><Change value={wide.change_pct} /></div>}
        </div><MarketLine line={nifty.line} /></>}
        <div style={{ display: 'flex', gap: 3, marginTop: 10, height: 8 }}>
          <div style={{ flex: d.up, borderRadius: '4px 0 0 4px', background: 'var(--upf)' }} />{d.same > 0 && <div style={{ flex: d.same, background: 'var(--neutral)' }} />}<div style={{ flex: d.down, borderRadius: '0 4px 4px 0', background: 'var(--dnf)' }} />
        </div>
        <div className="row spread lab" style={{ marginTop: 7 }}><span><b className="num up">{d.up}</b> stocks up</span><span>{d.same} unchanged</span><span><b className="num down">{d.down}</b> stocks down</span></div>
      </Card>
      <Card title="Stocks by indication" note={day(d.date)}>
        <div className="grid" style={{ gap: 17, marginTop: 18 }}>
          {(Object.entries(d.levels) as [Level, number][]).map(([k, n]) => <div key={k} style={{ display: 'grid', gridTemplateColumns: '100px 1fr 40px', gap: 14, alignItems: 'center' }}><span><Pill level={k} /></span><div style={{ height: 16, borderRadius: '0 5px 5px 0', width: `${(100 * n) / most}%`, minWidth: n ? 3 : 0, background: levelColor(k) }} /><span className="num b" style={{ fontSize: 19, textAlign: 'right' }}>{n}</span></div>)}
        </div>
        {d.no_data > 0 && <p className="lab" style={{ marginTop: 20 }}>{num(d.no_data, 0)} of the {num(d.total, 0)} stocks do not have enough data{stocks === 'all' ? ', or are still loading' : ''}.</p>}
      </Card>
    </div>

    <div>
      <div className="head"><h2>Top rated now<small>Score out of 100</small></h2><span className="key"><span><i style={{ background: 'var(--q)' }} />Quality</span><span><i style={{ background: 'var(--v)' }} />Valuation</span><span><i style={{ background: 'var(--m)' }} />Momentum</span></span></div>
      <div className="grid c4">{d.top.map((s) => <Link key={s.symbol} className="card" to={'/stock/' + encodeURIComponent(s.symbol)}>
        <div className="row spread" style={{ alignItems: 'flex-start', gap: 6 }}><div style={{ minWidth: 0 }}><div className="b" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={s.name}>{company(s.name)}</div><div className="lab">{industry(s.industry)}</div><div style={{ marginTop: 12 }}><Pill level={s.indication} /></div></div><ScoreRing s={s} /></div>
        <div style={{ margin: '12px 0 8px' }}><Spark values={s.spark} up={!!s.spark && s.spark[s.spark.length - 1] >= s.spark[0]} width="100%" height={54} /></div>
        <div className="row spread"><span className="num b" style={{ fontSize: 19 }}>{rupees(s.price)}</span><Change value={s.change_pct} /></div>
      </Link>)}</div>
    </div>

    <div className="grid c3">
      <Card title={`Indication changed ${word}`} note={d.changed.length ? String(d.changed.length) : undefined}>
        {!d.changed.length && <p className="lab">No stock changed its indication {word}.</p>}
        <div className="stack" style={{ gap: 9, maxHeight: all ? 420 : undefined, overflowY: all ? 'auto' : undefined }}>{shown.map((c) => <Link key={c.symbol} className="row spread" to={'/stock/' + encodeURIComponent(c.symbol)}><span className="b trim" title={c.name}>{company(c.name)}</span><span className="row fixed" style={{ gap: 6 }}><Pill level={c.was} /><span className="lab">to</span><Pill level={c.now} /></span></Link>)}</div>
        {d.changed.length > 5 && <button className="link" style={{ marginTop: 10 }} onClick={() => setAll(!all)}>{all ? 'Show fewer' : `See all ${d.changed.length}`}</button>}
      </Card>
      <Card title="Biggest gainers" note={stocks === 'all' ? 'without shares that hardly trade' : word}><Movers list={d.gainers} /></Card>
      <Card title="Biggest losers" note={stocks === 'all' ? 'without shares that hardly trade' : word}><Movers list={d.losers} /></Card>
    </div>
    <Card title={`Industries ${word}`} note="Average change. A wider box has more companies."><Boxes items={d.industries.map((i) => ({ ...i, name: industry(i.name) }))} /></Card>
  </>
}

const Movers = ({ list }: { list: Mover[] }) => <div className="stack">{list.map((m) => <Link key={m.symbol} className="row spread" to={'/stock/' + encodeURIComponent(m.symbol)}><span className="b trim" title={m.name}>{company(m.name)}</span><span className="row fixed" style={{ gap: 14 }}><span className="num">{num(m.price)}</span><span style={{ width: 66, textAlign: 'right' }}><Change value={m.change_pct} /></span></span></Link>)}</div>
