import { type FormEvent, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { type Bar, call, type News, type Peers, type Results, type Stock, useChange, useGet, useLive, type WithinDay } from '../api'
import { ago, clock, company, crore, day, DASH, industry, moment, month, num, rupees, share } from '../format'
import { Columns } from '../parts/charts'
import { EventRows } from '../parts/events'
import { useTab } from '../parts/Layout'
import { Owned } from './Portfolio'
import { PriceChart } from '../parts/PriceChart'
import { Card, Change, Icon, Loading, mark, Pill, Problem, ScoreRing, SmallRing, useOpen } from '../parts/ui'

const SPANS = ['1D', '1W', '1M', '6M', '1Y', '5Y', '10Y'] as const
const COLOR: Record<string, string> = { Strong: 'var(--up)', Positive: 'var(--up)', Neutral: 'var(--ink)', Weak: 'color-mix(in srgb, var(--weak) 80%, var(--ink))', Avoid: 'var(--dn)' }

export function StockPage() {
  const symbol = useParams().symbol!, base = '/stocks/' + encodeURIComponent(symbol)
  const [tab, tabs] = useTab({ overview: 'Overview', financials: 'Financials', news: 'News' })
  const { data: s, error, refetch } = useGet<Stock>(base), news = useGet<{ items: News[]; old: boolean }>(base + '/news')
  const live = useLive([symbol]), watch = useChange((on: boolean) => call(`/watchlist/${encodeURIComponent(symbol)}`, on ? 'PUT' : 'DELETE'))
  const dialog = useRef<HTMLDialogElement>(null)
  if (error) return <>{tabs}<Problem error={error} retry={refetch} /></>
  if (!s || s.symbol !== symbol) return <>{tabs}<Loading /><Loading /></>
  const quote = live?.prices[symbol], price = quote?.price ?? s.price, change = quote ? quote.change_pct : s.change_pct
  const low = Math.min(s.low52 ?? Infinity, price ?? Infinity), high = Math.max(s.high52 ?? 0, price ?? 0), spot = price && high > low ? ((price - low) / (high - low)) * 100 : 50
  const headlines = (count: number) => <NewsList news={news.data} error={news.error} count={count} />
  return <>
    {tabs}
    <section className="card hero stock-hero">
      <div>
        <h1>{company(s.name)}</h1><div className="lab">NSE: {s.symbol} · {industry(s.industry)}{!s.in_nifty500 && ' · Smaller company, outside the Nifty 500'}</div>
        <div className="big" style={{ fontSize: 44, marginTop: 12 }}>{rupees(price)}</div>
        <div className="row" style={{ fontSize: 18, marginTop: 2 }}><Change value={change} />{quote && live ? <span className={`live ${live.market_open ? '' : 'off'}`} title={live.source === 'nse' ? 'From NSE, about 1 to 3 minutes behind the market' : undefined}>{!live.market_open ? `Last price today, ${clock(quote.time)}` : live.source === 'upstox' ? 'Live' : `NSE price at ${clock(quote.time)}`}</span> : <span className="live off">Closing price, {day(s.date, false)}</span>}</div>
        <div className="range"><div style={{ width: `${spot}%` }} /><i style={{ left: `${spot}%` }} /></div>
        <div className="row spread lab" style={{ marginTop: 9 }}><span>Year low {rupees(s.low52, 0)}</span><span>Year high {rupees(s.high52, 0)}</span></div>
        {s.owned && <Owned owned={s.owned} price={price} />}
      </div>
      <div className="row wrap" style={{ gap: 22 }}>
        <ScoreRing s={s} size={172} width={13} font={45} />
        <div className="grid" style={{ gap: 15, flex: 1, minWidth: 160 }}><Part name="Quality" about={s.lender ? 'Profit and capital' : 'Profit, debt, growth'} value={s.quality} color="var(--q)" /><Part name="Valuation" about="Cheap or costly" value={s.valuation} color="var(--v)" /><Part name="Momentum" about="Price trend" value={s.momentum} color="var(--m)" /></div>
      </div>
      <div>
        <div className="lab">Indication</div>
        <div className="verdict" style={{ color: COLOR[s.indication], fontSize: s.indication === 'Not enough data' ? 30 : undefined }}>{s.indication}<small aria-hidden>{mark(s.indication)}</small></div>
        {s.overall !== null && <><div className="zone">{['avoid', 'weak', 'neutral', 'positive', 'strong'].map((k) => <div key={k} style={{ background: `var(--${k})` }} />)}<u style={{ left: `${s.overall}%` }} /></div><div className="zone names"><span>Avoid</span><span>Weak</span><span>Neutral</span><span>Positive</span><span>Strong</span></div></>}
        <p className="lab" style={{ marginTop: 10 }}>{capped(s)}{s.since && `${s.indication} since ${s.since_is_start ? 'at least ' : ''}${day(s.since)}.`}</p>
        <div className="row" style={{ marginTop: 14, gap: 10 }}><button className={`btn ${s.watching ? 'line' : ''}`} disabled={watch.isPending} onClick={() => watch.mutate(!s.watching)}><Icon name="star" size={17} />{s.watching ? 'Watching' : 'Watch'}</button><button className="btn line" onClick={() => dialog.current?.showModal()}><Icon name="bell" size={17} />Set alert</button></div>
      </div>
    </section>
    <dialog ref={dialog} aria-label="Set a price alert"><AlertForm symbol={symbol} price={price} close={() => dialog.current?.close()} /></dialog>

    {tab === 'overview' && <>
      <div className="grid side-right">
        <History base={base} open={!!live?.market_open} />
        <div className="grid" style={{ gridTemplateRows: 'auto 1fr' }}><Card title="Reasons for"><Why list={s.for} good none="Nothing stands out in its favour right now." /></Card><Card title="Reasons against"><Why list={s.against} none="Nothing stands out against it right now." /></Card></div>
      </div>
      <div className="grid c3 facts"><Card title="Quarterly results" note="₹ crore"><Bars rows={s.quarters} /></Card><Card title="Key numbers" note={s.results_date ? `Results to ${month(s.results_date)}` : undefined}><KeyNumbers s={s} /></Card><Card title="Latest news">{headlines(4)}</Card></div>
      {s.events.coming.length + s.events.past.length > 0 && <Card title="Dates to know" note="from NSE">
        {s.events.coming.length ? <EventRows events={s.events.coming} dated /> : <p className="lab">No new dates are announced yet.</p>}
        {s.events.past.length > 0 && <details style={{ marginTop: 14 }}><summary>Last 3 months</summary><div style={{ marginTop: 12 }}><EventRows events={s.events.past} dated /></div></details>}
      </Card>}
      <Similar symbol={symbol} />
    </>}
    {tab === 'financials' && <>
      <div className="grid c2"><Card title="Yearly results" note="₹ crore"><Bars rows={s.years} /></Card><Card title="Quarterly results" note="₹ crore"><Bars rows={s.quarters} /></Card></div>
      <Card title="Yearly figures" note="₹ crore"><Statement s={s} /></Card><Card title="Key numbers"><KeyNumbers s={s} /></Card>
    </>}
    {tab === 'news' && <Card title={`News about ${company(s.name)}`}>{headlines(12)}</Card>}
  </>
}

/** The price chart. 1D and 1W show prices within the day, and longer spans one bar for each day. */
function History({ base, open }: { base: string; open: boolean }) {
  const [span, setSpan] = useState<(typeof SPANS)[number]>('6M'), inside = span === '1D' || span === '1W'
  const days = useGet<Bar[]>(inside ? null : `${base}/prices?span=${span}`), hours = useGet<WithinDay>(inside ? `${base}/intraday?span=${span}` : null, open ? 60000 : undefined)
  const bars = inside ? hours.data?.bars : days.data, last = inside ? hours.data?.bars.at(-1) : undefined, minutes = hours.data?.minutes, before = inside && span === '1D' ? hours.data?.before : null
  const error = inside ? hours.error : days.error, waiting = inside ? hours.isPlaceholderData : days.isPlaceholderData
  const key = (color: string, text: string, line?: boolean) => <span><i className={line ? 'ln' : ''} style={{ background: color }} />{text}</span>
  return (
    <Card title="Price chart" right={<span className="row wrap" style={{ gap: 6 }}>{SPANS.map((k) => <button key={k} className={`chip ${k === span ? 'on' : ''}`} aria-pressed={k === span} onClick={() => setSpan(k)}>{k}</button>)}</span>}>
      {error && !bars ? <div className="empty" style={{ minHeight: 430, alignContent: 'center' }}><span>{error.message}</span><button className="btn line" onClick={() => (inside ? hours : days).refetch()}>Try again</button></div>
        : !bars ? <div style={{ height: 430 }} aria-label="Loading" />
        : bars.length ? <div style={{ opacity: waiting ? 0.45 : 1 }}><PriceChart bars={bars} before={before} /></div>
        : <div className="empty" style={{ minHeight: 430, alignContent: 'center' }}><span>{span === '1D' ? 'There are no prices within the day for this share. Choose 1W or longer.' : 'No price history is available for this stock.'}</span></div>}
      <div className="key" style={{ marginTop: 10 }}>{key('var(--upf)', inside && minutes ? 'Went up' : 'Closed up')}{key('var(--dnf)', inside && minutes ? 'Went down' : 'Closed down')}
        {!inside && <>{key('var(--m)', '50-day average', true)}{key('var(--q)', '200-day average', true)}</>}
        {before && <span><i className="dash" />Close of the day before, {rupees(before)}</span>}
        {last && <span>{last.time ? `Each bar is ${minutes} minutes, up to ${moment(new Date(last.time * 1000).toISOString())}` : 'Each bar is one day, because there are no prices within the day for this share'}</span>}</div>
    </Card>
  )
}

/** The company beside others in the same line of business, closest in size. */
function Similar({ symbol }: { symbol: string }) {
  const { data: d } = useGet<Peers>(`/stocks/${encodeURIComponent(symbol)}/peers`), open = useOpen()
  if (!d || !d.rows.some((r) => r.symbol === symbol)) return <Card title="Similar companies"><p className="lab">Looking for similar companies…</p></Card>
  if (d.rows.length < 2) return <Card title="Similar companies"><p className="lab">No similar companies were found on NSE.</p></Card>
  const change = (x: number | null) => <Change value={x === null ? null : x * 100} digits={0} />
  return (
    <Card title="Similar companies" note={`${d.group ?? industry(d.industry)}, closest in size${d.total > d.rows.length - 1 ? ` (${d.rows.length - 1} of ${num(d.total, 0)})` : ''}`}>
      <div className="scroll"><table>
        <thead><tr><th>Company</th><th>Market value ₹ Cr</th><th>Price ₹</th><th>1 year</th><th>P/E</th><th>P/B</th><th>ROE</th><th>Sales growth</th><th>Indication</th></tr></thead>
        <tbody>
          {d.rows.map((r) => <tr key={r.symbol} className={r.self ? 'me' : 'go'} tabIndex={r.self ? undefined : 0} onClick={() => !r.self && open(r.symbol)} onKeyDown={(e) => e.key === 'Enter' && !r.self && open(r.symbol)}>
            <td><div className="company"><SmallRing value={r.overall} level={r.indication} /><div><span className="b" title={r.name}>{company(r.name)}</span>{(r.self || r.thin) && <span className="lab">{r.self ? 'This company' : 'Hardly trades'}</span>}</div></div></td>
            <td className="num">{crore(r.market_cap)}</td><td className="num">{num(r.price)}</td><td>{change(r.ret12m)}</td><td className="num">{num(r.pe, 1)}</td><td className="num">{num(r.pb, 1)}</td><td className="num">{share(r.roe)}</td><td>{change(r.sales_yoy)}</td><td><Pill level={r.indication} /></td></tr>)}
          <tr><td className="lab">Middle of the others</td><td /><td /><td>{change(d.middle.ret12m)}</td><td className="num">{num(d.middle.pe, 1)}</td><td className="num">{num(d.middle.pb, 1)}</td><td className="num">{share(d.middle.roe)}</td><td>{change(d.middle.sales_yoy)}</td><td /></tr>
        </tbody>
      </table></div>
      <p className="lab" style={{ marginTop: 10 }}>Sales growth compares the latest quarter with a year earlier. Click a company to open it.</p>
    </Card>
  )
}

/** Says when a limit, and not the score alone, decided the indication. */
function capped(s: Stock) {
  if (s.overall === null) return ''
  const held = s.thin ? 'it hardly trades' : s.series === 'BZ' ? 'NSE has put it in its BZ group' : s.momentum === null ? 'it has too little price history' : s.quality === null ? 'its company results are missing' : s.one_time || s.odd_year ? 'its profit looks like a one-time gain' : null
  if (held && s.overall >= 55 && s.indication === 'Neutral') return `Held at Neutral because ${held}. `
  if (s.quality !== null && s.quality < 35 && s.overall >= 55) return 'Held at Neutral because its Quality score is below 35. '
  if (s.overall >= 70 && s.indication === 'Positive' && s.price !== null && s.sma200 !== null && s.price < s.sma200) return 'Held at Positive because the price is below its 200-day average. '
  const plain = ['Strong', 'Positive', 'Neutral', 'Weak'][[70, 55, 40, 25].findIndex((cut) => s.overall! >= cut)] ?? 'Avoid'
  return plain === s.indication ? '' : 'The score is right at the line, and the indication changes only when it moves 2 points past it. '
}
const Part = ({ name, about, value, color }: { name: string; about: string; value: number | null; color: string }) => <div className="row"><i style={{ width: 12, height: 12, borderRadius: 4, background: color, flex: 'none' }} /><div style={{ flex: 1 }}><div>{name}</div><div className="lab">{about}</div></div><span className="num b" style={{ fontSize: 25 }}>{num(value, 0)}</span></div>
const Why = ({ list, good, none }: { list: string[]; good?: boolean; none: string }) => list.length ? <ul className="why">{list.map((t) => <li key={t}><i style={{ background: good ? 'var(--upf)' : 'var(--dnf)' }} aria-hidden>{good ? '▲' : '▼'}</i><span>{t}</span></li>)}</ul> : <p className="lab">{none}</p>

const cr = (r: Results, k: string) => (typeof r[k] === 'number' ? (r[k] as number) / 1e7 : null)
function Bars({ rows }: { rows: Results[] }) {
  if (!rows.length) return <p className="lab">No results are available for this company.</p>
  const labels = rows.map((r) => month(r.date)), show = (v: number) => num(v, Math.abs(v) < 100 ? 1 : 0)
  return <><div className="lab">Sales</div><Columns values={rows.map((r) => cr(r, 'OperatingRevenue'))} labels={labels} color="var(--q)" format={show} /><div className="lab" style={{ marginTop: 12 }}>Net profit</div><Columns values={rows.map((r) => cr(r, 'NetIncome'))} labels={labels} color="var(--v)" format={show} /></>
}

function KeyNumbers({ s }: { s: Stock }) {
  type Row = [string, string, string, string | null, boolean]
  const compare = (a: number | null, b: number | null, lower: boolean, words: [string, string]): [string | null, boolean] => {
    if (a === null || b === null || Math.abs(a - b) < Math.abs(b) * 0.03) return [null, true]
    const good = lower ? a < b : a > b
    return [good ? words[0] : words[1], good]
  }
  const price: [string, string] = ['Cheaper', 'Costlier'], strength: [string, string] = ['Better', 'Weaker']
  const rows: Row[] = [
    ['P/E', s.loss ? 'Loss' : num(s.pe, 1), num(s.peer_pe, 1), ...compare(s.pe, s.peer_pe, true, price)], ['P/B', num(s.pb, 1), num(s.peer_pb, 1), ...compare(s.pb, s.peer_pb, true, price)],
    ['ROE', share(s.roe), share(s.peer_roe), ...compare(s.roe, s.peer_roe, false, strength)],
    ...(s.lender ? [['Return on assets', share(s.roa), '', null, true], ['Own capital / assets', share(s.equity_assets), '', null, true]] as Row[]
      : [['ROCE', share(s.roce), share(s.peer_roce), ...compare(s.roce, s.peer_roce, false, strength)], ['Debt / equity', num(s.debt_equity), num(s.peer_debt_equity), ...compare(s.debt_equity, s.peer_debt_equity, true, strength)]] as Row[]),
    ['Market value', s.market_cap === null ? DASH : `₹${crore(s.market_cap)} Cr`, '', null, true],
  ]
  return <>
    <table><thead><tr><th /><th>Company</th><th>Industry</th><th /></tr></thead><tbody>{rows.map(([name, own, peer, word, good]) => <tr key={name}><td>{name}</td><td className="num b">{own}</td><td className="num lab">{peer}</td><td className={good ? 'up' : 'down'} style={{ fontSize: 13.5 }}>{word && `${good ? '▲' : '▼'} ${word}`}</td></tr>)}</tbody></table>
    <p className="lab" style={{ marginTop: 10 }}>Industry shows the middle company. P/E uses the {s.profit_basis}.{s.lender && ' Goodwill is left out of P/B and ROE.'}{s.results_old && ' These results are old.'}{s.converted && ' It reports in dollars, converted at today’s rate.'}</p>
  </>
}

const LINES: [string, string][] = [['OperatingRevenue', 'Sales'], ['EBIT', 'Profit before interest and tax'], ['InterestExpense', 'Interest'], ['NetIncome', 'Net profit'], ['OperatingCashFlow', 'Cash from business'], ['FreeCashFlow', 'Free cash flow'], ['TotalAssets', 'Total assets'], ['StockholdersEquity', 'Equity'], ['TangibleBookValue', 'Equity without goodwill'], ['TotalDebt', 'Debt']]
const Statement = ({ s }: { s: Stock }) => s.years.length ? <div className="scroll"><table><thead><tr><th>Year ending</th>{s.years.map((y) => <th key={y.date}>{month(y.date)}</th>)}</tr></thead><tbody>
  {LINES.filter(([k]) => s.years.some((y) => typeof y[k] === 'number')).map(([k, name]) => <tr key={k}><td>{name}</td>{s.years.map((y) => <td key={y.date} className="num">{num(cr(y, k), 0)}</td>)}</tr>)}
</tbody></table></div> : <p className="lab">No yearly results are available for this company.</p>

function NewsList({ news, error, count }: { news?: { items: News[]; old: boolean }; error: Error | null; count: number }) {
  if (error) return <p className="lab">{error.message}</p>
  if (!news) return <p className="lab">Reading the news…</p>
  if (!news.items.length) return <p className="lab">{news.old ? 'The news could not be reached. Try again later.' : 'No news in the last two months.'}</p>
  return <div className="news">{news.items.slice(0, count).map((n) => <a key={n.link} href={n.link} target="_blank" rel="noreferrer noopener"><span className="tile"><Icon name="news" size={18} /></span><div><span className="b">{n.title}</span><span className="lab">{n.source}{n.published && ` · ${ago(n.published)}`}</span></div></a>)}</div>
}

export function AlertForm({ symbol, price, close }: { symbol: string; price: number | null; close: () => void }) {
  const [kind, setKind] = useState('price_above'), [level, setLevel] = useState('')
  const add = useChange(() => call('/alerts', 'POST', { kind, symbol, level: kind === 'indication' ? null : Number(level) }))
  const send = (e: FormEvent) => { e.preventDefault(); add.mutate(undefined, { onSuccess: () => { setLevel(''); close() } }) }
  return (
    <form onSubmit={send} className="stack" style={{ gap: 16 }}>
      <h2>Alert for {symbol}</h2>
      <label className="field"><span className="lab">Tell me when</span><select className="fld" value={kind} onChange={(e) => setKind(e.target.value)}><option value="price_above">Price goes above</option><option value="price_below">Price goes below</option><option value="indication">Its indication changes</option></select></label>
      {kind !== 'indication' && <label className="field"><span className="lab">Price in ₹{price ? `, now ${num(price)}` : ''}</span><input className="fld" type="number" step="0.05" min="0.05" required value={level} onChange={(e) => setLevel(e.target.value)} autoFocus /></label>}
      {add.error && <p className="error" role="alert">{add.error.message}</p>}
      <div className="row"><button className="btn" disabled={add.isPending}>Save alert</button><button type="button" className="btn line" onClick={close}>Cancel</button></div>
    </form>
  )
}
