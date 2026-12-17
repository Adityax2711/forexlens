import React, { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Check, Pencil, Plus, Trash2, X } from 'lucide-react'
import { api, extractErrorMessage } from '@/api/client'
import type { Currency, FeesResponse, HistoryResponse, RatesResponse, WatchlistItem } from '@/api/types'
import { useAuth } from '@/context/AuthContext'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label, Select } from '@/components/ui/input'
import { VerificationBadge } from '@/components/ui/badge'
import { Alert } from '@/components/ui/alert'
import { formatDateTime, formatNumber, formatPct } from '@/lib/utils'

const RANGES = [14, 30, 90, 180, 365] as const

export function TrackerPage() {
  const { user } = useAuth()
  const [params] = useSearchParams()
  const qc = useQueryClient()

  const [chartBase, setChartBase] = useState(params.get('base')?.toUpperCase() || 'USD')
  const [days, setDays] = useState<number>(90)

  const [watchBase, setWatchBase] = useState('USD')
  const [alertAbove, setAlertAbove] = useState('')
  const [alertBelow, setAlertBelow] = useState('')
  const [watchErr, setWatchErr] = useState<string | null>(null)

  const [editingId, setEditingId] = useState<number | null>(null)
  const [editBelow, setEditBelow] = useState('')
  const [editAbove, setEditAbove] = useState('')

  const currenciesQ = useQuery({
    queryKey: ['currencies'],
    queryFn: async () => (await api.get<Currency[]>('/forex/currencies')).data,
    staleTime: 600_000,
  })

  const ratesQ = useQuery({
    queryKey: ['tracker-rates'],
    queryFn: async () => (await api.get<RatesResponse>('/tracker/rates')).data,
    staleTime: 120_000,
  })

  const historyQ = useQuery({
    queryKey: ['tracker-history', chartBase, days],
    queryFn: async () =>
      (await api.get<HistoryResponse>(`/tracker/history?base=${chartBase}&quote=INR&days=${days}`)).data,
    staleTime: 300_000,
  })

  const feesQ = useQuery({
    queryKey: ['tracker-fees'],
    queryFn: async () => (await api.get<FeesResponse>('/tracker/fees')).data,
    staleTime: 300_000,
  })

  const watchlistQ = useQuery({
    queryKey: ['watchlist'],
    queryFn: async () => (await api.get<WatchlistItem[]>('/watchlist')).data,
    enabled: Boolean(user),
  })

  const addWatchMutation = useMutation({
    mutationFn: async () => {
      const payload: Record<string, unknown> = { base: watchBase, quote: 'INR' }
      if (alertAbove.trim()) payload.alert_above = alertAbove.trim()
      if (alertBelow.trim()) payload.alert_below = alertBelow.trim()
      return (await api.post<WatchlistItem>('/watchlist', payload)).data
    },
    onSuccess: () => {
      setAlertAbove('')
      setAlertBelow('')
      setWatchErr(null)
      void qc.invalidateQueries({ queryKey: ['watchlist'] })
      void qc.invalidateQueries({ queryKey: ['notifications'] })
    },
    onError: (err) => setWatchErr(extractErrorMessage(err)),
  })

  const updateWatchMutation = useMutation({
    mutationFn: async (id: number) => {
      const payload: Record<string, unknown> = {
        alert_below: editBelow.trim() ? editBelow.trim() : null,
        alert_above: editAbove.trim() ? editAbove.trim() : null,
      }
      return (await api.patch<WatchlistItem>(`/watchlist/${id}`, payload)).data
    },
    onSuccess: () => {
      setEditingId(null)
      setWatchErr(null)
      void qc.invalidateQueries({ queryKey: ['watchlist'] })
      void qc.invalidateQueries({ queryKey: ['notifications'] })
    },
    onError: (err) => setWatchErr(extractErrorMessage(err)),
  })

  const deleteWatchMutation = useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/watchlist/${id}`)
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['watchlist'] })
    },
  })

  const handleAddWatch = (e: React.FormEvent) => {
    e.preventDefault()
    setWatchErr(null)
    addWatchMutation.mutate()
  }

  const startEdit = (w: WatchlistItem) => {
    setEditingId(w.id)
    setEditBelow(w.alert_below ?? '')
    setEditAbove(w.alert_above ?? '')
    setWatchErr(null)
  }

  const nonInr = (currenciesQ.data ?? [{ code: 'USD', name: 'US Dollar' }]).filter((c) => c.code !== 'INR')

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Forex Rate & Fee Tracker</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Track INR reference rates, historical movements, personal threshold alerts, and bank fee-rule updates.
        </p>
      </div>

      {/* Historical Chart */}
      <Card>
        <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <CardTitle>{chartBase} / INR historical reference rate</CardTitle>
            <CardDescription>
              {historyQ.data
                ? `Period change: ${formatPct(historyQ.data.change_pct)} · High: ₹${formatNumber(historyQ.data.high, 4)} · Low: ₹${formatNumber(historyQ.data.low, 4)}`
                : 'Reference rates only — not guaranteed transaction rates.'}
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Chart currency"
              className="w-32 h-9"
              value={chartBase}
              onChange={(e) => setChartBase(e.target.value)}
            >
              {nonInr.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code} / INR
                </option>
              ))}
            </Select>
            <div className="inline-flex rounded-md border border-border bg-muted/40 p-0.5">
              {RANGES.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDays(d)}
                  className={`px-2.5 py-1 text-xs rounded font-medium cursor-pointer ${
                    days === d ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {d}D
                </button>
              ))}
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {historyQ.isLoading ? (
            <div className="h-64 rounded bg-muted animate-pulse" />
          ) : historyQ.isError ? (
            <Alert tone="warning">{extractErrorMessage(historyQ.error, 'Historical rates are unavailable.')}</Alert>
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={historyQ.data?.points.map((p) => ({ date: p.date, rate: Number(p.rate) })) ?? []}
                  margin={{ top: 8, right: 16, left: 4, bottom: 8 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} minTickGap={28} />
                  <YAxis
                    domain={['auto', 'auto']}
                    tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }}
                    width={60}
                  />
                  <Tooltip
                    formatter={(v) => [`₹${Number(v).toFixed(4)}`, `${chartBase}/INR`]}
                    contentStyle={{
                      backgroundColor: 'var(--card)',
                      borderColor: 'var(--border)',
                      borderRadius: '0.5rem',
                      fontSize: '12px',
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="rate"
                    stroke="var(--accent-blue)"
                    strokeWidth={2}
                    dot={false}
                    activeDot={{ r: 4 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
          <p className="text-xs text-muted-foreground mt-2">
            Source: {historyQ.data?.provider || '—'} · Last fetched: {formatDateTime(historyQ.data?.fetched_at)} ·
            Reference rates only, not guaranteed transaction rates.
          </p>
        </CardContent>
      </Card>

      {/* Current Reference Rates Table + Watchlist */}
      <div className="grid gap-6 lg:grid-cols-12 items-start">
        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle>Current reference exchange rates (to INR)</CardTitle>
            <CardDescription>
              Provider: {ratesQ.data?.provider || '—'} · Updated {formatDateTime(ratesQ.data?.as_of)}
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            {ratesQ.isError ? (
              <div className="p-4">
                <Alert tone="error">{extractErrorMessage(ratesQ.error, 'Could not load rates.')}</Alert>
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead className="bg-muted/60 text-left text-xs text-muted-foreground border-y border-border">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Pair</th>
                    <th className="px-4 py-2.5 font-medium text-right">Reference Rate</th>
                    <th className="px-4 py-2.5 font-medium text-right">1D</th>
                    <th className="px-4 py-2.5 font-medium text-right">7D</th>
                    <th className="px-4 py-2.5 font-medium text-right">30D</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border tabular-nums">
                  {ratesQ.data?.rates.map((r) => (
                    <tr
                      key={r.base}
                      onClick={() => setChartBase(r.base)}
                      className="hover:bg-muted/40 cursor-pointer"
                    >
                      <td className="px-4 py-2.5 font-medium">
                        {r.base} / {r.quote}
                      </td>
                      <td className="px-4 py-2.5 text-right font-semibold">₹{formatNumber(r.rate, 4)}</td>
                      <td className="px-4 py-2.5 text-right text-xs">{formatPct(r.change_1d_pct)}</td>
                      <td className="px-4 py-2.5 text-right text-xs">{formatPct(r.change_7d_pct)}</td>
                      <td className="px-4 py-2.5 text-right text-xs">{formatPct(r.change_30d_pct)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>

        {/* Watchlist & Threshold Alerts */}
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Currency watchlist & alerts</CardTitle>
            <CardDescription>Get in-app notifications when a reference rate crosses your thresholds.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {!user ? (
              <p className="text-sm text-muted-foreground">
                <Link to="/login" className="text-[var(--accent-blue)] hover:underline">
                  Sign in
                </Link>{' '}
                to create a currency watchlist and rate threshold alerts.
              </p>
            ) : (
              <>
                <form onSubmit={handleAddWatch} className="space-y-3 border-b border-border pb-4">
                  <div className="grid grid-cols-3 gap-2">
                    <div>
                      <Label htmlFor="wl-base">Currency</Label>
                      <Select id="wl-base" value={watchBase} onChange={(e) => setWatchBase(e.target.value)}>
                        {nonInr.map((c) => (
                          <option key={c.code} value={c.code}>
                            {c.code}/INR
                          </option>
                        ))}
                      </Select>
                    </div>
                    <div>
                      <Label htmlFor="wl-below">Alert below</Label>
                      <Input
                        id="wl-below"
                        type="number"
                        step="any"
                        placeholder="e.g. 83"
                        value={alertBelow}
                        onChange={(e) => setAlertBelow(e.target.value)}
                      />
                    </div>
                    <div>
                      <Label htmlFor="wl-above">Alert above</Label>
                      <Input
                        id="wl-above"
                        type="number"
                        step="any"
                        placeholder="e.g. 88"
                        value={alertAbove}
                        onChange={(e) => setAlertAbove(e.target.value)}
                      />
                    </div>
                  </div>
                  {watchErr && <Alert tone="error">{watchErr}</Alert>}
                  <Button type="submit" size="sm" className="w-full" disabled={addWatchMutation.isPending}>
                    <Plus className="h-4 w-4" />
                    Add to watchlist
                  </Button>
                </form>

                <div className="divide-y divide-border">
                  {!watchlistQ.data?.length ? (
                    <p className="text-xs text-muted-foreground py-2">No pairs watched yet.</p>
                  ) : (
                    watchlistQ.data.map((w) => (
                      <div key={w.id} className="py-2.5 space-y-2 text-sm">
                        <div className="flex items-center justify-between gap-2">
                          <div>
                            <p className="font-medium">
                              {w.base}/{w.quote}{' '}
                              <span className="font-semibold tabular-nums ml-1">
                                {w.current_rate ? `₹${formatNumber(w.current_rate, 4)}` : '—'}
                              </span>
                            </p>
                            {editingId !== w.id && (
                              <p className="text-xs text-muted-foreground">
                                {w.alert_below ? `≤ ${w.alert_below}` : ''}
                                {w.alert_below && w.alert_above ? ' · ' : ''}
                                {w.alert_above ? `≥ ${w.alert_above}` : ''}
                                {!w.alert_below && !w.alert_above ? 'No thresholds set' : ''}
                              </p>
                            )}
                          </div>
                          <div className="flex items-center gap-1">
                            {editingId !== w.id && (
                              <Button
                                variant="ghost"
                                size="icon"
                                onClick={() => startEdit(w)}
                                aria-label={`Edit alerts for ${w.base}/${w.quote}`}
                              >
                                <Pencil className="h-3.5 w-3.5 text-muted-foreground" />
                              </Button>
                            )}
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => deleteWatchMutation.mutate(w.id)}
                              aria-label={`Remove ${w.base}/${w.quote}`}
                            >
                              <Trash2 className="h-4 w-4 text-muted-foreground" />
                            </Button>
                          </div>
                        </div>

                        {editingId === w.id && (
                          <div className="flex items-center gap-2 pt-1">
                            <Input
                              type="number"
                              step="any"
                              placeholder="Below"
                              className="h-8 text-xs"
                              value={editBelow}
                              onChange={(e) => setEditBelow(e.target.value)}
                            />
                            <Input
                              type="number"
                              step="any"
                              placeholder="Above"
                              className="h-8 text-xs"
                              value={editAbove}
                              onChange={(e) => setEditAbove(e.target.value)}
                            />
                            <Button
                              size="icon"
                              variant="default"
                              className="h-8 w-8 shrink-0"
                              onClick={() => updateWatchMutation.mutate(w.id)}
                              aria-label="Save thresholds"
                            >
                              <Check className="h-3.5 w-3.5" />
                            </Button>
                            <Button
                              size="icon"
                              variant="ghost"
                              className="h-8 w-8 shrink-0"
                              onClick={() => setEditingId(null)}
                              aria-label="Cancel edit"
                            >
                              <X className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        )}
                      </div>
                    ))
                  )}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Bank Fee Tracker */}
      <Card>
        <CardHeader>
          <CardTitle>Bank fee structure tracker</CardTitle>
          <CardDescription>
            Latest verified update: {formatDateTime(feesQ.data?.latest_verified_update)} · {feesQ.data?.note}
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {feesQ.isError ? (
            <div className="p-4">
              <Alert tone="error">{extractErrorMessage(feesQ.error, 'Could not load fee records.')}</Alert>
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-muted/60 text-left text-xs text-muted-foreground border-y border-border">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Card</th>
                  <th className="px-4 py-2.5 font-medium">Bank</th>
                  <th className="px-4 py-2.5 font-medium">Type</th>
                  <th className="px-4 py-2.5 font-medium text-right">Markup</th>
                  <th className="px-4 py-2.5 font-medium text-right">Flat Fee</th>
                  <th className="px-4 py-2.5 font-medium">Data Source</th>
                  <th className="px-4 py-2.5 font-medium">Updated</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {feesQ.data?.changes.map((f) => (
                  <tr key={`${f.card_id}-${f.applies_to}-${f.effective_from}`}>
                    <td className="px-4 py-2.5 font-medium">{f.card_name}</td>
                    <td className="px-4 py-2.5 text-muted-foreground">{f.bank_name}</td>
                    <td className="px-4 py-2.5 capitalize">{f.applies_to}</td>
                    <td className="px-4 py-2.5 text-right font-mono">{Number(f.markup_pct)}%</td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      {Number(f.fee_fixed_inr) > 0 ? `₹${Number(f.fee_fixed_inr)}` : '—'}
                    </td>
                    <td className="px-4 py-2.5 text-xs text-muted-foreground max-w-[200px] truncate">
                      {f.source_url ? (
                        <a
                          href={f.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[var(--accent-blue)] hover:underline"
                        >
                          {f.source_reference || f.source_url}
                        </a>
                      ) : (
                        f.source_reference || (f.is_demo ? 'Demo dataset' : 'Not linked')
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-xs text-muted-foreground">{formatDateTime(f.updated_at)}</td>
                    <td className="px-4 py-2.5">
                      <VerificationBadge status={f.verification_status} isDemo={f.is_demo} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
