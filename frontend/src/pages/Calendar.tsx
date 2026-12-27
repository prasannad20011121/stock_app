import { useMemo, useState } from 'react'
import { call, type CalendarData, type CalendarEvent, useChange, useGet, useStatus } from '../api'
import { day, weekday } from '../format'
import { EventRows, type Group, groupOf, GROUPS, iso, when } from '../parts/events'
import { Card, Icon, Loading, Problem, Switch } from '../parts/ui'

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const FIRST = 8 // events shown for one day before "Show all"

export function Calendar() {
  const [stocks, setStocks] = useState<'nifty500' | 'all'>('nifty500'), [group, setGroup] = useState<Group | null>(null), [picked, setPicked] = useState<string | null>(null), [days, setDays] = useState(5)
  const { data: d, error, refetch } = useGet<CalendarData>('/events?stocks=' + stocks, 60000), { data: status } = useStatus()
  const remind = useChange((on: boolean) => call('/events/reminders', 'PUT', { on }))
  const shown = useMemo(() => (d?.events ?? []).filter((e) => !group || groupOf(e.kind) === group), [d, group])
  const byDay = useMemo(() => { const m = new Map<string, CalendarEvent[]>(); shown.forEach((e) => m.set(e.date, [...(m.get(e.date) ?? []), e])); return m }, [shown])
  if (error) return <Problem error={error} retry={refetch} />
  if (!d) return <><Loading /><Loading /></>
  if (!d.read) return <div className="card empty"><b>Reading NSE's event files</b><span>{status?.update.running ? 'This takes about 2 minutes the first time. The calendar fills in by itself.' : 'The first dates arrive with the next update. You can start it on the Data status page.'}</span></div>
  const mine = d.events.filter((e) => (e.owned || e.watched) && e.date >= d.today), ahead = [...byDay.keys()].filter((k) => k >= d.today)
  const list = picked ? [picked] : ahead.slice(0, days)
  return <>
    <Card title="Your shares" note="that you own or watch" right={<span className="row"><span className="lab">Remind me the evening before</span><Switch on={d.reminders} label="Remind me the evening before" onChange={(on) => remind.mutate(on)} /></span>}>
      {mine.length ? <EventRows events={mine} dated named /> : <p className="lab">No dates are announced yet for the shares you own or watch. Most companies announce their results date about a week before, and large ones a few weeks before.</p>}
    </Card>
    <div className="row wrap" style={{ gap: 8 }}>
      {([['nifty500', 'Nifty 500'], ['all', 'Every NSE stock']] as const).map(([k, name]) => <button key={k} className={`chip ${stocks === k ? 'on' : ''}`} aria-pressed={stocks === k} onClick={() => setStocks(k)}>{name}</button>)}
      <span style={{ width: 14 }} />
      <button className={`chip ${group ? '' : 'on'}`} aria-pressed={!group} onClick={() => setGroup(null)}>All events</button>
      {(Object.keys(GROUPS) as Group[]).map((g) => <button key={g} className={`chip ${group === g ? 'on' : ''}`} aria-pressed={group === g} onClick={() => setGroup(g)}>{GROUPS[g].many}</button>)}
    </div>
    <div className="grid cal-side">
      <Month byDay={byDay} today={d.today} picked={picked} pick={(k) => setPicked(k === picked ? null : k)} />
      <Card title={picked ? when(picked, d.today) : 'Coming up'} note={picked && when(picked, d.today) !== weekday(picked) ? weekday(picked) : undefined} right={picked && <button className="link" onClick={() => setPicked(null)}>Show all days</button>}>
        {list.length === 0 && <p className="lab">No events are announced yet{group ? ' of this kind' : ''}.</p>}
        <div className="stack" style={{ gap: 24 }}>{list.map((k) => <Day key={k + stocks + group} title={picked ? null : when(k, d.today)} date={k} events={byDay.get(k) ?? []} />)}</div>
        {!picked && ahead.length > days && <button className="btn line" style={{ marginTop: 20 }} onClick={() => setDays(days + 10)}>Show more days</button>}
      </Card>
    </div>
    <p className="lab">From NSE's daily files, up to {day(d.read)}. New dates arrive each evening. NSE lists dividends, splits and bonus shares only a few days ahead, so more will appear here. Companies can change a date, so check their notice before you act on it.</p>
  </>
}

function Day({ title, date, events }: { title: string | null; date: string; events: CalendarEvent[] }) {
  const [all, setAll] = useState(false)
  return <section>
    {title && <h3 className="day">{title}{title !== weekday(date) && <small>{weekday(date)}</small>}<small>{events.length} {events.length === 1 ? 'event' : 'events'}</small></h3>}
    {events.length ? <EventRows events={all ? events : events.slice(0, FIRST)} named /> : <p className="lab">Nothing is announced for this day.</p>}
    {!all && events.length > FIRST && <button className="link" style={{ marginTop: 8 }} onClick={() => setAll(true)}>Show all {events.length}</button>}
  </section>
}

function Month({ byDay, today, picked, pick }: { byDay: Map<string, CalendarEvent[]>; today: string; picked: string | null; pick: (day: string) => void }) {
  const [ahead, setAhead] = useState(0), start = new Date(Number(today.slice(0, 4)), Number(today.slice(5, 7)) - 1 + ahead, 1)
  const last = [...byDay.keys()].reduce((a, b) => (b > a ? b : a), today), more = iso(new Date(start.getFullYear(), start.getMonth() + 1, 1)) <= last
  const blanks = (start.getDay() + 6) % 7, count = new Date(start.getFullYear(), start.getMonth() + 1, 0).getDate()
  return (
    <Card title={`${MONTHS[start.getMonth()]} ${start.getFullYear()}`} right={<span className="row" style={{ gap: 6 }}>
      <button className="icon-btn" aria-label="Earlier month" disabled={!ahead} onClick={() => setAhead(ahead - 1)}><Icon name="prev" /></button><button className="icon-btn" aria-label="Next month" disabled={!more} onClick={() => setAhead(ahead + 1)}><Icon name="next" /></button></span>}>
      <div className="month">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((n) => <span key={n} className="lab">{n}</span>)}
        {Array.from({ length: blanks }, (_, i) => <span key={'b' + i} />)}
        {Array.from({ length: count }, (_, i) => {
          const k = iso(new Date(start.getFullYear(), start.getMonth(), i + 1)), events = byDay.get(k) ?? [], mine = events.filter((e) => e.owned || e.watched).length
          const groups = (Object.keys(GROUPS) as Group[]).filter((g) => events.some((e) => groupOf(e.kind) === g))
          return <button key={k} className={`${k === today ? 'today' : ''} ${k === picked ? 'on' : ''} ${k < today ? 'past' : ''}`} aria-pressed={k === picked} disabled={!events.length} onClick={() => pick(k)} aria-label={`${weekday(k)}, ${events.length} ${events.length === 1 ? 'event' : 'events'}${mine ? `, ${mine} of yours` : ''}`}>
            <span className="num b">{i + 1}</span>{mine > 0 && <span className="star" aria-hidden>★</span>}
            <span className="n num">{events.length || ''}</span><span className="dots" aria-hidden>{groups.map((g) => <i key={g} style={{ background: GROUPS[g].color }} />)}</span></button>
        })}
      </div>
      <div className="key" style={{ marginTop: 16 }}>{(Object.keys(GROUPS) as Group[]).map((g) => <span key={g}><i style={{ background: GROUPS[g].color }} />{GROUPS[g].name}</span>)}<span><b style={{ color: 'var(--acc)' }}>★</b>Your shares</span></div>
    </Card>
  )
}
