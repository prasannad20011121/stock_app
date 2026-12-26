import { type FormEvent, useEffect, useMemo, useState } from 'react'
import { type Brief, call, type Rule, type ScreenerSetup, useChange, useGet } from '../api'
import { num, share } from '../format'
import { Spark } from '../parts/charts'
import { useTab } from '../parts/Layout'
import { Card, Change, Company, Icon, type IconName, Loading, Pill, Problem, useOpen } from '../parts/ui'

const OPS: Record<string, string> = { above: 'is above', below: 'is below', at_least: 'is at least', at_most: 'is at most' }
type Draft = { field: string; op: string; value: string }
const draft = (r: Rule): Draft => ({ ...r, value: String(r.value) })
const real = (d: Draft): Rule => ({ ...d, value: d.value.startsWith('sma') ? d.value : Number(d.value) })
type Key = 'overall' | 'price' | 'change_pct' | 'pe' | 'roe' | 'rsi' | 'quality' | 'valuation' | 'momentum'
const COLUMNS: [Key, string][] = [['price', 'Price ₹'], ['change_pct', 'Today'], ['pe', 'P/E'], ['roe', 'ROE'], ['rsi', 'RSI'], ['quality', 'Quality'], ['valuation', 'Valuation'], ['momentum', 'Momentum']]

