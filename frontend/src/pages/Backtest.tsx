import { type FormEvent, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { call, type TestParams, type TestResult, type TestSetup, useChange, useGet } from '../api'
import { company, day, moment, num, signed } from '../format'
import { type Line, Lines, shade } from '../parts/charts'
import { useTab } from '../parts/Layout'
import { Card, Change, Loading, Problem } from '../parts/ui'

type Form = Record<keyof TestParams, string>
const START: Form = { buy: '75', sell: '45', start_year: '', end_year: '', slots: '20', cost: '0.25' }
const pc = (x: number | null) => (x === null ? '–' : num(x, 1) + '%')

export function Backtest() {
  const [tab, tabs] = useTab({ new: 'New test', past: 'Past tests' })
  const { data: setup, error, refetch } = useGet<TestSetup>('/backtest'), [form, setForm] = useState<Form>(START), [shown, setShown] = useState<number | null>(null)
  const saved = useGet<TestResult>(shown === null ? null : '/backtest/' + shown)
  const run = useChange(() => call<TestResult>('/backtest', 'POST', Object.fromEntries(Object.entries(form).map(([k, v]) => [k, Number(v)]))))
  useEffect(() => {
    if (!setup) return
    if (!form.start_year && setup.first_year) setForm((f) => ({ ...f, start_year: String(setup.first_year), end_year: String(setup.last_year) }))
    if (shown === null && setup.past.length) { setShown(setup.past[0].id); setForm(fill(setup.past[0].params)) }
  }, [setup])
  if (error) return <>{tabs}<Problem error={error} retry={refetch} /></>
  if (!setup) return <>{tabs}<Loading /></>
  if (!setup.first_year || !setup.last_year) return <>{tabs}<div className="card empty"><b>Prices are still loading</b><span>The backtest needs the full price history. Come back when the update has finished.</span></div></>
  const years = Array.from({ length: setup.last_year - setup.first_year + 1 }, (_, i) => String(setup.first_year! + i))
  const set = (k: keyof Form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })
  const submit = (e: FormEvent) => { e.preventDefault(); run.mutate(undefined, { onSuccess: (r) => setShown(r.id) }) }
  if (tab === 'past') return <>{tabs}<Card title="Past tests" note="The last 30 are kept">
    {!setup.past.length ? <p className="lab">No tests yet. Run one from the New test tab.</p> : <div className="scroll"><table><thead><tr><th>When</th><th className="left">Rule</th><th>Period</th><th>Per year</th><th>Nifty 500</th><th>Worst fall</th><th>Trades won</th><th /></tr></thead>
      <tbody>{setup.past.map((p) => <tr key={p.id}><td>{moment(p.created_at)}</td><td className="left">Buy at {p.params.buy}, sell below {p.params.sell}, up to {p.params.slots} stocks</td><td className="num">{p.params.start_year} to {p.params.end_year}</td><td><Change value={p.summary.cagr} digits={1} /></td><td><Change value={p.summary.market_cagr} digits={1} /></td><td className="num">{pc(p.summary.worst_fall)}</td><td className="num">{p.summary.win_rate === null ? '–' : num(p.summary.win_rate, 0) + '%'}</td><td><Link className="link" to="/backtest" onClick={() => { setShown(p.id); setForm(fill(p.params)) }}>Open</Link></td></tr>)}</tbody></table></div>}
  </Card></>
  const r = saved.data, dates = r?.curve.map((p) => p.date) ?? []
  const growth: Line[] = r ? [
    { name: 'Our rule', end: `Our rule ₹${num(r.summary.final, 0)}`, color: 'var(--acc)', values: r.curve.map((p) => p.rule) },
    { name: 'Same stocks, all held', end: `Same stocks ₹${num(r.summary.list_final, 0)}`, color: 'var(--q)', values: r.curve.map((p) => p.list) },
    { name: 'Nifty 500', end: `Nifty 500 ₹${num(r.summary.market_final, 0)}`, color: 'var(--ink2)', values: r.curve.map((p) => p.market) },
  ] : []
  return <>
    {tabs}
    <Card title="Test settings">
      <form className="row wrap" style={{ gap: 18, alignItems: 'flex-end' }} onSubmit={submit}>
        <label className="field"><span className="lab">Buy when Momentum is at least</span><input className="fld num" type="number" min="1" max="100" required value={form.buy} onChange={set('buy')} /></label>
        <label className="field"><span className="lab">Sell when it drops below</span><input className="fld num" type="number" min="0" max="99" required value={form.sell} onChange={set('sell')} /></label>
        <label className="field"><span className="lab">From</span><select className="fld num" value={form.start_year} onChange={set('start_year')}>{years.map((y) => <option key={y}>{y}</option>)}</select></label>
        <label className="field"><span className="lab">To</span><select className="fld num" value={form.end_year} onChange={set('end_year')}>{years.map((y) => <option key={y}>{y}</option>)}</select></label>
        <label className="field"><span className="lab">Most stocks held</span><input className="fld num" style={{ width: 118 }} type="number" min="1" max="100" required value={form.slots} onChange={set('slots')} /></label>
        <label className="field"><span className="lab">Cost per trade %</span><input className="fld num" style={{ width: 118 }} type="number" min="0" max="5" step="0.01" required value={form.cost} onChange={set('cost')} /></label>
        <button className="btn" style={{ marginLeft: 'auto' }} disabled={run.isPending}>{run.isPending ? 'Testing…' : 'Run test'}</button>
      </form>
      {run.error && <p className="error" role="alert" style={{ marginTop: 12 }}>{run.error.message}</p>}
    </Card>
    {saved.error && <Problem error={saved.error} />}
    {shown === null && !run.isPending && <div className="card empty"><b>See how the Momentum rule would have done</b><span>Press Run test. It replays the rule on past prices, one day at a time, and compares it with the Nifty 500.</span></div>}
    {shown !== null && !r && !saved.error && <Loading />}
    {r && <div className="grid" style={{ opacity: run.isPending || saved.isPlaceholderData ? 0.5 : 1 }}>
      <section className="card warn"><p><b className="b">Read this before trusting the result.</b> The test uses today’s Nifty 500 list, and many of these stocks are in it because they already rose. Just holding all of them equally would have made {pc(r.summary.list_cagr)} a year, against {pc(r.summary.market_cagr)} for the real Nifty 500. Nobody could have known that list back then, so compare our rule with the “Same stocks” line, and expect much less in real life.</p><p className="lab" style={{ marginTop: 8 }}>Only the price-based Momentum score is tested, not company results. Dividends and tax are left out. Past results do not promise future returns.</p></section>
      <div className="grid c4">
        <Tile name="Return per year" value={pc(r.summary.cagr)} note={`Same stocks, all held: ${pc(r.summary.list_cagr)}. Nifty 500: ${pc(r.summary.market_cagr)}`} tone={r.summary.cagr >= 0 ? 'up' : 'down'} /><Tile name="Worst fall" value={pc(r.summary.worst_fall)} note={`Same stocks, all held: ${pc(r.summary.list_worst_fall)}. Nifty 500: ${pc(r.summary.market_worst_fall)}`} tone="down" />
        <Tile name="Trades that made money" value={r.summary.win_rate === null ? '–' : num(r.summary.win_rate, 0) + '%'} note={`${num(r.summary.wins, 0)} of ${num(r.summary.trades, 0)} trades`} /><Tile name="Average holding time" value={r.summary.avg_days === null ? '–' : num(r.summary.avg_days, 0) + ' days'} note="trading days, for each stock" />
      </div>
      <Card className="hero"><div className="row wrap" style={{ alignItems: 'baseline', marginBottom: 8 }}><h2 style={{ fontSize: 25 }}>₹100 became ₹{num(r.summary.final, 0)} in this test</h2><span className="lab">{day(r.from)} to {day(r.to)}</span><span className="key" style={{ marginLeft: 'auto' }}>{growth.map((l) => <span key={l.name}><i className="ln" style={{ background: l.color }} />{l.name}</span>)}</span></div>
        <Lines dates={dates} lines={growth} height={300} base="zero" format={(v) => '₹' + num(v, 0)} /></Card>
      <Card title="Fall from the highest point"><Lines dates={dates} lines={[{ name: 'Our rule', end: 'Our rule', color: 'var(--acc)', values: r.curve.map((p) => p.rule_fall) }, { name: 'Nifty 500', end: 'Nifty 500', color: 'var(--ink2)', values: r.curve.map((p) => p.market_fall) }]} height={200} base="top" format={(v) => num(v, Number.isInteger(v) ? 0 : 1) + '%'} /></Card>
      <Card title="Year by year"><div className="scroll"><table className="years"><thead><tr><th />{r.years.map((y) => <th key={y.year}>{y.year}</th>)}</tr></thead><tbody>{(['rule', 'list', 'market'] as const).map((k) => <tr key={k}><td>{{ rule: 'Our rule', list: 'Same stocks', market: 'Nifty 500' }[k]}</td>{r.years.map((y) => <td key={y.year} className="num b" style={shade(y[k], 45)}>{signed(y[k], 0)}</td>)}</tr>)}</tbody></table></div></Card>
      <Card title="Latest trades" note="Newest first, up to 200"><div className="scroll" style={{ maxHeight: 340, overflowY: 'auto' }}><table><thead><tr><th>Company</th><th>Bought</th><th>Sold</th><th>Days held</th><th>Result</th></tr></thead><tbody>{r.trades.map((t, i) => <tr key={i}><td><Link to={'/stock/' + encodeURIComponent(t.symbol)}>{company(t.name)}</Link></td><td>{day(t.bought)}</td><td>{day(t.sold)}</td><td className="num">{t.days}</td><td><Change value={t.return_pct} digits={1} /></td></tr>)}</tbody></table></div></Card>
    </div>}
  </>
}
const fill = (p: TestParams): Form => Object.fromEntries(Object.entries(p).map(([k, v]) => [k, String(v)])) as Form
const Tile = ({ name, value, note, tone = '' }: { name: string; value: string; note: string; tone?: string }) => <Card><div className="lab">{name}</div><div className={`num b ${tone}`} style={{ fontSize: 33, lineHeight: 1.2, margin: '3px 0' }}>{value}</div><div className="lab">{note}</div></Card>
