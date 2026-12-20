import { Link, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Calculator, CreditCard, MessageSquare, RefreshCw, ScanSearch, TrendingUp } from 'lucide-react'
import { api, extractErrorMessage } from '@/api/client'
import type { CalculationSummary, FeesResponse, RatesResponse, WatchlistItem } from '@/api/types'
import { useAuth } from '@/context/AuthContext'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge, VerificationBadge } from '@/components/ui/badge'
import { Alert } from '@/components/ui/alert'
import { formatDateTime, formatINR, formatNumber, formatPct } from '@/lib/utils'

export function DashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()

  const ratesQ = useQuery({
    queryKey: ['tracker-rates-dashboard'],
    queryFn: async () => (await api.get<RatesResponse>('/tracker/rates?currencies=USD,EUR,GBP,SGD')).data,
    staleTime: 120_000,
  })

  const calcsQ = useQuery({
    queryKey: ['recent-calculations'],
    queryFn: async () => (await api.get<CalculationSummary[]>('/forex/calculations?limit=5')).data,
    enabled: Boolean(user),
  })

  const watchlistQ = useQuery({
    queryKey: ['watchlist'],
    queryFn: async () => (await api.get<WatchlistItem[]>('/watchlist')).data,
    enabled: Boolean(user),
  })

  const feesQ = useQuery({
    queryKey: ['tracker-fees-dashboard'],
    queryFn: async () => (await api.get<FeesResponse>('/tracker/fees?limit=5')).data,
    staleTime: 300_000,
  })

  return (
    <div className="space-y-6">
      {/* Welcome & Quick Shortcuts */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            {user ? `Welcome back, ${user.full_name}` : 'ForexLens Dashboard'}
          </h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Reference INR rates, recent cost estimates, saved currency pairs, and bank fee records.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/calculator">
            <Button size="sm">
              <Calculator className="h-4 w-4" />
              New calculation
            </Button>
          </Link>
          <Link to="/hidden-fees">
            <Button size="sm" className="bg-emerald-600 hover:bg-emerald-700 text-white">
              <ScanSearch className="h-4 w-4" />
              Hidden fee detection
            </Button>
          </Link>
          <Link to="/compare">
            <Button variant="outline" size="sm">
              <CreditCard className="h-4 w-4" />
              Compare cards
            </Button>
          </Link>
          <Link to="/assistant">
            <Button variant="secondary" size="sm">
              <MessageSquare className="h-4 w-4" />
              Ask AI assistant
            </Button>
          </Link>
        </div>
      </div>

      {/* Reference-rate overview */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold">Currency reference-rate overview (to INR)</h2>
            <p className="text-xs text-muted-foreground">
              Provider: <span className="font-medium text-foreground">{ratesQ.data?.provider || 'Loading...'}</span>
              {ratesQ.data?.as_of && ` · Updated ${formatDateTime(ratesQ.data.as_of)}`} — Reference rates only, not
              guaranteed card-network or settlement rates.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void ratesQ.refetch()}
              disabled={ratesQ.isFetching}
              aria-label="Refresh reference rates"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${ratesQ.isFetching ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
            <Link to="/tracker" className="text-xs font-medium text-[var(--accent-blue)] hover:underline">
              Full market tracker
            </Link>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {ratesQ.isLoading ? (
            [1, 2, 3, 4].map((i) => (
              <Card key={i}>
                <CardContent className="pt-5">
                  <div className="h-14 rounded bg-muted animate-pulse" />
                </CardContent>
              </Card>
            ))
          ) : ratesQ.isError ? (
            <div className="sm:col-span-2 lg:col-span-4">
              <Alert tone="error" title="Could not load reference exchange rates">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>{extractErrorMessage(ratesQ.error)}</span>
                  <Button variant="outline" size="sm" onClick={() => void ratesQ.refetch()}>
                    Retry
                  </Button>
                </div>
              </Alert>
            </div>
          ) : (
            ratesQ.data?.rates.map((r) => (
              <Card
                key={r.base}
                className="cursor-pointer hover:border-[var(--accent-blue)]/50 transition-colors"
                onClick={() => navigate(`/tracker?base=${r.base}`)}
              >
                <CardContent className="pt-5 space-y-1.5">
                  <div className="flex items-center justify-between text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">
                      {r.base} / {r.quote}
                    </span>
                    <div className="flex items-center gap-1">
                      {r.is_demo && <Badge variant="demo">DEMO</Badge>}
                      {r.is_stale && <Badge variant="unverified">Stale</Badge>}
                      <span>{r.rate_date}</span>
                    </div>
                  </div>
                  <p className="text-2xl font-semibold tabular-nums">₹{formatNumber(r.rate, 4)}</p>
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-muted-foreground">1D: {formatPct(r.change_1d_pct)}</span>
                    <span className="text-muted-foreground">30D: {formatPct(r.change_30d_pct)}</span>
                  </div>
                </CardContent>
              </Card>
            ))
          )}
        </div>
      </section>

      {/* Main grid: Recent calculations + Watchlist */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Recent calculations</CardTitle>
              <CardDescription>Your latest saved INR cost estimates</CardDescription>
            </div>
            <Link to="/calculator" className="text-xs font-medium text-[var(--accent-blue)] hover:underline">
              Open calculator
            </Link>
          </CardHeader>
          <CardContent>
            {!user ? (
              <p className="text-sm text-muted-foreground">
                <Link to="/login" className="text-[var(--accent-blue)] hover:underline">
                  Sign in
                </Link>{' '}
                to automatically save and revisit your calculations.
              </p>
            ) : calcsQ.isLoading ? (
              <div className="h-24 rounded bg-muted animate-pulse" />
            ) : calcsQ.isError ? (
              <Alert tone="error">
                {extractErrorMessage(calcsQ.error, 'Could not load recent calculations.')}
              </Alert>
            ) : !calcsQ.data?.length ? (
              <p className="text-sm text-muted-foreground">
                No saved calculations yet. Run your first estimate in the calculator.
              </p>
            ) : (
              <div className="divide-y divide-border">
                {calcsQ.data.map((c) => (
                  <div key={c.id} className="py-2.5 flex items-center justify-between gap-3 text-sm">
                    <div className="min-w-0">
                      <p className="font-medium truncate">
                        {formatNumber(c.amount, 2)} {c.source_currency} → {c.destination_currency}
                      </p>
                      <p className="text-xs text-muted-foreground truncate">
                        {c.card_name || 'Reference conversion only'}
                      </p>
                    </div>
                    <div className="text-right shrink-0">
                      <p className="font-semibold tabular-nums">{formatINR(c.total_cost)}</p>
                      <p className="text-xs text-muted-foreground tabular-nums">
                        Eff. {formatNumber(c.effective_rate, 4)}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Saved currency pairs</CardTitle>
              <CardDescription>Your watchlist with rate threshold alerts</CardDescription>
            </div>
            <Link to="/tracker" className="text-xs font-medium text-[var(--accent-blue)] hover:underline">
              Manage watchlist
            </Link>
          </CardHeader>
          <CardContent>
            {!user ? (
              <p className="text-sm text-muted-foreground">
                <Link to="/login" className="text-[var(--accent-blue)] hover:underline">
                  Sign in
                </Link>{' '}
                to track favourite currency pairs and set threshold alerts.
              </p>
            ) : watchlistQ.isLoading ? (
              <div className="h-24 rounded bg-muted animate-pulse" />
            ) : watchlistQ.isError ? (
              <Alert tone="error">{extractErrorMessage(watchlistQ.error, 'Could not load watchlist.')}</Alert>
            ) : !watchlistQ.data?.length ? (
              <p className="text-sm text-muted-foreground">
                Your watchlist is empty. Add currency pairs in the Rate & Fee Tracker.
              </p>
            ) : (
              <div className="divide-y divide-border">
                {watchlistQ.data.slice(0, 5).map((w) => (
                  <div
                    key={w.id}
                    className="py-2.5 flex items-center justify-between gap-3 text-sm cursor-pointer hover:bg-muted/30 rounded px-1"
                    onClick={() => navigate(`/tracker?base=${w.base}`)}
                  >
                    <div>
                      <p className="font-medium">
                        {w.base} / {w.quote}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {w.alert_above ? `Alert ≥ ${w.alert_above}` : ''}
                        {w.alert_above && w.alert_below ? ' · ' : ''}
                        {w.alert_below ? `Alert ≤ ${w.alert_below}` : ''}
                        {!w.alert_above && !w.alert_below ? 'No threshold alerts set' : ''}
                      </p>
                    </div>
                    <div className="text-right tabular-nums">
                      <p className="font-semibold">{w.current_rate ? `₹${formatNumber(w.current_rate, 4)}` : '—'}</p>
                      <p className="text-xs text-muted-foreground">{formatPct(w.change_1d_pct)}</p>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Recent fee updates + AI Assistant shortcut */}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Recent bank fee records</CardTitle>
              <CardDescription>Tracked bank forex markups and verification status</CardDescription>
            </div>
            <Link to="/tracker" className="text-xs font-medium text-[var(--accent-blue)] hover:underline">
              All fee records
            </Link>
          </CardHeader>
          <CardContent>
            {feesQ.isLoading ? (
              <div className="h-24 rounded bg-muted animate-pulse" />
            ) : feesQ.isError ? (
              <Alert tone="error">{extractErrorMessage(feesQ.error, 'Could not load fee records.')}</Alert>
            ) : !feesQ.data?.changes.length ? (
              <p className="text-sm text-muted-foreground">No fee records available.</p>
            ) : (
              <div className="divide-y divide-border">
                {feesQ.data.changes.slice(0, 5).map((f) => (
                  <div
                    key={`${f.card_id}-${f.applies_to}-${f.effective_from}`}
                    className="py-2.5 flex items-center justify-between gap-3 text-sm"
                  >
                    <div className="min-w-0">
                      <p className="font-medium truncate">{f.card_name}</p>
                      <p className="text-xs text-muted-foreground">
                        {f.bank_name} · {f.applies_to} · Effective {f.effective_from}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-sm font-medium">{Number(f.markup_pct)}%</span>
                      <VerificationBadge status={f.verification_status} isDemo={f.is_demo} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="flex flex-col justify-between">
          <CardHeader>
            <div className="h-9 w-9 rounded-md bg-secondary flex items-center justify-center mb-1 text-primary">
              <TrendingUp className="h-5 w-5" />
            </div>
            <CardTitle>Need help decoding a charge?</CardTitle>
            <CardDescription>
              Ask the AI Forex Assistant about forex markup, GST, Dynamic Currency Conversion, or why your statement
              differs from an estimate.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-xs text-muted-foreground">
              Last rate sync: {formatDateTime(ratesQ.data?.as_of)}
            </p>
            <Link to="/assistant" className="block">
              <Button className="w-full">Open AI Assistant</Button>
            </Link>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
