import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

export type Level = 'Strong' | 'Positive' | 'Neutral' | 'Weak' | 'Avoid'
export type Indication = Level | 'Not enough data'
type N = number | null

export interface Brief {
  symbol: string; name: string; industry: string; price: N; change_pct: N; quality: N; valuation: N; momentum: N
  overall: N; indication: Indication; pe: N; roe: N; rsi: N; spark: number[] | null; market_cap: N; in_nifty500: boolean; thin: boolean
}
export interface Mover { symbol: string; name: string; price: N; change_pct: number }
export interface Dashboard {
  ready: boolean; date: string
  markets: { name: string; value: number; change_pct: number; line: { date: string; close: number }[] }[]
  up: number; down: number; same: number; total: number; levels: Record<Level, number>; no_data: number; top: Brief[]
  changed: { symbol: string; name: string; was: Level; now: Level }[]; compared_with: string
  gainers: Mover[]; losers: Mover[]; industries: { name: string; change_pct: number; count: number }[]
}
export type Results = { date: string } & Record<string, number | string | undefined>
export interface Stock extends Omit<Brief, 'spark'> {
  date: string; pb: N; roce: N; debt_equity: N; roa: N; equity_assets: N; interest_cover: N; lender: boolean; loss: boolean
  peer_pe: N; peer_pb: N; peer_roe: N; peer_roce: N; peer_debt_equity: N; low52: N; high52: N; sma200: N; sales_yoy: N; profit_yoy: N
  profit_basis: string; results_date: string | null; series: string; one_time: boolean; odd_year: boolean; results_old: boolean; converted: boolean; demerged: string | null; for: string[]; against: string[]
  since: string | null; since_is_start: boolean; quarters: Results[]; years: Results[]; events: { coming: CompanyEvent[]; past: CompanyEvent[] }; watching: boolean; owned: { quantity: number; price: number } | null
}
/** One line of a company's accounts. Money is in rupees; percent and change are parts of 1. */
export interface AccountRow { name: string; values: N[]; unit: 'money' | 'percent' | 'change' | 'days' | 'times' | 'rupees'; look: '' | 'main' | 'small' }
/** latest: one more column after the dates, for the last 12 months. */
export interface AccountTable { dates: string[]; latest: boolean; rows: AccountRow[] }
export interface OverYears { years: number; value: N }
export interface AccountsData {
  symbol: string; read_at: string
  accounts: {
    kind: 'normal' | 'lender' | 'simple'; yearly: AccountTable | null; quarterly: AccountTable | null; balance: AccountTable | null; cash: AccountTable | null; ratios: AccountTable | null
    growth: Record<'sales' | 'profit' | 'price' | 'roe', OverYears[]>; per_share: N; per_share_of: string; dividend_yield: N
  } | null
}
export interface CompanyEvent { symbol: string; name: string; date: string; kind: string; title: string; detail: string; owned: boolean; watched?: boolean; cash: N }
export interface CalendarEvent extends CompanyEvent { watched: boolean; size: N; indication: Indication | null; overall: N }
export interface CalendarData { today: string; read: string | null; loading: boolean; reminders: boolean; events: CalendarEvent[] }
export interface Holding {
  symbol: string; name: string; industry: string; quantity: number; buy_price: number; split_on: string | null; price: N; change_pct: N; paid: number; value: N
  gain: N; gain_pct: N; today: N; share: N; overall: N; indication: Indication | null; was: Indication | null; thin: boolean; why: string | null
}
export interface PortfolioData {
  rows: Holding[]; market_open: boolean; source: 'upstox' | 'nse' | null; date: string | null
  total: { paid: number; value: number; gain: number; gain_pct: N; today: number; today_pct: N; sold: number; dividends: number; all: number }
  levels: Record<Level, number>; industries: { name: string; value: number; share: number }[]; notes: { tone: 'good' | 'bad'; text: string }[]; events: CompanyEvent[]; days: { date: string; paid: number; value: number }[]
}
export interface Sale { id: number; symbol: string; name: string; date: string; quantity: number; buy_price: number; price: number; from_list: number; profit: number; profit_pct: number }
export interface HistoryData {
  sales: Sale[]; dividends: { id: number; symbol: string; name: string; date: string; per_share: N; quantity: N; total: number; source: 'auto' | 'manual' }[]
  years: { name: string; sold: number; dividends: number }[]
}
export interface BackupCounts { shares: number; sales: number; dividends: number; watched: number; alerts: number; screens: number }
export interface BackupData {
  folder: string; now: BackupCounts; something: boolean; error: string | null; restored: { at: string; from: string } | null
  files: { name: string; made_at: string; counts: BackupCounts; before_restore: boolean }[]
}
export type Horizon = 'week' | 'month' | 'quarter'
/** All in percent. chance: how often luck alone does as well, of 100. sure: 0 could be luck, 1 some sign, 2 clear. */
export interface LevelResult { mean: number; versus: number; middle: number; beat: number; ahead: number; count: number; chance: number; sure: number }
export interface Measured { weeks: number; all: number; market: number; levels: Partial<Record<Level, LevelResult>>; halves: { name: string; weeks: number; levels: Partial<Record<Level, number>> }[]; sides: Partial<Record<'good' | 'warning', { versus: number; chance: number; sure: number }>> }
type Results3 = Partial<Record<Horizon, Measured>> | null
export interface TrackData {
  study: { from: string; to: string; made: string; weeks: number; calls: number; all: Results3; nifty500: Results3 } | null
  verdict: { title: string; points: { tone: 'good' | 'bad'; text: string }[] } | null; due: boolean; running: boolean
  own: { since: string | null; days: number; needed: number; weeks: number; result: Results3 }
}
export interface CallChange { symbol: string; name: string; date: string; was: Indication; indication: Indication; live: boolean; then: N; now: N; change: N; market: N }
export interface FileResult { found: { symbol: string; name: string; quantity: number; price: number }[]; missing: { name: string; why: string }[] }
export interface Peer { symbol: string; name: string; price: N; change_pct: N; market_cap: N; ret12m: N; pe: N; pb: N; roe: N; sales_yoy: N; overall: N; indication: Indication; thin: boolean; self: boolean }
export interface Peers { group: string | null; industry: string; total: number; rows: Peer[]; middle: Record<'ret12m' | 'pe' | 'pb' | 'roe' | 'sales_yoy', N> }
export interface Bar { date: string; open: number; high: number; low: number; close: number; volume: N; sma50: N; sma200: N }
/** Prices within the day. A bar without a time is a whole day. */
export interface DayBar { time?: number; day: string; open: number; high: number; low: number; close: number; volume: N }
export interface WithinDay { bars: DayBar[]; minutes: N; before: N }
export interface News { title: string; source: string; link: string; published: string | null }
export interface Rule { field: string; op: string; value: number | string }
export interface ScreenerSetup {
  fields: { key: string; label: string; group: string; unit: string }[]
  presets: { id: string; name: string; icon: string; rules: Rule[]; count: number }[]
  saved: { id: number; name: string; rules: Rule[] }[]
}
export interface TestParams { buy: number; sell: number; start_year: number; end_year: number; slots: number; cost: number }
export interface TestSummary {
  final: number; market_final: number; cagr: number; market_cagr: number; worst_fall: number; market_worst_fall: number
  trades: number; wins: number; win_rate: N; avg_days: N; avg_return: N; open_positions: number; invested_pct: number
  list_final: number; list_cagr: number; list_worst_fall: number
}
export interface TestResult {
  id: number; created_at: string; params: TestParams; from: string; to: string; summary: TestSummary
  years: { year: number; rule: number; market: number; list: number }[]
  curve: { date: string; rule: number; market: number; list: number; rule_fall: number; market_fall: number }[]
  trades: { symbol: string; name: string; bought: string; sold: string; return_pct: number; days: number }[]
}
export interface TestSetup {
  first_year: N; last_year: N; past: { id: number; created_at: string; params: TestParams; summary: TestSummary }[]
}
export interface Watched extends Brief { note: string; was: Indication | null }
export interface AlertRule { id: number; kind: 'indication' | 'price_above' | 'price_below'; symbol: string | null; name: string | null; level: N; enabled: number }
export interface SentAlert { id: number; sent_at: string; symbol: string; name: string | null; title: string; message: string; tone: string; delivery: string }
export interface Source { ok_at: string | null; error: string | null; on?: boolean; available?: boolean; from?: 'upstox' | 'nse' | null; key?: boolean }
export interface Named { symbol: string; name: string }
/** The server these screens need. An app that was updated while running still has the older one. */
export const API = 6
export interface Status {
  api?: number
  prices_date: string | null; market_open: boolean; unread_alerts: number
  update: { running: boolean; step: string; done: number; total: number; error: string | null }
  sources: Record<'daily' | 'history' | 'financials' | 'news' | 'events' | 'backup' | 'live' | 'telegram' | 'online', Source>
  health: { total: number; smaller: number; thin: number; rated: number; old_results: Named[]; no_results: Named[]; repaired: Named[] }
  weights: Weights
}
export interface Weights { momentum: number; quality: number; valuation: number }
export interface Quote { price: number; change_pct: N; time: string }
export interface Live { enabled: boolean; source: 'upstox' | 'nse' | null; market_open: boolean; error: string | null; prices: Record<string, Quote> }

