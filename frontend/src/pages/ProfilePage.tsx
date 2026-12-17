import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Trash2 } from 'lucide-react'
import { api, extractErrorMessage } from '@/api/client'
import type { Bank, CardItem, Currency, ReportedTransaction, WatchlistItem } from '@/api/types'
import { useAuth } from '@/context/AuthContext'
import { useTheme } from '@/context/ThemeContext'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label, Select } from '@/components/ui/input'
import { Alert } from '@/components/ui/alert'
import { formatINR, formatNumber } from '@/lib/utils'

export function ProfilePage() {
  const { user, refreshUser } = useAuth()
  const { setTheme } = useTheme()
  const qc = useQueryClient()

  const [fullName, setFullName] = useState(user?.full_name || '')
  const [defaultCurrency, setDefaultCurrency] = useState(user?.default_currency || 'USD')
  const [preferredBankId, setPreferredBankId] = useState(user?.preferred_bank_id ? String(user.preferred_bank_id) : '')
  const [preferredCardId, setPreferredCardId] = useState(user?.preferred_card_id ? String(user.preferred_card_id) : '')
  const [themePref, setThemePref] = useState<'light' | 'dark' | 'system'>(user?.theme || 'system')
  const [notifyInApp, setNotifyInApp] = useState(user?.notify_in_app ?? true)
  const [savedMsg, setSavedMsg] = useState<string | null>(null)

  // Reported actual transaction form
  const [repCurrency, setRepCurrency] = useState('USD')
  const [repAmount, setRepAmount] = useState('')
  const [repActualInr, setRepActualInr] = useState('')
  const [repDate, setRepDate] = useState(new Date().toISOString().slice(0, 10))
  const [repNotes, setRepNotes] = useState('')

  useEffect(() => {
    if (user) {
      setFullName(user.full_name)
      setDefaultCurrency(user.default_currency)
      setPreferredBankId(user.preferred_bank_id ? String(user.preferred_bank_id) : '')
      setPreferredCardId(user.preferred_card_id ? String(user.preferred_card_id) : '')
      setThemePref(user.theme)
      setNotifyInApp(user.notify_in_app)
    }
  }, [user])

  const currenciesQ = useQuery({
    queryKey: ['currencies'],
    queryFn: async () => (await api.get<Currency[]>('/forex/currencies')).data,
  })
  const banksQ = useQuery({
    queryKey: ['banks'],
    queryFn: async () => (await api.get<Bank[]>('/banks')).data,
  })
  const cardsQ = useQuery({
    queryKey: ['cards'],
    queryFn: async () => (await api.get<CardItem[]>('/cards')).data,
  })
  const reportedQ = useQuery({
    queryKey: ['reported-transactions'],
    queryFn: async () => (await api.get<ReportedTransaction[]>('/forex/transactions')).data,
    enabled: Boolean(user),
  })
  const watchlistQ = useQuery({
    queryKey: ['watchlist'],
    queryFn: async () => (await api.get<WatchlistItem[]>('/watchlist')).data,
    enabled: Boolean(user),
  })

  const deleteWatchMutation = useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/watchlist/${id}`)
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['watchlist'] })
    },
  })

  const saveProfileMutation = useMutation({
    mutationFn: async () => {
      await api.patch('/users/me', {
        full_name: fullName.trim(),
        default_currency: defaultCurrency,
        preferred_bank_id: preferredBankId ? Number(preferredBankId) : null,
        preferred_card_id: preferredCardId ? Number(preferredCardId) : null,
        theme: themePref,
        notify_in_app: notifyInApp,
      })
    },
    onSuccess: async () => {
      setTheme(themePref)
      await refreshUser()
      setSavedMsg('Profile preferences updated.')
    },
  })

  const reportTxMutation = useMutation({
    mutationFn: async () => {
      await api.post('/forex/transactions', {
        source_currency: repCurrency,
        amount: repAmount.trim(),
        actual_inr_charged: repActualInr.trim(),
        transaction_date: repDate,
        notes: repNotes.trim() || null,
      })
    },
    onSuccess: () => {
      setRepAmount('')
      setRepActualInr('')
      setRepNotes('')
      void qc.invalidateQueries({ queryKey: ['reported-transactions'] })
    },
  })

  if (!user) {
    return (
      <div className="max-w-lg mx-auto py-12">
        <Card>
          <CardHeader>
            <CardTitle>Sign in to manage profile & settings</CardTitle>
            <CardDescription>Save your default currency, preferred bank/card, and notification settings.</CardDescription>
          </CardHeader>
          <CardContent className="flex gap-3">
            <Link to="/login">
              <Button>Sign in</Button>
            </Link>
            <Link to="/register">
              <Button variant="outline">Create account</Button>
            </Link>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Profile & Settings</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Manage your account preferences and log actual settled transactions to compare against estimates.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2 items-start">
        <Card>
          <CardHeader>
            <CardTitle>Account preferences</CardTitle>
            <CardDescription>{user.email}</CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                setSavedMsg(null)
                saveProfileMutation.mutate()
              }}
              className="space-y-4"
            >
              {savedMsg && <Alert tone="success">{savedMsg}</Alert>}
              {saveProfileMutation.isError && <Alert tone="error">{extractErrorMessage(saveProfileMutation.error)}</Alert>}

              <div>
                <Label htmlFor="prof-name">Full name</Label>
                <Input id="prof-name" required value={fullName} onChange={(e) => setFullName(e.target.value)} />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label htmlFor="prof-currency">Default currency</Label>
                  <Select
                    id="prof-currency"
                    value={defaultCurrency}
                    onChange={(e) => setDefaultCurrency(e.target.value)}
                  >
                    {(currenciesQ.data ?? [{ code: 'USD', name: 'US Dollar' }]).map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.code}
                      </option>
                    ))}
                  </Select>
                </div>
                <div>
                  <Label htmlFor="prof-theme">Appearance</Label>
                  <Select
                    id="prof-theme"
                    value={themePref}
                    onChange={(e) => setThemePref(e.target.value as 'light' | 'dark' | 'system')}
                  >
                    <option value="system">System default</option>
                    <option value="light">Light mode</option>
                    <option value="dark">Dark mode</option>
                  </Select>
                </div>
              </div>

              <div>
                <Label htmlFor="prof-bank">Preferred bank</Label>
                <Select
                  id="prof-bank"
                  value={preferredBankId}
                  onChange={(e) => setPreferredBankId(e.target.value)}
                >
                  <option value="">None</option>
                  {banksQ.data?.map((b) => (
                    <option key={b.id} value={String(b.id)}>
                      {b.name}
                    </option>
                  ))}
                </Select>
              </div>

              <div>
                <Label htmlFor="prof-card">Preferred card</Label>
                <Select
                  id="prof-card"
                  value={preferredCardId}
                  onChange={(e) => setPreferredCardId(e.target.value)}
                >
                  <option value="">None</option>
                  {cardsQ.data?.map((c) => (
                    <option key={c.id} value={String(c.id)}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </div>

              <label className="flex items-center gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={notifyInApp}
                  onChange={(e) => setNotifyInApp(e.target.checked)}
                />
                <span>Enable in-app rate threshold notifications</span>
              </label>

              <Button type="submit" disabled={saveProfileMutation.isPending}>
                {saveProfileMutation.isPending ? 'Saving...' : 'Save preferences'}
              </Button>
            </form>
          </CardContent>
        </Card>

        {/* Reported actual settlements */}
        <Card>
          <CardHeader>
            <CardTitle>Log actual settled transaction</CardTitle>
            <CardDescription>
              Record what your bank actually posted (never enter card numbers, CVV, or PIN).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                reportTxMutation.mutate()
              }}
              className="space-y-3"
            >
              {reportTxMutation.isError && <Alert tone="error">{extractErrorMessage(reportTxMutation.error)}</Alert>}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label htmlFor="rep-curr">Currency</Label>
                  <Select id="rep-curr" value={repCurrency} onChange={(e) => setRepCurrency(e.target.value)}>
                    {(currenciesQ.data ?? [{ code: 'USD', name: 'US Dollar' }])
                      .filter((c) => c.code !== 'INR')
                      .map((c) => (
                        <option key={c.code} value={c.code}>
                          {c.code}
                        </option>
                      ))}
                  </Select>
                </div>
                <div>
                  <Label htmlFor="rep-date">Transaction date</Label>
                  <Input id="rep-date" type="date" required value={repDate} onChange={(e) => setRepDate(e.target.value)} />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label htmlFor="rep-amt">Foreign amount</Label>
                  <Input
                    id="rep-amt"
                    type="number"
                    step="any"
                    required
                    value={repAmount}
                    onChange={(e) => setRepAmount(e.target.value)}
                    placeholder="100"
                  />
                </div>
                <div>
                  <Label htmlFor="rep-inr">Actual INR charged</Label>
                  <Input
                    id="rep-inr"
                    type="number"
                    step="0.01"
                    required
                    value={repActualInr}
                    onChange={(e) => setRepActualInr(e.target.value)}
                    placeholder="8900.00"
                  />
                </div>
              </div>
              <div>
                <Label htmlFor="rep-notes">Notes (optional)</Label>
                <Input
                  id="rep-notes"
                  value={repNotes}
                  onChange={(e) => setRepNotes(e.target.value)}
                  placeholder="Merchant or settlement note"
                />
              </div>
              <Button type="submit" variant="secondary" disabled={reportTxMutation.isPending}>
                {reportTxMutation.isPending ? 'Saving...' : 'Record settlement'}
              </Button>
            </form>

            {reportedQ.data && reportedQ.data.length > 0 && (
              <div className="border-t border-border pt-3 divide-y divide-border text-sm">
                {reportedQ.data.slice(0, 5).map((tx) => (
                  <div key={tx.id} className="py-2 flex items-center justify-between gap-2">
                    <div>
                      <p className="font-medium">
                        {formatNumber(tx.amount, 2)} {tx.source_currency}
                      </p>
                      <p className="text-xs text-muted-foreground">{tx.transaction_date}</p>
                    </div>
                    <div className="text-right tabular-nums">
                      <p className="font-semibold">{formatINR(tx.actual_inr_charged)}</p>
                      {tx.difference_inr !== null && (
                        <p className="text-xs text-muted-foreground">Diff: {formatINR(tx.difference_inr)}</p>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Watchlist Preferences */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle>Watchlist preferences</CardTitle>
            <CardDescription>
              Your saved currency pairs and active rate-threshold alerts.
            </CardDescription>
          </div>
          <Link to="/tracker" className="text-xs font-medium text-[var(--accent-blue)] hover:underline">
            Add or edit pairs
          </Link>
        </CardHeader>
        <CardContent>
          {!watchlistQ.data?.length ? (
            <p className="text-sm text-muted-foreground">
              No currency pairs on your watchlist yet. Visit the{' '}
              <Link to="/tracker" className="text-[var(--accent-blue)] hover:underline">
                Rate & Fee Tracker
              </Link>{' '}
              to add pairs and configure threshold alerts.
            </p>
          ) : (
            <div className="divide-y divide-border text-sm">
              {watchlistQ.data.map((w) => (
                <div key={w.id} className="py-2.5 flex items-center justify-between gap-3">
                  <div>
                    <p className="font-medium">
                      {w.base} / {w.quote}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {w.alert_below ? `Alert ≤ ₹${w.alert_below}` : ''}
                      {w.alert_below && w.alert_above ? ' · ' : ''}
                      {w.alert_above ? `Alert ≥ ₹${w.alert_above}` : ''}
                      {!w.alert_below && !w.alert_above ? 'No threshold alerts configured' : ''}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-semibold tabular-nums">
                      {w.current_rate ? `₹${formatNumber(w.current_rate, 4)}` : '—'}
                    </span>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => deleteWatchMutation.mutate(w.id)}
                      aria-label={`Remove ${w.base}/${w.quote} from watchlist`}
                    >
                      <Trash2 className="h-4 w-4 text-muted-foreground" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
