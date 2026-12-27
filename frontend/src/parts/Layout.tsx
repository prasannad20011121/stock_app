import { Component, createContext, type ReactNode, useContext, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { NavLink, Outlet, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { API, useStatus } from '../api'
import { day } from '../format'
import { Search } from './Search'
import { Icon, type IconName, Logo } from './ui'

const Shared = createContext<{ theme: string; flip: () => void; slot: HTMLElement | null }>({ theme: 'dark', flip: () => {}, slot: null })
export const useTheme = () => useContext(Shared)

/** Page tabs, drawn in the top bar. The choice is kept in the address, so Back works. */
export function useTab<T extends string>(options: Record<T, string>): [T, ReactNode] {
  const { slot } = useContext(Shared), [params, setParams] = useSearchParams()
  const keys = Object.keys(options) as T[], now = keys.includes(params.get('tab') as T) ? (params.get('tab') as T) : keys[0]
  const tabs = slot && createPortal(keys.map((k) => <button key={k} className={k === now ? 'on' : ''} aria-pressed={k === now} onClick={() => setParams(k === keys[0] ? {} : { tab: k })}>{options[k]}</button>), slot)
  return [now, tabs]
}

/** If a page breaks, say so and keep the menu working, instead of showing an empty window. */
class Guard extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false }
  static getDerivedStateFromError() { return { broken: true } }
  render() {
    return this.state.broken ? <div className="card empty"><b>This page could not be shown</b><span>The rest of the app still works. Reload the page to try again.</span><button className="btn line" onClick={() => location.reload()}>Reload</button></div> : this.props.children
  }
}

const PAGES: [string, string, IconName][] = [['/', 'Dashboard', 'grid'], ['/portfolio', 'Portfolio', 'bag'], ['/calendar', 'Calendar', 'cal'], ['/screener', 'Screener', 'filter'], ['/backtest', 'Backtest', 'back'], ['/record', 'Track record', 'target'], ['/watchlist', 'Watchlist', 'star'], ['/status', 'Data status', 'data']]

export function Layout() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme || 'dark')
  const [slot, setSlot] = useState<HTMLElement | null>(null)
  const { data: status } = useStatus(), go = useNavigate(), { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname]) // the braces matter: newer browsers return a promise here
  const flip = () => { const next = theme === 'dark' ? 'light' : 'dark'; document.documentElement.dataset.theme = next; localStorage.setItem('theme', next); setTheme(next) }
  const u = status?.update, unread = status?.unread_alerts ?? 0
  return (
    <Shared.Provider value={{ theme, flip, slot }}>
      <div className="shell">
        <aside className="side">
          <div className="logo"><Logo /><span>Stock<br />Analyser</span></div>
          <nav>{PAGES.map(([to, name, icon]) => <NavLink key={to} to={to} end={to === '/'}><Icon name={icon} />{name}</NavLink>)}</nav>
          <div className="foot"><b>{u?.running ? 'Updating now' : status?.prices_date ? 'Closing prices from' : 'No prices yet'}</b>{!u?.running && status?.prices_date ? day(status.prices_date) : u?.step}</div>
        </aside>
        <div>
          <header className="top">
            <Search onPick={(s) => go('/stock/' + encodeURIComponent(s.symbol))} /><div className="tabs" ref={setSlot} />
            <div className="top-right">
              <button className="icon-btn" onClick={flip} aria-label={theme === 'dark' ? 'Use light colours' : 'Use dark colours'} title={theme === 'dark' ? 'Use light colours' : 'Use dark colours'}><Icon name={theme === 'dark' ? 'sun' : 'moon'} /></button>
              <button className="icon-btn" onClick={() => go('/watchlist?tab=history')} aria-label={`Alerts, ${unread} new`} title="Alerts sent"><Icon name="bell" />{unread > 0 && <span className="count">{unread}</span>}</button>
            </div>
          </header>
          {u?.running && <div className="banner" role="status"><span>{u.step || 'Updating'}{u.total > 0 && ` (${u.done} of ${u.total})`}</span>{u.total > 0 && <span className="bar"><div style={{ width: `${(100 * u.done) / u.total}%` }} /></span>}<span className="lab">You can keep using the app.</span></div>}
          {status && status.api !== API && <div className="banner bad" role="alert">The app was updated. To finish, close its small black window and double-click start.bat.</div>}
          {!u?.running && u?.error && <div className="banner bad" role="alert">{u.error}</div>}
          <main><Guard key={pathname}><Outlet /></Guard></main>
          <footer className="advice">Indications come from fixed rules and free data. They can be wrong and are not investment advice. Check the facts yourself before you invest.</footer>
        </div>
      </div>
    </Shared.Provider>
  )
}
