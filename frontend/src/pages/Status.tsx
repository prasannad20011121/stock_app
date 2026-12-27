import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { call, type Named, type Source, type Status as Data, useChange, useStatus, type Weights } from '../api'
import { company, day, moment } from '../format'
import { useTab } from '../parts/Layout'
import { Backup } from './Backup'
import { Card, CountRing, Icon, type IconName, Loading, Problem } from '../parts/ui'

const SOURCES: [keyof Data['sources'], string, string, IconName][] = [['daily', 'Daily prices', 'NSE daily file', 'up'], ['history', 'Price history', 'Yahoo Finance', 'back'], ['financials', 'Company results', 'Yahoo Finance', 'data'], ['events', 'Calendar', 'NSE daily report', 'cal'], ['news', 'News', 'Google News', 'news'], ['backup', 'Backup of your data', 'On this computer', 'shield'], ['live', 'Prices during the day', 'NSE, 1 to 3 minutes behind', 'zap'], ['telegram', 'Phone alerts', 'Telegram bot, optional', 'phone']]

export function Status() {
  const [tab, tabs] = useTab({ data: 'Data', backup: 'Backup', settings: 'Settings' }), { data: s, error, refetch } = useStatus(), update = useChange(() => call('/status/update', 'POST'))
  if (error) return <>{tabs}<Problem error={error} retry={refetch} /></>
  if (!s) return <>{tabs}<Loading /></>
  if (tab === 'backup') return <>{tabs}<Backup /></>
  if (tab === 'settings') return <>{tabs}<div className="grid c2"><Weighting saved={s.weights} /><Keys s={s} /></div></>
  const h = s.health
  return <>
    {tabs}
    <div><div className="head"><h2>Where the data comes from{s.prices_date && <small>Prices up to {day(s.prices_date)}</small>}</h2><button className="btn" disabled={s.update.running || update.isPending} onClick={() => update.mutate()}>{s.update.running ? 'Updating…' : 'Update now'}</button></div>
      <div className="grid c4">{SOURCES.map(([key, name, from, icon]) => <Tile key={key} name={name} from={key === 'live' && s.sources.live.from === 'upstox' ? 'Upstox, live' : from} icon={icon} s={s.sources[key]} />)}</div></div>
    <div className="grid c2">
      <Card title="Data health"><div className="row wrap" style={{ gap: 30, marginTop: 6, alignItems: 'flex-start' }}><CountRing value={h.rated} total={h.total} label="stocks" /><div className="stack" style={{ flex: 1, minWidth: 230 }}><p>have enough data for an indication.{h.smaller > 0 && <span className="lab"> {h.smaller.toLocaleString('en-IN')} of them are smaller companies outside the Nifty 500, and {h.thin.toLocaleString('en-IN')} hardly trade, so they are never better than Neutral.</span>}</p>
        <Check name="Results older than 6 months" list={h.old_results} about="Yahoo has no newer results for these, so their Quality and Valuation may be out of date." />
        <Check name="Missing company results" list={h.no_results} about="These have no Quality score." />
        <Check name="Price history corrected" list={h.repaired} about="These had a demerger, or a split that was missing from part of the history. Older prices were scaled so it does not look like a gain or a loss." />
      </div></div></Card>
      <Weighting saved={s.weights} />
    </div>
  </>
}

function Tile({ name, from, icon, s }: { name: string; from: string; icon: IconName; s: Source }) {
  const off = s.on === false, never = !s.ok_at && !s.error
  const word = off ? 'Not set up' : s.error ? '! Problem' : never ? (s.on ? 'Ready' : 'Not used yet') : '✓ Working'
  return <Card><span className="tile" style={{ color: 'var(--ink)' }}><Icon name={icon} size={22} /></span><div className="b" style={{ fontSize: 16, marginTop: 14 }}>{name}</div><div className="lab">{from}</div><div className={`num b ${off || never ? 'lab' : s.error ? 'down' : 'up'}`} style={{ marginTop: 14 }}>{word}</div><div className="lab">{off ? 'See Settings' : s.error ?? (s.ok_at ? moment(s.ok_at) : '')}</div></Card>
}

