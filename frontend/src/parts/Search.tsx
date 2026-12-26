import { type KeyboardEvent, useEffect, useState } from 'react'
import { type Named, useGet } from '../api'
import { company } from '../format'
import { Icon } from './ui'

export function Search({ onPick, placeholder = 'Search company or symbol', autoFocus }: { onPick: (s: Named) => void; placeholder?: string; autoFocus?: boolean }) {
  const [text, setText] = useState(''), [asked, setAsked] = useState(''), [at, setAt] = useState(0), [open, setOpen] = useState(false)
  useEffect(() => { const t = setTimeout(() => setAsked(text.trim()), 150); return () => clearTimeout(t) }, [text])
  const { data } = useGet<(Named & { industry: string })[]>(asked ? '/search?q=' + encodeURIComponent(asked) : null)
  const hits = text.trim() ? data ?? [] : []
  const pick = (s: Named) => { setText(''); setOpen(false); onPick(s) }
  const key = (e: KeyboardEvent) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setAt((i) => Math.max(0, Math.min(hits.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))) }
    else if (e.key === 'Enter' && hits[at]) { e.preventDefault(); pick(hits[at]) } else if (e.key === 'Escape') setOpen(false)
  }
  return (
    <div className="search" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false) }}>
      <label><Icon name="search" size={18} /><input value={text} autoFocus={autoFocus} placeholder={placeholder} aria-label={placeholder} onKeyDown={key} onFocus={() => setOpen(true)} onChange={(e) => { setText(e.target.value); setAt(0); setOpen(true) }} /></label>
      {open && text.trim() && asked && <ul>
        {hits.map((s, i) => <li key={s.symbol}><button type="button" className={i === at ? 'on' : ''} onClick={() => pick(s)}><span className="b">{company(s.name)}</span> <span className="lab">{s.symbol}</span></button></li>)}
        {data && !hits.length && <li className="lab" style={{ padding: 10 }}>No Nifty 500 company matches “{text}”.</li>}
      </ul>}
    </div>
  )
}