export function Screener() {
  const [group, tabs] = useTab({ all: 'Every NSE stock', nifty500: 'Nifty 500', nifty50: 'Nifty 50', banks: 'Banks and finance', it: 'IT' })
  const { data: setup, error, refetch } = useGet<ScreenerSetup>('/screener?group=' + group)
  const [rules, setRules] = useState<Draft[]>([]), [chosen, setChosen] = useState<string | null>(null), [ran, setRan] = useState<Rule[] | null>(null)
  const [sort, setSort] = useState<{ key: Key; down: boolean }>({ key: 'overall', down: true }), [name, setName] = useState('')
  const run = useChange((v: { rules: Rule[]; group: string }) => call<Brief[]>('/screener/run', 'POST', v)), open = useOpen()
  const save = useChange(() => call('/screener/saved', 'POST', { name, rules: rules.map(real) })), remove = useChange((id: number) => call('/screener/saved/' + id, 'DELETE'))
  const choose = (id: string, r: Rule[]) => { setChosen(id); setRules(r.map(draft)); setRan(r) }
  useEffect(() => { if (setup && !ran) choose(setup.presets[0].id, setup.presets[0].rules) }, [setup])
  const { mutate } = run
  useEffect(() => { if (ran) mutate({ rules: ran, group }) }, [ran, group, mutate])
  const rows = useMemo(() => [...(run.data ?? [])].sort((a, b) => ((a[sort.key] ?? -Infinity) - (b[sort.key] ?? -Infinity)) * (sort.down ? -1 : 1)), [run.data, sort])
  if (error) return <>{tabs}<Problem error={error} retry={refetch} /></>
  if (!setup) return <>{tabs}<Loading /></>

  const change = (i: number, part: Partial<Draft>) => { setChosen(null); setRules(rules.map((r, j) => (j === i ? { ...r, ...part } : r))) }
  const submit = (e: FormEvent) => { e.preventDefault(); setRan(rules.map(real)) }
  const groups = [...new Set(setup.fields.map((f) => f.group))]
  const download = () => {
    const lines = [['Symbol', 'Company', 'Industry', 'Price', 'Change %', 'P/E', 'ROE %', 'RSI', 'Quality', 'Valuation', 'Momentum', 'Overall', 'Indication', 'In Nifty 500', 'Hardly trades'], ...rows.map((r) => [r.symbol, r.name, r.industry, r.price, r.change_pct?.toFixed(2), r.pe?.toFixed(1), r.roe !== null ? (r.roe * 100).toFixed(1) : '', r.rsi?.toFixed(0), r.quality?.toFixed(0), r.valuation?.toFixed(0), r.momentum?.toFixed(0), r.overall?.toFixed(0), r.indication, r.in_nifty500 ? 'yes' : 'no', r.thin ? 'yes' : 'no'])]
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob(['\ufeff' + lines.map((l) => l.map((x) => `"${String(x ?? '').replaceAll('"', '""')}"`).join(',')).join('\r\n')], { type: 'text/csv' })); link.download = 'screener.csv'; link.click(); URL.revokeObjectURL(link.href)
  }
  return <>
    {tabs}
    <div><div className="head"><h2>Ready-made screens</h2></div><div className="grid c6">{setup.presets.map((p) => <button key={p.id} className={`card preset ${chosen === p.id ? 'on' : ''}`} aria-pressed={chosen === p.id} onClick={() => choose(p.id, p.rules)}><Icon name={p.icon as IconName} size={24} /><div className="t">{p.name}</div><div className="lab">{p.count} stock{p.count === 1 ? '' : 's'}</div></button>)}</div></div>
    <div className="grid side-right">
      <Card title="Your rules" note="A stock must pass all of them">
        <form onSubmit={submit} className="stack" style={{ gap: 10 }}>
          {rules.map((r, i) => { const f = setup.fields.find((x) => x.key === r.field); return (
            <div className="rule" key={i}>
              <select className="fld b" aria-label="What to check" value={r.field} onChange={(e) => change(i, { field: e.target.value, value: r.value.startsWith('sma') ? '' : r.value })}>{groups.map((g) => <optgroup key={g} label={g}>{setup.fields.filter((x) => x.group === g).map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</optgroup>)}</select>
              <select className="fld" aria-label="Condition" value={r.op} onChange={(e) => change(i, { op: e.target.value })}>{Object.entries(OPS).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
              {r.field === 'price' && r.value.startsWith('sma') ? <select className="fld" aria-label="Compare with" value={r.value} onChange={(e) => change(i, { value: e.target.value === 'number' ? '' : e.target.value })}><option value="sma200">200-day average</option><option value="sma50">50-day average</option><option value="number">A price I type</option></select>
                : <span className="row" style={{ gap: 6 }}><input className="fld num" style={{ width: 110 }} type="number" step="any" required aria-label="Value" value={r.value} onChange={(e) => change(i, { value: e.target.value })} /><span className="lab">{f?.unit}</span>{r.field === 'price' && <button type="button" className="link" onClick={() => change(i, { value: 'sma200' })}>average</button>}</span>}
              <button type="button" className="link" style={{ justifySelf: 'start' }} onClick={() => { setChosen(null); setRules(rules.filter((_, j) => j !== i)) }}>Remove</button>
            </div>) })}
          {!rules.length && <p className="lab">No rules, so every stock passes. Add a rule to narrow the list.</p>}
          <div className="row" style={{ marginTop: 7 }}><button className="btn">Run screen</button><button type="button" className="btn line" disabled={rules.length >= 15} onClick={() => { setChosen(null); setRules([...rules, { field: 'quality', op: 'at_least', value: '60' }]) }}><Icon name="plus" size={16} />Add rule</button></div>
        </form>
      </Card>
      <Card title="My saved screens">
        {!setup.saved.length && <p className="lab">Give your rules a name to use them again later.</p>}
        <div className="stack">{setup.saved.map((x) => <div key={x.id} className="row spread"><button className="b" style={{ textAlign: 'left' }} onClick={() => choose('saved' + x.id, x.rules)}>{x.name}</button><span className="row"><span className="lab">{x.rules.length} rule{x.rules.length === 1 ? '' : 's'}</span><button className="link" aria-label={`Delete ${x.name}`} onClick={() => remove.mutate(x.id)}>Delete</button></span></div>)}</div>
        <form className="row" style={{ marginTop: 18 }} onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => setName('') }) }}><input className="fld" style={{ flex: 1 }} placeholder="Name for these rules" aria-label="Name for these rules" required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} /><button className="btn line" disabled={!rules.length || save.isPending}>Save</button></form>
        {save.error && <p className="error" style={{ marginTop: 8 }}>{save.error.message}</p>}
      </Card>
    </div>
    <Card title={run.data ? `${rows.length} stock${rows.length === 1 ? ' matches' : 's match'}` : 'Results'} right={<button className="btn line small" disabled={!rows.length} onClick={download}>Download CSV</button>}>
      {run.error && <p className="error" role="alert">{run.error.message}</p>}
      {run.data && !rows.length && <p className="lab">No stock passes all these rules. Try removing one, or use a lower number.</p>}
      {rows.length > 0 && <div className="scroll"><table>
        <thead><tr><th><button className={sort.key === 'overall' ? 'on' : ''} onClick={() => setSort({ key: 'overall', down: sort.key === 'overall' ? !sort.down : true })}>Company, by score{sort.key === 'overall' && (sort.down ? ' ▼' : ' ▲')}</button></th><th className="left">Last 3 months</th>
          {COLUMNS.map(([k, t]) => <th key={k} aria-sort={sort.key === k ? (sort.down ? 'descending' : 'ascending') : undefined}><button className={sort.key === k ? 'on' : ''} onClick={() => setSort({ key: k, down: sort.key === k ? !sort.down : true })}>{t}{sort.key === k && (sort.down ? ' ▼' : ' ▲')}</button></th>)}<th>Indication</th></tr></thead>
        <tbody>{rows.slice(0, 100).map((s) => <tr key={s.symbol} className="go" tabIndex={0} onClick={() => open(s.symbol)} onKeyDown={(e) => e.key === 'Enter' && open(s.symbol)}>
          <td><Company s={s} /></td><td><Spark values={s.spark} up={!!s.spark && s.spark[s.spark.length - 1] >= s.spark[0]} width={118} height={38} /></td><td className="num">{num(s.price)}</td><td><Change value={s.change_pct} /></td><td className="num">{num(s.pe, 1)}</td><td className="num">{share(s.roe)}</td><td className="num">{num(s.rsi, 0)}</td><td className="num">{num(s.quality, 0)}</td><td className="num">{num(s.valuation, 0)}</td><td className="num">{num(s.momentum, 0)}</td><td><Pill level={s.indication} /></td></tr>)}</tbody>
      </table></div>}
      {rows.length > 100 && <p className="lab" style={{ marginTop: 12 }}>Showing the first 100. The download has all {rows.length}.</p>}
    </Card>
  </>
}
