import { useState } from 'react'
import { type AccountRow, type AccountsData, type AccountTable, type OverYears, type Stock, useGet } from '../api'
import { crore, DASH, month, num, rupees, share } from '../format'
import { Card, Change, Loading, Problem } from './ui'

/** Rounded first, so a tiny loss never shows as "−0". */
const round = (x: number, digits: number) => Number(x.toFixed(digits)) || 0

/** Small companies need more digits. A whole table uses the same number of them. */
function digitsFor(t: AccountTable) {
  const most = Math.max(...t.rows.filter((r) => r.unit === 'money').flatMap((r) => r.values.map((v) => Math.abs(v ?? 0) / 1e7)), 0)
  return most >= 1000 ? 0 : most >= 10 ? 1 : 2
}
function show(r: AccountRow, v: number | null, digits: number) {
  if (v === null) return DASH
  if (r.unit === 'money') return num(round(v / 1e7, digits), digits)
  if (r.unit === 'change') return <Change value={v * 100} digits={0} />
  if (r.unit === 'percent') return share(round(v, r.look === 'small' ? 2 : 3), r.look === 'small' ? 0 : 1)
  return num(round(v, r.unit === 'days' ? 0 : 2), r.unit === 'days' ? 0 : 2)
}

/** On a phone the newest year is at the far end, so a table starts there. */
const toEnd = (box: HTMLDivElement | null) => { if (box) box.scrollLeft = box.scrollWidth }

function Table({ t, label }: { t: AccountTable; label: string }) {
  const digits = digitsFor(t), columns = [...t.dates.map(month), ...(t.latest ? ['Last 12 months'] : [])], newest = t.latest ? columns.length - 1 : -1
  return (
    <div className="scroll flush" ref={toEnd}><table className="accounts" aria-label={label}>
      <thead><tr><th />{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>{t.rows.map((r) => <tr key={r.name} className={r.look}><td>{r.name}{r.unit === 'rupees' && ' ₹'}</td>{r.values.map((v, i) => <td key={i} className={i === newest ? 'newest' : undefined}>{show(r, v, digits)}</td>)}</tr>)}</tbody>
    </table></div>
  )
}

const Growth = ({ title, list, plain, last = 'Last year' }: { title: string; list: OverYears[]; plain?: boolean; last?: string }) => (
  <section className="card growth"><h2>{title}</h2>
    {list.length ? list.map((x) => <div key={x.years} className="row spread"><span className="lab">{x.years === 1 ? last : `${x.years} years`}</span>{plain ? <span className="change">{share(x.value, 0)}</span> : <Change value={x.value === null ? null : x.value * 100} digits={0} />}</div>) : <p className="lab">Not enough years yet.</p>}
  </section>
)

const gap = (dates: string[]) => dates.some((d, i) => i > 0 && (Date.parse(d) - Date.parse(dates[i - 1])) / 864e5 > 100)

/** The full accounts of a company: key facts, growth, profit and loss, balance sheet, cash flow and ratios. */
export function Accounts({ s, price }: { s: Stock; price: number | null }) {
  const { data, error, refetch } = useGet<AccountsData>(`/stocks/${encodeURIComponent(s.symbol)}/accounts`), [quarterly, setQuarterly] = useState(false)
  if (error) return <Problem error={error} retry={refetch} />
  if (!data || data.symbol !== s.symbol) return <><p className="lab" role="status">Reading the accounts of this company…</p><Loading /></>
  const a = data.accounts
  if (!a) return <Card title="Accounts"><p className="lab">Yahoo has no accounts for this company yet. New companies often need a few months.</p></Card>
  const facts: [string, string, string?][] = [
    ['Market value', s.market_cap === null ? DASH : `₹${crore(s.market_cap)} Cr`], ['Price', rupees(price)], ['Year high / low', `${rupees(s.high52, 0)} / ${num(s.low52, 0)}`],
    ['P/E', s.loss ? 'Loss' : num(s.pe, 1), `Uses the ${s.profit_basis}`], ['Book value', s.price && s.pb ? rupees(s.price / s.pb) : DASH, 'Own capital for each share'],
    ['Dividend yield', share(a.dividend_yield), 'Dividends of the last 12 months against the price'],
    ...(s.lender ? [['Return on assets', share(s.roa)], ['ROE', share(s.roe)], ['Own capital / assets', share(s.equity_assets)]] : [['ROCE', share(s.roce)], ['ROE', share(s.roe)], ['Debt / equity', num(s.debt_equity)]]) as [string, string][],
    ['Profit per share', rupees(a.per_share), `From the ${a.per_share_of}`],
  ]
  const shown = quarterly ? a.quarterly : a.yearly, blank = shown?.latest && shown.rows.some((r) => r.name === 'Operating profit' && r.values[r.values.length - 1] === null)
  const notes = [
    blank && 'Some quarters come without depreciation, so the operating profit of the last 12 months is not known.', quarterly && a.quarterly && gap(a.quarterly.dates) && 'Quarters that Yahoo does not have are left out.',
    s.results_old && 'These results are old: Yahoo has no newer ones.', s.converted && 'It reports in dollars, converted at today’s rate.',
    s.demerged && `Part of the company became a separate company in ${month(s.demerged)}, so the years before it cannot be compared directly.`,
  ].filter(Boolean).join(' ')
  return <>
    <section className="card keys">{facts.map(([name, value, hint]) => <div key={name} title={hint}><span className="lab">{name}</span><span className="num">{value}</span></div>)}</section>
    <div className="grid c4"><Growth title={a.kind === 'normal' ? 'Sales growth a year' : 'Income growth a year'} list={a.growth.sales} /><Growth title="Profit growth a year" list={a.growth.profit} /><Growth title="Share price growth a year" list={a.growth.price} last="1 year" /><Growth title="Return on equity" list={a.growth.roe} plain /></div>
    <Card title="Profit and loss" note="₹ crore" right={<span className="seg" role="group" aria-label="Which results"><button className={quarterly ? '' : 'on'} aria-pressed={!quarterly} onClick={() => setQuarterly(false)}>Yearly</button><button className={quarterly ? 'on' : ''} aria-pressed={quarterly} onClick={() => setQuarterly(true)}>Quarterly</button></span>}>
      {shown ? <Table key={String(quarterly)} t={shown} label="Profit and loss" /> : <p className="lab">Yahoo has no {quarterly ? 'quarterly' : 'yearly'} results for this company.</p>}
      {notes && <p className="lab" style={{ marginTop: 10 }}>{notes}</p>}
    </Card>
    <div className="grid c2">
      <Card title="Balance sheet" note="₹ crore">{a.balance ? <Table t={a.balance} label="Balance sheet" /> : <p className="lab">Yahoo has no balance sheet for this company.</p>}</Card>
      <div className="stack" style={{ gap: 18, alignContent: 'start' }}>
        <Card title="Cash flow" note="₹ crore">{a.cash ? <Table t={a.cash} label="Cash flow" /> : <p className="lab">Yahoo has no cash flow for this company.</p>}</Card>
        <Card title="Ratios">{a.ratios ? <Table t={a.ratios} label="Ratios" /> : <p className="lab">There are too few figures for ratios.</p>}</Card>
      </div>
    </div>
  </>
}
