import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Backtest } from './pages/Backtest'
import { Dashboard } from './pages/Dashboard'
import { Calendar } from './pages/Calendar'
import { Portfolio } from './pages/Portfolio'
import { Record } from './pages/Record'
import { Screener } from './pages/Screener'
import { Status } from './pages/Status'
import { StockPage } from './pages/Stock'
import { Watchlist } from './pages/Watchlist'
import { Layout } from './parts/Layout'
import './styles.css'

const client = new QueryClient({ defaultOptions: { queries: { staleTime: 15000, retry: 1 } } })

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={client}>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} /><Route path="stock/:symbol" element={<StockPage />} /><Route path="portfolio" element={<Portfolio />} /><Route path="calendar" element={<Calendar />} /><Route path="record" element={<Record />} /><Route path="screener" element={<Screener />} />
          <Route path="backtest" element={<Backtest />} /><Route path="watchlist" element={<Watchlist />} /><Route path="status" element={<Status />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </QueryClientProvider>,
)