export async function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let r: Response
  try {
    r = await fetch('/api' + path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined })
  } catch {
    throw new Error('The app is not running. Start it again with start.bat.')
  }
  const data = await r.json().catch(() => null)
  if (!r.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : 'Something in the form is not right. Check the numbers and try again.')
  return data as T
}

export const useGet = <T,>(path: string | null, every?: number) =>
  useQuery({ queryKey: [path], queryFn: () => call<T>(path!), enabled: path !== null, refetchInterval: every, placeholderData: keepPreviousData })

/** Runs a change, then refreshes whatever is on screen. */
export function useChange<V = void, T = unknown>(run: (v: V) => Promise<T>) {
  const client = useQueryClient()
  return useMutation({ mutationFn: run, onSuccess: () => client.invalidateQueries() })
}

export const useStatus = () => useQuery({
  queryKey: ['/status'], queryFn: () => call<Status>('/status'), refetchInterval: (q) => (q.state.data?.update.running ? 2000 : 20000),
})

export function useLive(symbols: string[]) {
  const list = [...symbols].sort().join(',')
  return useQuery({
    queryKey: ['live', list], queryFn: () => call<Live>('/live?symbols=' + encodeURIComponent(list)), enabled: list !== '', placeholderData: keepPreviousData,
    refetchInterval: (q) => {
      const d = q.state.data
      if (!d?.enabled || !d.market_open) return 60000
      return d.source === 'upstox' || Object.keys(d.prices).length < symbols.length ? 5000 : 20000
    },
  }).data
}
