import { useEffect, useRef, useState } from 'react'
import { type AlertRule, call, type Named, type SentAlert, useChange, useGet, useLive, useStatus, type Watched } from '../api'
import { company, moment, num, rupees } from '../format'
import { Spark } from '../parts/charts'
import { useTab } from '../parts/Layout'
import { Search } from '../parts/Search'
import { Card, Change, Company, Icon, Loading, Logo, Pill, Problem, Switch, useOpen } from '../parts/ui'
import { AlertForm } from './Stock'

export function Watchlist() {
  const [tab, tabs] = useTab({ stocks: 'My stocks', alerts: 'Alerts', history: 'History' })
  const list = useGet<Watched[]>('/watchlist'), alerts = useGet<{ rules: AlertRule[]; sent: SentAlert[] }>('/alerts'), { data: status } = useStatus()
  const live = useLive((list.data ?? []).map((s) => s.symbol)), open = useOpen()
  const add = useChange((symbol: string) => call('/watchlist/' + encodeURIComponent(symbol), 'PUT')), remove = useChange((symbol: string) => call('/watchlist/' + encodeURIComponent(symbol), 'DELETE'))
  const seen = useChange(() => call('/status/alerts-seen', 'POST')), unread = status?.unread_alerts ?? 0
  useEffect(() => { if (tab === 'history' && unread > 0 && !seen.isPending) seen.mutate() }, [tab, unread])
  const error = list.error ?? alerts.error
  if (error) return <>{tabs}<Problem error={error} retry={() => { list.refetch(); alerts.refetch() }} /></>
  if (!list.data || !alerts.data) return <>{tabs}<Loading /></>
  const { rules, sent } = alerts.data, phone = status?.sources.telegram.on
  const now = !live?.enabled ? 'Closing prices' : live.error ? live.error : !live.market_open ? 'Market is closed' : live.source === 'upstox' ? 'Live, every 5 seconds' : 'NSE prices, 1 to 3 minutes behind'
  if (tab === 'history') return <>{tabs}<Card title="Alerts sent" note="Newest first"><Timeline sent={sent} full /></Card></>
  if (tab === 'alerts') return <>{tabs}<div className="grid side-right"><Rules rules={rules} /><Phone sent={sent} on={phone} /></div></>
  return <>
    {tabs}
    <Card title="My watchlist" right={<span className="row wrap"><span className={`live ${live?.enabled && live.market_open && !live.error ? '' : 'off'}`}>{now}</span><Search placeholder="Add a stock" onPick={(s) => add.mutate(s.symbol)} /></span>}>
      {!list.data.length ? <div className="empty"><b>No stocks yet</b><span>Search above to add one, or press Watch on any stock page. You will be told when its indication changes.</span></div> : <div className="scroll"><table>
        <thead><tr><th>Company</th><th className="left">Last 3 months</th><th>Price ₹</th><th>Today</th><th className="left" style={{ paddingLeft: 30 }}>Before</th><th className="left">Now</th><th className="left">My note</th><th /></tr></thead>
        <tbody>{list.data.map((s) => { const q = live?.prices[s.symbol]; return <tr key={s.symbol} className="go" onClick={() => open(s.symbol)}>
          <td><button style={{ textAlign: 'left' }} onClick={(e) => { e.stopPropagation(); open(s.symbol) }}><Company s={s} /></button></td><td><Spark values={s.spark} up={!!s.spark && s.spark[s.spark.length - 1] >= s.spark[0]} width={150} /></td><td className="num">{num(q?.price ?? s.price)}</td><td><Change value={q ? q.change_pct : s.change_pct} /></td>
          <td className="left" style={{ paddingLeft: 30 }}><Pill level={s.was} /></td><td className="left"><Pill level={s.indication} /></td><td className="left" onClick={(e) => e.stopPropagation()}><Note s={s} /></td><td onClick={(e) => e.stopPropagation()}><button className="link" aria-label={`Remove ${s.name}`} onClick={() => remove.mutate(s.symbol)}>Remove</button></td></tr> })}</tbody>
      </table></div>}
      {(add.error || remove.error) && <p className="error">{(add.error ?? remove.error)!.message}</p>}
    </Card>
    <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))' }}><Rules rules={rules} /><Card title="Alerts sent"><Timeline sent={sent.slice(0, 4)} /></Card><Phone sent={sent} on={phone} /></div>
  </>
}

function Note({ s }: { s: Watched }) {
  const [text, setText] = useState(s.note), save = useChange((note: string) => call('/watchlist/' + encodeURIComponent(s.symbol), 'PUT', { note }))
  return <input className="fld" style={{ width: 190 }} aria-label={`Note for ${s.name}`} placeholder="Add a note" maxLength={200} value={text} onChange={(e) => setText(e.target.value)} onBlur={() => text !== s.note && save.mutate(text)} onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
}

