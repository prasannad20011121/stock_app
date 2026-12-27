import type { CompanyEvent } from '../api'
import { company, rupees, weekday } from '../format'
import { useOpen } from './ui'

export type Group = 'results' | 'dividend' | 'split' | 'other'
export const GROUPS: Record<Group, { name: string; many: string; color: string }> = {
  results: { name: 'Results', many: 'Results', color: 'var(--q)' }, dividend: { name: 'Dividend', many: 'Dividends', color: 'var(--v)' },
  split: { name: 'Split or bonus', many: 'Splits and bonus', color: 'var(--m)' }, other: { name: 'Other', many: 'Other', color: 'var(--neutral)' },
}
export const groupOf = (kind: string): Group => (kind === 'results' || kind === 'dividend' ? kind : kind === 'split' || kind === 'bonus' ? 'split' : 'other')

/** Local date as 2026-12-27, without the time zone moving it to the day before. */
export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export function when(s: string, today = iso(new Date())) {
  const days = Math.round((Date.parse(s) - Date.parse(today)) / 864e5)
  return days === 0 ? 'Today' : days === 1 ? 'Tomorrow' : days === -1 ? 'Yesterday' : weekday(s)
}

export const Tag = ({ kind }: { kind: string }) => { const g = GROUPS[groupOf(kind)]; return <span className="tag"><i style={{ background: g.color }} aria-hidden />{g.name}</span> }

/** One line per event. Set dated for lists that mix days, and named for lists that mix companies. */
export function EventRows({ events, dated, named }: { events: CompanyEvent[]; dated?: boolean; named?: boolean }) {
  const open = useOpen()
  return <div className="events">{events.map((e) => <div key={e.symbol + e.date + e.title} className={dated ? 'dated' : ''}>
    {dated && <span className="num b">{when(e.date)}</span>}
    <Tag kind={e.kind} />
    <div style={{ minWidth: 0 }}>
      {named && <button className="b name" onClick={() => open(e.symbol)}>{company(e.name)}</button>}{named && (e.owned || e.watched) && <span className="mine">{e.owned ? 'You own this' : 'Watching'}</span>}
      <div className={named ? '' : 'b'}>{e.title}</div>{e.detail && <div className="lab">{e.detail}</div>}
      {e.cash !== null && <div className="up b">About {rupees(e.cash, e.cash < 100 ? 2 : 0)} for the shares you own, before tax</div>}
    </div>
  </div>)}</div>
}
