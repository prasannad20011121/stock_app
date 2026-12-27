import { type ReactNode, useId } from 'react'
import { useNavigate } from 'react-router-dom'
import type { Brief, Indication } from '../api'
import { company, DASH, industry, signed } from '../format'

const ICONS = {
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z', filter: 'M3 5h18l-7 8v6l-4 2v-8z', back: 'M3 12a9 9 0 1 0 3-6.7M3 4v5h5M12 7v5l4 2',
  star: 'M12 3l2.8 5.8 6.2.9-4.5 4.4 1.1 6.3L12 17.4 6.4 20.4l1.1-6.3L3 9.7l6.2-.9z', data: 'M4 6c0-4 16-4 16 0s-16 4-16 0v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0',
  search: 'M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0zM16 16l5 5', bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4', moon: 'M20 14A8.5 8.5 0 1 1 10 4a7 7 0 0 0 10 10z',
  sun: 'M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2', plus: 'M12 5v14M5 12h14', up: 'M3 17l6-6 4 4 8-9M15 6h6v6',
  shield: 'M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z', truck: 'M3 7h11v9H3zM14 10h4l3 3v3h-7zM7 19a1.5 1.5 0 1 0 0-3M17 19a1.5 1.5 0 1 0 0-3', peak: 'M3 20l6-12 4 7 2-3 6 8z',
  dip: 'M3 6l6 7 4-4 8 9M21 12v6h-6', phone: 'M7 2h10v20H7zM11 19h2', news: 'M4 4h16v16H4zM8 8h8M8 12h8M8 16h5', zap: 'M13 2L4 14h7l-1 8 9-12h-7z', close: 'M6 6l12 12M18 6L6 18', bag: 'M3 8h18v12H3zM8 8V5h8v3M3 13h18', cal: 'M4 5h16v16H4zM4 10h16M8 2v5M16 2v5', prev: 'M15 5l-7 7 7 7', next: 'M9 5l7 7-7 7', line: 'M3 17l6-7 4 4 8-9', target: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM8 12.5l3 3 5-6', candles: 'M7 3v4M7 15v5M17 4v5M17 17v3M4.5 7h5v8h-5zM14.5 9h5v8h-5z',
}
export type IconName = keyof typeof ICONS
export const Icon = ({ name, size = 20 }: { name: IconName; size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" strokeLinecap="round" aria-hidden style={{ flex: 'none' }}>
    <path d={ICONS[name]} />
  </svg>
)

export const Logo = ({ size = 34 }) => (
  <svg width={size} height={size} viewBox="0 0 34 34" fill="none" strokeWidth="3.6" strokeLinecap="round" aria-hidden>
    <path d="M17 3a14 14 0 1 1-13 9" stroke="#338ced" /><path d="M17 9a8 8 0 1 1-7.5 5" stroke="#00b894" /><circle cx="17" cy="17" r="2.8" fill="#ffb938" />
  </svg>
)

const MARK: Record<string, string> = { Strong: '▲▲', Positive: '▲', Neutral: '■', Weak: '▼', Avoid: '▼▼' }
export const mark = (k: string) => MARK[k] ?? ''
export const levelColor = (k: string) => (MARK[k] ? `var(--${k.toLowerCase()})` : 'var(--neutral)')
export const Pill = ({ level }: { level: Indication | null }) => level === null ? <span className="lab">{DASH}</span> : (
  <span className={`pill ${MARK[level] ? level : 'none'}`}>{MARK[level] && <i aria-hidden>{MARK[level]}</i>}{level}</span>
)

export const Change = ({ value, digits = 2 }: { value: number | null | undefined; digits?: number }) => (
  <span className={`change ${value ? (value > 0 ? 'up' : 'down') : 'lab'}`}>{signed(value, digits)}</span>
)

function Arc({ c, r, value, width, color }: { c: number; r: number; value: number; width: number; color: string }) {
  const around = 2 * Math.PI * r
  return <>
    <circle cx={c} cy={c} r={r} fill="none" stroke="var(--track)" strokeWidth={width} />
    {value > 0 && <circle cx={c} cy={c} r={r} fill="none" stroke={color} strokeWidth={width} strokeLinecap={value > 95 ? 'butt' : 'round'} strokeDasharray={`${(around * Math.min(100, value)) / 100} ${around}`} transform={`rotate(-90 ${c} ${c})`} />}
  </>
}
const whole = (x: number | null) => (x === null ? DASH : x.toFixed(0))

/** Quality outside, Valuation in the middle, Momentum inside, and the overall score in the centre. */
export function ScoreRing({ s, size = 92, width = 6.5, font = 23 }: { s: Pick<Brief, 'quality' | 'valuation' | 'momentum' | 'overall'>; size?: number; width?: number; font?: number }) {
  const c = size / 2, gap = width + Math.max(2, width * 0.42), r = c - width / 2 - 1
  return (
    <svg width={size} height={size} style={{ flex: 'none' }} role="img" aria-label={`Overall ${whole(s.overall)}, quality ${whole(s.quality)}, valuation ${whole(s.valuation)}, momentum ${whole(s.momentum)}`}>
      <Arc c={c} r={r} value={s.quality ?? 0} width={width} color="var(--q)" /><Arc c={c} r={r - gap} value={s.valuation ?? 0} width={width} color="var(--v)" />
      <Arc c={c} r={r - 2 * gap} value={s.momentum ?? 0} width={width} color="var(--m)" />
      <text x={c} y={c + font * 0.35} textAnchor="middle" style={{ font: `600 ${font}px var(--num)`, fill: 'var(--ink)' }}>{whole(s.overall)}</text>
    </svg>
  )
}
export function SmallRing({ value, level }: { value: number | null; level: string }) {
  return (
    <svg width={42} height={42} style={{ flex: 'none' }} role="img" aria-label={`Score ${whole(value)}`}>
      <Arc c={21} r={18} value={value ?? 0} width={4.5} color={levelColor(level)} />
      <text x={21} y={26} textAnchor="middle" style={{ font: '600 14px var(--num)', fill: 'var(--ink)' }}>{whole(value)}</text>
    </svg>
  )
}
export function CountRing({ value, total, label }: { value: number; total: number; label: string }) {
  return (
    <svg width={190} height={190} style={{ flex: 'none' }} role="img" aria-label={`${value} of ${total} ${label}`}>
      <Arc c={95} r={82} value={total ? (value / total) * 100 : 0} width={15} color="var(--v)" />
      <text x={95} y={101} textAnchor="middle" style={{ font: '600 44px var(--num)', fill: 'var(--ink)' }}>{value}</text>
      <text x={95} y={126} textAnchor="middle">of {total} {label}</text>
    </svg>
  )
}

export const Card = ({ title, note, right, children, className = '' }: { title?: ReactNode; note?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`card ${className}`}>
    {(title || right) && <div className="head"><h2>{title}{note && <small>{note}</small>}</h2>{right}</div>}
    {children}
  </section>
)

export const Company = ({ s }: { s: Brief }) => (
  <div className="company"><SmallRing value={s.overall} level={s.indication} /><div><span className="b" title={s.name}>{company(s.name)}</span><span className="lab">{industry(s.industry)}</span></div></div>
)

/** A table row that opens the stock page. The company name is a real button for keyboard users. */
export function useOpen() {
  const go = useNavigate()
  return (symbol: string) => go(`/stock/${encodeURIComponent(symbol)}`)
}

export const Problem = ({ error, retry }: { error: Error; retry?: () => void }) => (
  <div className="card empty"><b>This could not be loaded</b><span>{error.message}</span>{retry && <button className="btn line" onClick={retry}>Try again</button>}</div>
)
export const Loading = () => <div className="card pulse" aria-label="Loading" />

export function Switch({ on, onChange, label }: { on: boolean; onChange: (on: boolean) => void; label: string }) {
  const id = useId()
  return <span className="row" style={{ gap: 9 }}><span className="lab" id={id}>{on ? 'On' : 'Off'}</span><button className={`sw ${on ? 'on' : ''}`} role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)} /></span>
}