const what = (r: AlertRule) => (r.kind === 'indication' ? 'Indication changes' : `Price goes ${r.kind === 'price_above' ? 'above' : 'below'} ${rupees(r.level)}`)
function Rules({ rules }: { rules: AlertRule[] }) {
  const flip = useChange((v: { id: number; enabled: boolean }) => call('/alerts/' + v.id, 'PATCH', { enabled: v.enabled })), remove = useChange((id: number) => call('/alerts/' + id, 'DELETE'))
  const dialog = useRef<HTMLDialogElement>(null), [stock, setStock] = useState<Named | null>(null), close = () => { dialog.current?.close(); setStock(null) }
  const all = useChange(() => call('/alerts', 'POST', { kind: 'indication' }))
  return (
    <Card title="My alerts">
      <div className="stack" style={{ gap: 17 }}>{rules.map((r) => <div key={r.id} className="row spread"><div><div className="b">{r.symbol ? company(r.name ?? r.symbol) : 'My watchlist and portfolio'}</div><div className="lab">{what(r)}</div></div><span className="row"><button className="link" onClick={() => remove.mutate(r.id)}>Delete</button><Switch on={!!r.enabled} label={`${r.symbol ?? 'My watchlist and portfolio'}: ${what(r)}`} onChange={(enabled) => flip.mutate({ id: r.id, enabled })} /></span></div>)}</div>
      {!rules.length && <p className="lab">You have no alerts.</p>}
      <div className="row wrap" style={{ marginTop: 20 }}><button className="btn line" onClick={() => dialog.current?.showModal()}><Icon name="bell" size={16} />New alert</button>{!rules.some((r) => r.kind === 'indication' && !r.symbol) && <button className="btn line" onClick={() => all.mutate()}>Follow my watchlist and portfolio</button>}</div>
      <dialog ref={dialog} onClose={() => setStock(null)} aria-label="New alert">{stock ? <AlertForm symbol={stock.symbol} price={null} close={close} /> : <div className="stack" style={{ minHeight: 300, alignContent: 'start' }}><h2>Which stock?</h2><Search onPick={setStock} /><button className="btn line" style={{ justifySelf: 'start' }} onClick={close}>Cancel</button></div>}</dialog>
    </Card>
  )
}

const DELIVERY: Record<string, string> = { sent: 'Sent to Telegram', failed: 'Telegram did not accept it', 'app only': 'Shown in the app only', sending: 'Not confirmed by Telegram' }
const Timeline = ({ sent, full }: { sent: SentAlert[]; full?: boolean }) => sent.length ? <div className="timeline">{sent.map((a) => <div key={a.id}><i style={{ background: `var(--${a.tone})` }} /><div><div className="b">{a.title}</div>{full && <div style={{ whiteSpace: 'pre-line', margin: '4px 0' }}>{a.message}</div>}<div className="lab">{moment(a.sent_at)}{full && ` · ${DELIVERY[a.delivery] ?? a.delivery}`}</div></div></div>)}</div> : <p className="lab">Nothing yet. Alerts appear here when an indication changes or a price crosses your level.</p>

function Phone({ sent, on }: { sent: SentAlert[]; on?: boolean }) {
  const last = sent[0], test = useChange(() => call('/status/test-telegram', 'POST'))
  return (
    <div className="grid" style={{ gap: 12, justifyItems: 'center', alignContent: 'start' }}>
      <div className="phone"><div>
        <div className="row" style={{ gap: 10, paddingBottom: 13, borderBottom: '1px solid rgba(8,40,48,.14)' }}><Logo /><div><div className="b">Stock Analyser</div><div className="lab">{on ? 'Telegram bot' : 'Example message'}</div></div></div>
        <div className="bubble">{last ? <><b className="b">{last.title}</b>{'\n\n' + last.message}</> : <><b className="b">▲ Your stock is now Positive</b>{'\n\nIt was Neutral before.\nPrice and score are shown here, with the reasons for the change.'}</>}</div>
      </div></div>
      {on ? <button className="btn line small" disabled={test.isPending} onClick={() => test.mutate()}>{test.isSuccess ? 'Test message sent' : 'Send a test message'}</button> : <p className="lab" style={{ maxWidth: 290, textAlign: 'center' }}>Phone alerts are off. The README explains how to connect your free Telegram bot.</p>}
      {test.error && <p className="error" style={{ maxWidth: 290 }}>{test.error.message}</p>}
    </div>
  )
}
