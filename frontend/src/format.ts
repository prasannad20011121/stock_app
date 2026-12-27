const missing = (x: unknown): x is null | undefined => x === null || x === undefined || Number.isNaN(x)
export const DASH = '–'

export const num = (x: number | null | undefined, digits = 2) =>
  missing(x) ? DASH : x.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits }).replace('-', '−')
export const rupees = (x: number | null | undefined, digits = 2) => (missing(x) ? DASH : '₹' + num(x, digits))
/** ₹1,23,456 with a sign in front, for gains and losses. */
export const gain = (x: number | null) => (x === null ? DASH : `${x > 0 ? '+' : x < 0 ? '−' : ''}₹${num(Math.abs(x), 0)}`)
export const tone = (x: number | null) => (x === null || x === 0 ? '' : x > 0 ? 'up' : 'down')
export const shares = (x: number) => num(x, Number.isInteger(x) ? 0 : 3)
export const crore = (x: number | null | undefined) => (missing(x) ? DASH : num(x / 1e7, Math.abs(x) < 1e9 ? 1 : 0))
export const signed = (x: number | null | undefined, digits = 2) => {
  if (missing(x)) return DASH
  const size = Math.abs(x).toFixed(digits)
  return `${Number(size) === 0 ? '' : x > 0 ? '+' : '−'}${size}%` // never "−0%"
}
/** 0.241 becomes 24.1% */
export const share = (x: number | null | undefined, digits = 1) => (missing(x) ? DASH : num(x * 100, digits) + '%')

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const date = (s: string) => new Date(s.length === 10 ? s + 'T00:00:00' : s)
export const day = (s: string | null | undefined, year = true) =>
  s ? `${date(s).getDate()} ${MONTHS[date(s).getMonth()]}${year ? ` ${date(s).getFullYear()}` : ''}` : DASH
/** Mon 12 Jan */
export const weekday = (s: string) => `${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][date(s).getDay()]} ${day(s, false)}`
export const month = (s: string) => `${MONTHS[date(s).getMonth()]} ${s.slice(2, 4)}`
export const moment = (s: string | null | undefined) =>
  s ? `${day(s, false)}, ${date(s).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).toLowerCase()}` : DASH
export const clock = (s: string) => date(s).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).toLowerCase()
export function ago(s: string | null) {
  if (!s) return ''
  const hours = (Date.now() - date(s).getTime()) / 36e5
  if (hours < 1) return 'just now'
  if (hours < 24) return `${Math.floor(hours)} hour${hours < 2 ? '' : 's'} ago`
  return hours < 48 ? 'yesterday' : day(s, false)
}
export const company = (name: string) => name.replace(/\s+(Ltd\.?|Limited)$/i, '')
const SHORT: Record<string, string> = {
  'Information Technology': 'IT', 'Fast Moving Consumer Goods': 'FMCG', 'Automobile and Auto Components': 'Automobile',
  'Oil Gas & Consumable Fuels': 'Oil and gas', 'Media Entertainment & Publication': 'Media', 'Consumer Durables': 'Consumer durables', 'Telecommunication': 'Telecom', 'Construction Materials': 'Cement, materials',
}
export const industry = (name: string) => SHORT[name] ?? name
