import { type FormEvent, useRef, useState } from 'react'
import { call, type HistoryData, type Holding, type Named, type PortfolioData, useChange, useGet } from '../api'
import { company, day, gain, num, shares, tone } from '../format'
import { iso } from '../parts/events'
import { Search } from '../parts/Search'
import { Card, Change, Icon, Loading, Problem, useOpen } from '../parts/ui'

const Amount = ({ value }: { value: number }) => <span className={`num b ${tone(value)}`}>{gain(value)}</span>
const Field = ({ label, value, set, type = 'number', hint, focus }: { label: string; value: string; set: (v: string) => void; type?: 'number' | 'date'; hint?: string; focus?: boolean }) => (
  <label className="field"><span className="lab">{label}</span><input className="fld num" type={type} required autoFocus={focus} placeholder={hint} value={value} onChange={(e) => set(e.target.value)} {...(type === 'date' ? { max: iso(new Date()), min: '1990-01-01' } : { min: '0.0001', step: 'any' })} /></label>
)

/** Everything already finished: sold shares, dividends, and what it all adds up to. */
export function History({ total }: { total: PortfolioData['total'] }) {
  const { data: d, error, refetch } = useGet<HistoryData>('/portfolio/history'), open = useOpen()
  const undo = useChange((id: number) => call('/portfolio/sales/' + id, 'DELETE')), hide = useChange((id: number) => call('/portfolio/dividends/' + id, 'DELETE'))
  const [adding, setAdding] = useState<'sale' | 'dividend' | null>(null), [asked, setAsked] = useState(''), dialog = useRef<HTMLDialogElement>(null)
  const start = (what: 'sale' | 'dividend') => { setAdding(what); dialog.current?.showModal() }
  if (error) return <Problem error={error} retry={refetch} />
  if (!d) return <Loading />
  const problem = undo.error ?? hide.error
  const sure = (key: string, word: string, done: () => void) => asked === key ? <span className="row" style={{ gap: 4, justifyContent: 'flex-end' }}><button className="link error" onClick={() => { done(); setAsked('') }}>Yes, {word}</button><button className="link" onClick={() => setAsked('')}>Keep</button></span>
    : <button className="link" onClick={() => setAsked(key)}>{word[0].toUpperCase() + word.slice(1)}</button>
  const name = (r: { symbol: string; name: string }) => <button className="b" style={{ padding: 0, textAlign: 'left' }} title={r.name} onClick={() => open(r.symbol)}>{company(r.name)}</button>
  return <>
    <dialog ref={dialog} onClose={() => setAdding(null)} aria-label="Add to the record">{adding && <OldForm key={adding} what={adding} close={() => dialog.current?.close()} />}</dialog>
    <div className="grid c4">
      <Card className="hero"><div className="lab">All together</div><div className={`big ${tone(total.all)}`} style={{ fontSize: 38 }}>{gain(total.all)}</div><span className="lab">before tax and brokerage</span></Card>
      {([['Shares you own now', total.gain, 'not sold yet, so it still moves'], ['Sold shares', total.sold, `${d.sales.length} ${d.sales.length === 1 ? 'sale' : 'sales'}`], ['Dividends', total.dividends, `${d.dividends.length} ${d.dividends.length === 1 ? 'payment' : 'payments'}`]] as const).map(([title, value, note]) => (
        <Card key={title}><div className="lab">{title}</div><div className={`num b ${tone(value)}`} style={{ fontSize: 31, lineHeight: 1.25 }}>{gain(value)}</div><span className="lab">{note}</span></Card>))}
    </div>
    {problem && <p className="error" role="alert">{problem.message}</p>}
    <Card title="Sold shares" right={<button className="btn line" onClick={() => start('sale')}><Icon name="plus" size={16} />Add an older sale</button>}>
      {!d.sales.length ? <p className="lab">Nothing sold yet. When you sell, press <b>Sell</b> next to the share on the My shares tab.</p> : <div className="scroll"><table>
        <thead><tr><th>Company</th><th>Sold on</th><th>Shares</th><th>Average buy ₹</th><th>Sold at ₹</th><th>Profit or loss</th><th /></tr></thead>
        <tbody>{d.sales.map((s) => <tr key={s.id}><td>{name(s)}</td><td>{day(s.date)}</td><td className="num">{shares(s.quantity)}</td><td className="num">{num(s.buy_price)}</td><td className="num">{num(s.price)}</td><td><div><Amount value={s.profit} /></div><Change value={s.profit_pct} digits={1} /></td>
          <td>{sure('sale' + s.id, s.from_list ? 'undo' : 'delete', () => undo.mutate(s.id))}</td></tr>)}</tbody></table></div>}
      {d.sales.length > 0 && <p className="lab" style={{ marginTop: 12 }}>Undo puts the shares back in your list. For your tax return, use your broker's report: tax counts the shares you bought first as sold first, not the average price.</p>}
    </Card>
    <div className="grid wide-left">
      <Card title="Dividends" right={<button className="btn line" onClick={() => start('dividend')}><Icon name="plus" size={16} />Add a dividend</button>}>
        {!d.dividends.length ? <p className="lab">No dividends yet.</p> : <div className="scroll"><table>
          <thead><tr><th>Company</th><th>Dividend day</th><th>Shares</th><th>A share ₹</th><th>Total</th><th /></tr></thead>
          <tbody>{d.dividends.map((r) => <tr key={r.id}><td>{name(r)}</td><td>{day(r.date)}</td><td className="num">{r.quantity === null ? '–' : shares(r.quantity)}</td><td className="num">{num(r.per_share)}</td><td className="num b up">{gain(r.total)}</td><td>{sure('dividend' + r.id, 'remove', () => hide.mutate(r.id))}</td></tr>)}</tbody></table></div>}
        <p className="lab" style={{ marginTop: 12 }}>The app counts a dividend by itself when its day comes and you already have the share in your list. Companies normally pay within about 30 days after that. Add dividends from before you used the app yourself.</p>
      </Card>
      <Card title="By financial year" note="April to March">{!d.years.length ? <p className="lab">This fills in with your first sale or dividend.</p> : <div className="scroll"><table>
        <thead><tr><th>Year</th><th>Sold shares</th><th>Dividends</th><th>Together</th></tr></thead>
        <tbody>{d.years.map((y) => <tr key={y.name}><td className="num b">{y.name}</td><td><Amount value={y.sold} /></td><td><Amount value={y.dividends} /></td><td><Amount value={y.sold + y.dividends} /></td></tr>)}</tbody></table></div>}</Card>
    </div>
  </>
}

/** Part of the share's own form: takes shares out of the list and keeps the profit or loss. */
export function SellForm({ now, close }: { now: Holding; close: () => void }) {
  const [quantity, setQuantity] = useState(String(now.quantity)), [price, setPrice] = useState(''), [date, setDate] = useState(iso(new Date()))
  const save = useChange(() => call(`/portfolio/${encodeURIComponent(now.symbol)}/sell`, 'POST', { quantity: Number(quantity), price: Number(price), date }))
  const left = now.quantity - Number(quantity), profit = Number(quantity) * (Number(price) - now.buy_price)
  return (
    <form className="stack" style={{ gap: 16 }} onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(undefined, { onSuccess: close }) }}>
      <Field label={`How many you sold (you have ${shares(now.quantity)})`} value={quantity} set={setQuantity} />
      <Field label="Price you sold at, in ₹" value={price} set={setPrice} hint={now.price === null ? undefined : `The last price is ${num(now.price)}`} focus />
      <Field label="Day you sold" value={date} set={setDate} type="date" />
      {Number(price) > 0 && Number(quantity) > 0 && <p>{profit >= 0 ? 'Profit' : 'Loss'}: <Amount value={profit} /> <span className="lab">{left > 1e-6 ? `You keep ${shares(Math.round(left * 1000) / 1000)}.` : left < -1e-6 ? 'That is more than you have.' : 'You sold all of them.'}</span></p>}
      {save.error && <p className="error" role="alert">{save.error.message}</p>}
      <div className="row"><button className="btn" disabled={save.isPending || left < -1e-6}>Save the sale</button><button type="button" className="btn line" onClick={close}>Cancel</button></div>
      <p className="lab">This only keeps a record in the app. It does not sell anything at your broker.</p>
    </form>
  )
}