const Check = ({ name, list, about }: { name: string; list: Named[]; about: string }) => (
  <div style={{ borderTop: '1px solid var(--line)', paddingTop: 12 }}><div className="row spread"><span>{name}</span><span className="num b" style={{ fontSize: 18 }}>{list.length}</span></div>
    {list.length > 0 && <details><summary>Show</summary><p className="lab">{about}</p><p>{list.slice(0, 60).map((x, i) => <span key={x.symbol}>{i > 0 && ', '}<Link to={'/stock/' + encodeURIComponent(x.symbol)}>{company(x.name)}</Link></span>)}{list.length > 60 && ` and ${list.length - 60} more`}</p></details>}</div>
)

const PARTS: [keyof Weights, string, string, string][] = [['momentum', 'Momentum', 'price trend', 'var(--m)'], ['quality', 'Quality', 'company strength', 'var(--q)'], ['valuation', 'Valuation', 'cheap or costly', 'var(--v)']]
const NORMAL: Weights = { momentum: 40, quality: 35, valuation: 25 }

function Weighting({ saved }: { saved: Weights }) {
  const [w, setW] = useState(saved), key = JSON.stringify(saved), save = useChange((v: Weights) => call('/settings/weights', 'PUT', v))
  useEffect(() => setW(JSON.parse(key)), [key])
  /** Moving one slider shares the rest between the other two, so the total is always 100. */
  const move = (k: keyof Weights, value: number) => {
    const [a, b] = PARTS.map((p) => p[0]).filter((p) => p !== k), rest = 100 - value, sum = w[a] + w[b]
    const first = Math.round(sum ? (rest * w[a]) / sum : rest / 2)
    setW({ ...w, [k]: value, [a]: first, [b]: rest - first })
  }
  const same = (x: Weights) => PARTS.every(([k]) => x[k] === w[k])
  return (
    <Card title="How the overall score is made">
      <div className="grid" style={{ gap: 20, marginTop: 14 }}>{PARTS.map(([k, name, about, color]) => <label key={k}><span className="row spread"><span>{name} <span className="lab">{about}</span></span><span className="num b" style={{ fontSize: 20 }}>{w[k]}%</span></span><input type="range" min="0" max="100" step="5" value={w[k]} style={{ ['--c' as string]: color }} onChange={(e) => move(k, Number(e.target.value))} /></label>)}</div>
      <div className="row wrap" style={{ marginTop: 20 }}><button className="btn" disabled={same(saved) || save.isPending} onClick={() => save.mutate(w)}>{save.isPending ? 'Saving…' : 'Save'}</button><button className="btn line" disabled={same(NORMAL)} onClick={() => setW(NORMAL)}>Reset</button><span className="lab">The three always add up to 100%.</span></div>
      {save.error && <p className="error" role="alert" style={{ marginTop: 10 }}>{save.error.message}</p>}
    </Card>
  )
}

const Keys = ({ s }: { s: Data }) => (
  <Card title="Your keys"><p className="lab">Keys live in the file named .env in the app folder. They are never shown here. Restart the app after you change that file.</p>
    <div className="stack" style={{ marginTop: 18, gap: 16 }}>{([['live', 'Live prices every 5 seconds', 'Optional. Upstox, UPSTOX_TOKEN'], ['telegram', 'Phone alerts', 'Telegram, TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID'], ['online', 'Online page', 'Streamlit, set up with publish.bat']] as const).filter(([k]) => k !== 'online' || s.sources.online.available).map(([k, name, about]) => <div key={k} className="row spread"><div><div className="b">{name}</div><div className="lab">{about}</div>{k === 'online' && s.sources.online.on && <div className={s.sources.online.error ? 'error' : 'lab'}>{s.sources.online.error ?? (s.sources.online.ok_at ? `Last upload ${moment(s.sources.online.ok_at)}` : 'Not uploaded yet')}</div>}</div><span className={`num b ${(k === 'live' ? s.sources.live.key : s.sources[k].on) ? 'up' : 'lab'}`}>{(k === 'live' ? s.sources.live.key : s.sources[k].on) ? '✓ Added' : 'Not added'}</span></div>)}</div>
  </Card>
)
