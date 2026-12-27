import { type FormEvent, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { type BackupData, call, type FileResult, type Holding, type Level, type Named, type PortfolioData, useChange, useGet } from '../api'
import { company, day, gain, industry, num, rupees, shares, signed, tone } from '../format'
import { Lines } from '../parts/charts'
import { EventRows } from '../parts/events'
import { useTab } from '../parts/Layout'
import { Search } from '../parts/Search'
import { Card, Change, Icon, levelColor, Loading, Pill, Problem, SmallRing, useOpen } from '../parts/ui'
import { History, MaybeSold, SellForm } from './Sold'

type Mode = 'fix' | 'more' | 'sell'
interface Picked { symbol: string; name: string; now?: Holding; mode?: Mode }

export function Portfolio() {
  const [tab, tabs] = useTab({ shares: 'My shares', spread: 'Where the money is', history: 'Sold and dividends' })
  const { data: p, error, refetch } = useGet<PortfolioData>('/portfolio', 20000), open = useOpen()
  const [picked, setPicked] = useState<Picked | null>(null)
  const edit = useRef<HTMLDialogElement>(null), file = useRef<HTMLDialogElement>(null)
  const start = (s: Picked) => { setPicked(s); edit.current?.showModal() }
  if (error) return <>{tabs}<Problem error={error} retry={refetch} /></>
  if (!p) return <>{tabs}<Loading /></>
  const t = p.total, when = p.source ? (p.market_open ? (p.source === 'upstox' ? 'Live prices' : 'NSE prices, 1 to 3 minutes behind') : 'Last prices today') : p.date ? `Closing prices, ${day(p.date, false)}` : 'Closing prices'
  const adding = <span className="row wrap"><Search placeholder="Add a share you own" onPick={(s: Named) => start({ ...s, now: p.rows.find((r) => r.symbol === s.symbol) })} /><button className="btn line" onClick={() => file.current?.showModal()}><Icon name="up" size={16} />Import from broker</button></span>
  return <>
    {tabs}
    <dialog ref={edit} onClose={() => setPicked(null)} aria-label="Add or change a share">{picked && <OwnForm key={picked.symbol} stock={picked} close={() => edit.current?.close()} />}</dialog>
    <dialog ref={file} aria-label="Import from broker" style={{ width: 'min(640px, 94vw)' }}><ImportForm rows={p.rows} close={() => file.current?.close()} /></dialog>
    {tab === 'history' ? <History total={t} /> : !p.rows.length ? <Card title="My portfolio" right={adding}><div className="empty"><b>No shares to show yet</b><span>Search for a share you own and enter how many you have and your average buy price, or import the holdings file from Groww or another broker.<br />Your portfolio stays on this computer. It is never uploaded, not even to your online page.</span><Found /></div></Card> : <>
      <div className="grid c4">
        <Card className="hero"><div className="lab">Current value</div><div className="big" style={{ fontSize: 38 }}>{rupees(t.value, 0)}</div><span className={`live ${p.source && p.market_open ? '' : 'off'}`}>{when}</span></Card>
        <Card><div className="lab">Total gain or loss</div><div className={`num b ${tone(t.gain)}`} style={{ fontSize: 31, lineHeight: 1.25 }}>{gain(t.gain)}</div><Change value={t.gain_pct} /> <span className="lab">since you bought</span>{Boolean(t.sold || t.dividends) && <Link className="lab" style={{ display: 'block', marginTop: 5, textDecoration: 'underline', textUnderlineOffset: 2 }} to="?tab=history">{gain(t.all)} with sold shares and dividends</Link>}</Card>
        <Card><div className="lab">{p.source ? 'Today' : p.date ? `On ${day(p.date, false)}` : 'Latest day'}</div><div className={`num b ${tone(t.today)}`} style={{ fontSize: 31, lineHeight: 1.25 }}>{gain(t.today)}</div><Change value={t.today_pct} /></Card>
        <Card><div className="lab">You paid</div><div className="num b" style={{ fontSize: 31, lineHeight: 1.25 }}>{rupees(t.paid, 0)}</div><span className="lab">for {p.rows.length} {p.rows.length === 1 ? 'company' : 'companies'}</span></Card>
      </div>
      <div className={`grid ${p.events.length ? 'c2' : ''}`}>
      {p.notes.length > 0 && <Card title="Worth knowing"><ul className="why">{p.notes.map((n) => <li key={n.text}><i style={{ background: n.tone === 'good' ? 'var(--upf)' : 'var(--dnf)' }} aria-hidden>{n.tone === 'good' ? '✓' : '!'}</i><span>{n.text}</span></li>)}</ul></Card>}
      {p.events.length > 0 && <Card title="Coming up" right={<Link className="link" to="/calendar">Open the calendar</Link>}><EventRows events={p.events.slice(0, 4)} dated named /></Card>}
      </div>
      {tab === 'shares' ? <Card title="My shares" right={adding}>
        <div className="scroll"><table>
          <thead><tr><th>Company</th><th>Shares</th><th>Average buy ₹</th><th>Price ₹</th><th>Latest day</th><th>Value ₹</th><th>Gain or loss</th><th>Share of money</th><th className="left" style={{ paddingLeft: 22 }}>Indication</th><th /></tr></thead>
          <tbody>{p.rows.map((r) => <tr key={r.symbol} className="go" onClick={() => open(r.symbol)}>
            <td><button className="company" style={{ textAlign: 'left' }} onClick={(e) => { e.stopPropagation(); open(r.symbol) }}><SmallRing value={r.overall} level={r.indication ?? ''} /><span><span className="b" title={r.name}>{company(r.name)}</span><span className="lab">{r.split_on ? `Adjusted for the split on ${day(r.split_on, false)}` : industry(r.industry)}</span></span></button></td>
            <td className="num">{shares(r.quantity)}</td><td className="num">{num(r.buy_price)}</td><td className="num">{num(r.price)}</td><td><Change value={r.change_pct} /></td><td className="num b">{num(r.value, 0)}</td>
            <td><div className={`num b ${tone(r.gain)}`}>{gain(r.gain)}</div><Change value={r.gain_pct} digits={1} /></td><td className="num">{r.share === null ? '–' : num(r.share * 100, 1) + '%'}</td>
            <td className="left" style={{ paddingLeft: 22 }} title={r.why ?? undefined}><Pill level={r.indication} />{r.was && r.was !== r.indication && <div className="lab">was {r.was}</div>}</td>
            <td onClick={(e) => e.stopPropagation()}><span className="row" style={{ gap: 4 }}><button className="link" aria-label={`Sell ${r.name}`} onClick={() => start({ symbol: r.symbol, name: r.name, now: r, mode: 'sell' })}>Sell</button><button className="link" aria-label={`Change ${r.name}`} onClick={() => start({ symbol: r.symbol, name: r.name, now: r })}>Change</button></span></td></tr>)}</tbody>
        </table></div>
        <p className="lab" style={{ marginTop: 12 }}>These gains leave out dividends, brokerage and tax. You are told when the indication of a share you own changes. Your portfolio stays on this computer.</p>
      </Card> : <div className="grid c2">
        <Card title="By indication"><Parts items={(Object.entries(p.levels) as [Level, number][]).map(([k, v]) => ({ name: k, value: v, color: levelColor(k) }))} total={t.value} pill /></Card>
        <Card title="By industry"><Parts items={p.industries.map((i) => ({ name: industry(i.name), value: i.value, color: 'var(--q)' }))} total={t.value} /></Card>
        <Card title="By company"><Parts items={p.rows.filter((r) => r.value).map((r) => ({ name: company(r.name), value: r.value!, color: 'var(--v)' }))} total={t.value} /></Card>
        <Card title="Value over time" note="At closing prices" right={p.days.length > 1 && <span className="key"><span><i className="ln" style={{ background: 'var(--acc)' }} />Value</span><span><i className="ln" style={{ background: 'var(--ink2)' }} />You paid</span></span>}>{p.days.length > 1 ? <Lines dates={p.days.map((d) => d.date)} height={240} base="fit" format={(v) => '₹' + num(v, 0)} lines={[{ name: 'Value', end: 'Value', color: 'var(--acc)', values: p.days.map((d) => d.value) }, { name: 'You paid', end: 'You paid', color: 'var(--ink2)', values: p.days.map((d) => d.paid) }]} /> : <p className="lab">This line starts with the next evening update, and grows by one point each trading day.</p>}</Card>
      </div>}
    </>}
  </>
}

/** After a new installation: the shares may still be in a backup. */
function Found() {
  const { data } = useGet<BackupData>('/backup'), copy = data?.files.find((f) => f.counts.shares > 0)
  if (data?.now.shares) return <span>Your {data.now.shares === 1 ? 'share is' : `${data.now.shares} shares are`} saved, and will show here when the app has loaded the list of stocks.</span>
  return copy ? <Link className="btn line" to="/status?tab=backup">A copy from {day(copy.made_at.slice(0, 10))} has {copy.counts.shares} {copy.counts.shares === 1 ? 'share' : 'shares'}. Bring it back?</Link> : null
}

const Parts = ({ items, total, pill }: { items: { name: string; value: number; color: string }[]; total: number; pill?: boolean }) => {
  const most = Math.max(...items.map((i) => i.value), 1)
  return <div className="stack" style={{ marginTop: 6 }}>{items.map((i) => <div key={i.name} style={{ display: 'grid', gridTemplateColumns: 'minmax(96px, 34%) 1fr 54px', gap: 12, alignItems: 'center' }} title={rupees(i.value, 0)}>
    <span className="trim">{pill ? <Pill level={i.name as Level} /> : i.name}</span><div style={{ height: 14, borderRadius: '0 5px 5px 0', width: `${(100 * i.value) / most}%`, minWidth: i.value ? 3 : 0, background: i.color }} /><span className="num b" style={{ textAlign: 'right' }}>{num((100 * i.value) / (total || 1), 0)}%</span></div>)}</div>
}

function OwnForm({ stock, close }: { stock: Picked; close: () => void }) {
  const [mode, setMode] = useState<Mode>(stock.mode ?? 'fix'), now = stock.now, more = mode === 'more', [sure, setSure] = useState(false)
  const remove = useChange(() => call('/portfolio/' + encodeURIComponent(stock.symbol), 'DELETE'))
  const [quantity, setQuantity] = useState(now ? String(now.quantity) : ''), [price, setPrice] = useState(now ? String(Math.round(now.buy_price * 100) / 100) : '')
  const save = useChange(() => { const body = { quantity: Number(quantity), price: Number(price) }; return now && !more ? call('/portfolio/' + encodeURIComponent(stock.symbol), 'PUT', body) : call('/portfolio', 'POST', { symbol: stock.symbol, ...body }) })
  const swap = (m: Mode) => { setMode(m); setSure(false); setQuantity(m === 'more' || !now ? '' : String(now.quantity)); setPrice(m === 'more' || !now ? '' : String(Math.round(now.buy_price * 100) / 100)) }
  const paid = Number(quantity) * Number(price)
  const top = <><h2>{company(stock.name)}</h2>
    {now && <div className="row wrap" style={{ gap: 6 }}>{([['fix', 'Correct the numbers'], ['more', 'I bought more'], ['sell', 'I sold some']] as const).map(([m, text]) => <button key={m} type="button" className={`chip ${mode === m ? 'on' : ''}`} aria-pressed={mode === m} onClick={() => swap(m)}>{text}</button>)}</div>}</>
  if (now && mode === 'sell') return <div className="stack" style={{ gap: 16 }}>{top}<SellForm now={now} close={close} /></div>
  return (
    <form className="stack" style={{ gap: 16 }} onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(undefined, { onSuccess: close }) }}>
      {top}
      <label className="field"><span className="lab">{more ? 'How many more shares' : 'How many shares you own now'}</span><input className="fld num" type="number" min="0.0001" step="any" required autoFocus value={quantity} onChange={(e) => setQuantity(e.target.value)} /></label>
      <label className="field"><span className="lab">{more ? 'Price for these, in ₹' : 'Average buy price in ₹'}</span><input className="fld num" type="number" min="0.0001" step="any" required value={price} onChange={(e) => setPrice(e.target.value)} /></label>
      {paid > 0 && <p className="lab">{more ? 'This purchase' : 'You paid'}: {rupees(paid, 0)}</p>}
      {(save.error ?? remove.error) && <p className="error" role="alert">{(save.error ?? remove.error)!.message}</p>}
      <div className="row"><button className="btn" disabled={save.isPending}>Save</button><button type="button" className="btn line" onClick={close}>Cancel</button></div>
      {now && !more && (sure ? <p className="lab">This deletes the share and keeps no record. If you sold it, use “I sold some”. <button type="button" className="link error" onClick={() => remove.mutate(undefined, { onSuccess: close })}>Yes, delete it</button><button type="button" className="link" onClick={() => setSure(false)}>Keep</button></p>
        : <button type="button" className="link" style={{ justifySelf: 'start', padding: 0 }} onClick={() => setSure(true)}>Added by mistake? Delete this share</button>)}
    </form>
  )
}