/** Sales and dividends from before the app was used. */
function OldForm({ what, close }: { what: 'sale' | 'dividend'; close: () => void }) {
  const [stock, setStock] = useState<Named | null>(null), [quantity, setQuantity] = useState(''), [bought, setBought] = useState(''), [price, setPrice] = useState(''), [total, setTotal] = useState(''), [date, setDate] = useState('')
  const save = useChange(() => what === 'sale' ? call('/portfolio/sales', 'POST', { symbol: stock!.symbol, quantity: Number(quantity), buy_price: Number(bought), price: Number(price), date }) : call('/portfolio/dividends', 'POST', { symbol: stock!.symbol, total: Number(total), date }))
  const title = what === 'sale' ? 'Add an older sale' : 'Add a dividend'
  if (!stock) return <div className="stack" style={{ minHeight: 300, alignContent: 'start' }}><h2>{title}</h2><p className="lab">{what === 'sale' ? 'For shares you sold before you used this app. It does not change the shares in your list.' : 'For dividends the app did not count by itself.'}</p><Search placeholder="Which company?" onPick={setStock} autoFocus /><button className="btn line" style={{ justifySelf: 'start' }} onClick={close}>Cancel</button></div>
  return (
    <form className="stack" style={{ gap: 16 }} onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(undefined, { onSuccess: close }) }}>
      <h2>{company(stock.name)}</h2>
      {what === 'sale' ? <><Field label="How many you sold" value={quantity} set={setQuantity} focus /><Field label="Average buy price in ₹" value={bought} set={setBought} /><Field label="Price you sold at, in ₹" value={price} set={setPrice} /></> : <Field label="Total you received, in ₹" value={total} set={setTotal} focus />}
      <Field label={what === 'sale' ? 'Day you sold' : 'Day of the dividend'} value={date} set={setDate} type="date" />
      {what === 'sale' && Number(quantity) > 0 && Number(bought) > 0 && Number(price) > 0 && <p>Profit or loss: <Amount value={Number(quantity) * (Number(price) - Number(bought))} /></p>}
      {save.error && <p className="error" role="alert">{save.error.message}</p>}
      <div className="row"><button className="btn" disabled={save.isPending}>Save</button><button type="button" className="btn line" onClick={close}>Cancel</button></div>
    </form>
  )
}

/** After reading a broker's file: shares that are gone or fewer were probably sold, and their profit would be lost. */
export function MaybeSold({ rows, found }: { rows: Holding[]; found: { symbol: string; quantity: number }[] }) {
  const inFile = new Map(found.map((f) => [f.symbol, f.quantity])), fewer = rows.filter((r) => (inFile.get(r.symbol) ?? 0) < r.quantity - 1e-6)
  if (!fewer.length || !found.length) return null
  return <p className="card warn" style={{ padding: '12px 14px' }}><b className="b">Did you sell some?</b> The file has fewer shares than your list, or none, for {fewer.slice(0, 5).map((r) => company(r.name)).join(', ')}{fewer.length > 5 && ` and ${fewer.length - 5} more`}. If you sold them, cancel and press <b>Sell</b> on each one first, so your profit or loss is kept.</p>
}