function ImportForm({ rows, close }: { rows: Holding[]; close: () => void }) {
  const [found, setFound] = useState<FileResult | null>(null), [problem, setProblem] = useState(''), [busy, setBusy] = useState(false), input = useRef<HTMLInputElement>(null)
  const save = useChange(() => call('/portfolio/import', 'POST', { rows: found!.found }))
  const read = async (f?: File) => {
    if (!f) return
    setBusy(true); setProblem(''); setFound(null)
    try {
      const r = await fetch('/api/portfolio/read-file', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: f }), data = await r.json()
      if (r.ok) setFound(data); else setProblem(data.detail ?? 'That file could not be read.')
    } catch { setProblem('The app is not running. Start it again with start.bat.') }
    setBusy(false)
  }
  const done = () => { if (input.current) input.current.value = ''; setFound(null); setProblem(''); close() }
  return (
    <div className="stack" style={{ gap: 16 }}>
      <h2>Import from your broker</h2>
      <p className="lab">Download your holdings statement from Groww, Zerodha or another broker as an Excel or CSV file, then choose it here. The file is read on this computer only, and it is not kept.</p>
      <input ref={input} type="file" accept=".xlsx,.csv,.txt" aria-label="Holdings file" onClick={(e) => { e.currentTarget.value = '' }} onChange={(e) => read(e.target.files?.[0])} />
      {busy && <p className="lab">Reading the file…</p>}
      {problem && <p className="error" role="alert">{problem}</p>}
      {found && <>
        {found.found.length > 0 ? <div className="scroll" style={{ maxHeight: 260, overflowY: 'auto' }}><table><thead><tr><th>Company</th><th>Shares</th><th>Average buy ₹</th></tr></thead><tbody>{found.found.map((r) => <tr key={r.symbol}><td>{company(r.name)}</td><td className="num">{shares(r.quantity)}</td><td className="num">{num(r.price)}</td></tr>)}</tbody></table></div> : <p>No shares from this file are in the app.</p>}
        <MaybeSold rows={rows} found={found.found} />
        {found.missing.length > 0 && <details><summary>{found.missing.length} not included</summary>{found.missing.map((m) => <p key={m.name + m.why}><b className="b">{m.name}</b>: {m.why}</p>)}</details>}
        {found.found.length > 0 && <p className="lab">Saving replaces the numbers of these {found.found.length} companies. Other shares you added stay as they are.</p>}
      </>}
      {save.error && <p className="error" role="alert">{save.error.message}</p>}
      <div className="row">{found && found.found.length > 0 && <button className="btn" disabled={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: done })}>Save {found.found.length} {found.found.length === 1 ? 'share' : 'shares'}</button>}<button type="button" className="btn line" onClick={done}>Cancel</button></div>
    </div>
  )
}

export const Owned = ({ owned, price }: { owned: { quantity: number; price: number }; price: number | null }) => {
  const made = price === null ? null : (price - owned.price) * owned.quantity
  return <div className="lab" style={{ marginTop: 8 }}>You own {shares(owned.quantity)} at {rupees(owned.price)}{made !== null && <>: <b className={`num ${tone(made)}`}>{gain(made)}</b> ({signed((price! / owned.price - 1) * 100, 1)})</>}</div>
}
