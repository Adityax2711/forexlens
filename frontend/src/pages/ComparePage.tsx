import React, { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChevronDown, ChevronUp, Trophy } from 'lucide-react'
import { api, extractErrorMessage } from '@/api/client'
import type { Bank, CardItem, CompareOut, Currency, FeeRule } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label, Select } from '@/components/ui/input'
import { Badge, VerificationBadge } from '@/components/ui/badge'
import { Alert } from '@/components/ui/alert'
import { formatDateTime, formatINR, formatNumber } from '@/lib/utils'

const ALL_TYPES = ['credit', 'debit', 'forex'] as const

function formatTxFee(rule: FeeRule | null): string {
  if (!rule) return '—'
  const parts: string[] = []
  if (Number(rule.fee_pct) > 0) parts.push(`${Number(rule.fee_pct)}%`)
  if (Number(rule.fee_fixed_inr) > 0) parts.push(`₹${Number(rule.fee_fixed_inr)}`)
  return parts.length > 0 ? parts.join(' + ') : 'None'
}

function formatCardAnnualFee(joining: string | null, annual: string | null): string {
  if (joining === null && annual === null) return 'Not recorded'
  const j = joining !== null ? `₹${Number(joining).toLocaleString('en-IN')}` : '—'
  const a = annual !== null ? `₹${Number(annual).toLocaleString('en-IN')}` : '—'
  return j === a ? `${j} + GST` : `${j} / ${a}`
}

export function ComparePage() {
  const [params] = useSearchParams()
  const [amount, setAmount] = useState(params.get('amount') || '1000')
  const [currency, setCurrency] = useState(params.get('currency') || 'USD')
  const [txType, setTxType] = useState<'purchase' | 'atm'>('purchase')
  const [bankId, setBankId] = useState('')
  const [types, setTypes] = useState<string[]>([...ALL_TYPES])
  const [includeDemo, setIncludeDemo] = useState(true)
  const [selectedCardIds, setSelectedCardIds] = useState<number[]>([])
  const [expandedCardId, setExpandedCardId] = useState<number | null>(null)

  const currenciesQ = useQuery({
    queryKey: ['currencies'],
    queryFn: async () => (await api.get<Currency[]>('/forex/currencies')).data,
    staleTime: 600_000,
  })

  const banksQ = useQuery({
    queryKey: ['banks'],
    queryFn: async () => (await api.get<Bank[]>('/banks')).data,
    staleTime: 600_000,
  })

  const allCardsQ = useQuery({
    queryKey: ['cards', includeDemo],
    queryFn: async () => (await api.get<CardItem[]>(`/cards?include_demo=${includeDemo}`)).data,
    staleTime: 600_000,
  })

  const compareMutation = useMutation({
    mutationFn: async () => {
      const payload: Record<string, unknown> = {
        amount: amount.trim(),
        source_currency: currency,
        transaction_type: txType,
        include_demo: includeDemo,
      }
      if (selectedCardIds.length > 0) {
        payload.card_ids = selectedCardIds
      } else {
        if (bankId) payload.bank_id = Number(bankId)
        if (types.length > 0 && types.length < ALL_TYPES.length) payload.card_types = types
      }
      const { data } = await api.post<CompareOut>('/cards/compare', payload)
      return data
    },
  })

  useEffect(() => {
    compareMutation.mutate()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const toggleType = (t: string) => {
    setTypes((prev) => (prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]))
  }

  const toggleCardSelection = (id: number) => {
    setSelectedCardIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    compareMutation.mutate()
  }

  const data = compareMutation.data
  const chartData =
    data?.rows.map((r) => ({
      name: r.card.name.length > 22 ? r.card.name.slice(0, 22) + '…' : r.card.name,
      total: Number(r.total_cost),
      overhead: Number(r.overhead),
    })) ?? []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">International Card Comparison</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Compare Indian debit, credit, and forex cards side by side for the exact same foreign transaction.
        </p>
      </div>

      {/* Filter Bar */}
      <Card>
        <CardContent className="pt-5">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <Label htmlFor="cmp-amount">Amount</Label>
                <Input
                  id="cmp-amount"
                  type="number"
                  step="any"
                  min="1"
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                />
              </div>
              <div>
                <Label htmlFor="cmp-currency">Currency</Label>
                <Select id="cmp-currency" value={currency} onChange={(e) => setCurrency(e.target.value)}>
                  {(currenciesQ.data ?? [{ code: 'USD', name: 'US Dollar' }])
                    .filter((c) => c.code !== 'INR')
                    .map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.code} — {c.name}
                      </option>
                    ))}
                </Select>
              </div>
              <div>
                <Label htmlFor="cmp-bank">Bank filter</Label>
                <Select
                  id="cmp-bank"
                  value={bankId}
                  onChange={(e) => setBankId(e.target.value)}
                  disabled={selectedCardIds.length > 0}
                >
                  <option value="">All banks</option>
                  {banksQ.data?.map((b) => (
                    <option key={b.id} value={String(b.id)}>
                      {b.name}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <Label htmlFor="cmp-tx">Transaction type</Label>
                <Select
                  id="cmp-tx"
                  value={txType}
                  onChange={(e) => setTxType(e.target.value as 'purchase' | 'atm')}
                >
                  <option value="purchase">Card purchase</option>
                  <option value="atm">ATM withdrawal</option>
                </Select>
              </div>
            </div>

            {/* Multi-card picker */}
            {allCardsQ.data && allCardsQ.data.length > 0 && (
              <div className="space-y-2 border-t border-border pt-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-muted-foreground">
                    Select specific cards to compare ({selectedCardIds.length || 'all matching'}):
                  </span>
                  {selectedCardIds.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setSelectedCardIds([])}
                      className="text-[var(--accent-blue)] hover:underline cursor-pointer"
                    >
                      Clear selection
                    </button>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {allCardsQ.data.map((c) => {
                    const active = selectedCardIds.includes(c.id)
                    return (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => toggleCardSelection(c.id)}
                        className={`rounded-md border px-2.5 py-1 text-xs transition-colors cursor-pointer ${
                          active
                            ? 'bg-primary text-primary-foreground border-primary font-medium'
                            : 'bg-muted/40 text-foreground border-border hover:bg-muted'
                        }`}
                      >
                        {c.name}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
              <div className="flex flex-wrap items-center gap-4 text-sm">
                <span className="text-muted-foreground font-medium">Card types:</span>
                {ALL_TYPES.map((t) => (
                  <label key={t} className="inline-flex items-center gap-1.5 cursor-pointer capitalize">
                    <input
                      type="checkbox"
                      checked={types.includes(t)}
                      onChange={() => toggleType(t)}
                      disabled={selectedCardIds.length > 0}
                      className="rounded border-input"
                    />
                    <span>{t}</span>
                  </label>
                ))}
                <label className="inline-flex items-center gap-1.5 cursor-pointer ml-2">
                  <input
                    type="checkbox"
                    checked={includeDemo}
                    onChange={(e) => {
                      setIncludeDemo(e.target.checked)
                      setSelectedCardIds([])
                    }}
                    className="rounded border-input"
                  />
                  <span>Include DEMO DATA cards</span>
                </label>
              </div>

              <Button
                type="submit"
                disabled={compareMutation.isPending || (selectedCardIds.length === 0 && types.length === 0)}
              >
                {compareMutation.isPending ? 'Comparing...' : 'Compare cards'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {compareMutation.isError && <Alert tone="error">{extractErrorMessage(compareMutation.error)}</Alert>}

      {data && (
        <>
          {/* Summary Strip */}
          <div className="grid gap-4 sm:grid-cols-3">
            <Card>
              <CardContent className="pt-5">
                <p className="text-xs text-muted-foreground">Reference value ({data.source_currency} → INR)</p>
                <p className="text-xl font-bold tabular-nums mt-1">{formatINR(data.reference_inr)}</p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Rate {formatNumber(data.rate.rate, 4)} ({data.rate.provider}, {data.rate.rate_date})
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-5">
                <p className="text-xs text-muted-foreground">Lowest estimated cost</p>
                <p className="text-xl font-bold tabular-nums mt-1 text-[var(--success)]">
                  {data.rows[0] ? formatINR(data.rows[0].total_cost) : '—'}
                </p>
                <p className="text-xs text-muted-foreground mt-0.5 truncate">
                  {data.rows[0]?.card.name || 'No cards available'}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-5">
                <p className="text-xs text-muted-foreground">Estimated spread (cheapest vs highest)</p>
                <p className="text-xl font-bold tabular-nums mt-1">{formatINR(data.max_savings)}</p>
                <p className="text-xs text-muted-foreground mt-0.5">{data.rows.length} cards ranked</p>
              </CardContent>
            </Card>
          </div>

          {/* Visual overhead chart */}
          {chartData.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Estimated fees & markup overhead by card (INR)</CardTitle>
                <CardDescription>Lower bars indicate lower extra cost above the mid-market reference value.</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} margin={{ top: 8, right: 16, left: 8, bottom: 28 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} interval={0} angle={-15} textAnchor="end" />
                      <YAxis tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} />
                      <Tooltip
                        formatter={(v) => [formatINR(Number(v)), 'Overhead above reference']}
                        contentStyle={{
                          backgroundColor: 'var(--card)',
                          borderColor: 'var(--border)',
                          borderRadius: '0.5rem',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="overhead" fill="var(--primary)" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Ranked Comparison Table */}
          <Card>
            <CardHeader>
              <CardTitle>Ranked card comparison</CardTitle>
              <CardDescription>Click any row to inspect the itemized fee breakdown, limitations, and data source.</CardDescription>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-muted/60 text-left text-xs text-muted-foreground border-y border-border">
                  <tr>
                    <th className="px-4 py-3 font-medium">Rank</th>
                    <th className="px-4 py-3 font-medium">Card & Bank</th>
                    <th className="px-4 py-3 font-medium">Type</th>
                    <th className="px-4 py-3 font-medium text-right">Markup</th>
                    <th className="px-4 py-3 font-medium text-right">Txn Fee</th>
                    <th className="px-4 py-3 font-medium text-right">Joining / Annual</th>
                    <th className="px-4 py-3 font-medium text-right">Est. Total (INR)</th>
                    <th className="px-4 py-3 font-medium text-right">vs Lowest</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {data.rows.map((row) => {
                    const isOpen = expandedCardId === row.card.id
                    return (
                      <React.Fragment key={row.card.id}>
                        <tr
                          className={
                            row.is_lowest
                              ? 'bg-[var(--success-bg)]/40 hover:bg-[var(--success-bg)]/60 cursor-pointer'
                              : 'hover:bg-muted/40 cursor-pointer'
                          }
                          onClick={() => setExpandedCardId(isOpen ? null : row.card.id)}
                        >
                          <td className="px-4 py-3 font-semibold tabular-nums">
                            {row.is_lowest ? (
                              <span className="inline-flex items-center gap-1 text-[var(--success)]">
                                <Trophy className="h-3.5 w-3.5" /> #{row.rank}
                              </span>
                            ) : (
                              `#${row.rank}`
                            )}
                          </td>
                          <td className="px-4 py-3">
                            <p className="font-medium">{row.card.name}</p>
                            <p className="text-xs text-muted-foreground">{row.card.bank_name}</p>
                          </td>
                          <td className="px-4 py-3 capitalize">
                            <Badge>{row.card.card_type}</Badge>
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {row.card.current_rule ? `${Number(row.card.current_rule.markup_pct)}%` : '—'}
                          </td>
                          <td className="px-4 py-3 text-right font-mono text-xs">
                            {formatTxFee(row.card.current_rule)}
                          </td>
                          <td className="px-4 py-3 text-right text-xs text-muted-foreground tabular-nums">
                            {formatCardAnnualFee(row.card.joining_fee_inr, row.card.annual_fee_inr)}
                          </td>
                          <td className="px-4 py-3 text-right font-semibold tabular-nums">
                            {formatINR(row.total_cost)}
                          </td>
                          <td className="px-4 py-3 text-right tabular-nums text-muted-foreground">
                            {row.is_lowest ? 'Lowest' : `+${formatINR(row.extra_vs_cheapest)}`}
                          </td>
                          <td className="px-4 py-3">
                            <VerificationBadge
                              status={row.fee_data.verification_status}
                              isDemo={row.fee_data.is_demo}
                            />
                          </td>
                          <td className="px-4 py-3 text-right text-muted-foreground">
                            {isOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                          </td>
                        </tr>
                        {isOpen && (
                          <tr className="bg-muted/20">
                            <td colSpan={10} className="px-6 py-4 space-y-3">
                              <div className="grid sm:grid-cols-2 gap-4 text-xs">
                                <div className="space-y-1.5">
                                  <p className="font-semibold text-foreground">Itemized breakdown</p>
                                  {row.line_items.map((li) => (
                                    <div key={li.key} className="flex justify-between gap-2">
                                      <span className={li.charged ? 'text-foreground' : 'text-muted-foreground italic'}>
                                        {li.label}
                                      </span>
                                      <span className="tabular-nums font-medium">{formatINR(li.amount_inr)}</span>
                                    </div>
                                  ))}
                                </div>
                                <div className="space-y-1.5 text-muted-foreground">
                                  <p className="font-semibold text-foreground">Limitations & data provenance</p>
                                  <p>{row.fee_data.limitations || 'No extra limitations recorded.'}</p>
                                  {row.card.notes && <p>{row.card.notes}</p>}
                                  <p>Effective from: {row.fee_data.effective_from}</p>
                                  <p>Last verified: {formatDateTime(row.fee_data.last_verified_at)}</p>
                                  {row.fee_data.source_reference && <p>Source: {row.fee_data.source_reference}</p>}
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    )
                  })}
                </tbody>
              </table>
            </CardContent>
          </Card>

          {/* Unavailable Cards */}
          {data.unavailable.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Cards without {txType} fee data ({data.unavailable.length})</CardTitle>
                <CardDescription>ForexLens does not guess missing charges.</CardDescription>
              </CardHeader>
              <CardContent className="divide-y divide-border text-sm">
                {data.unavailable.map((u) => (
                  <div key={u.card.id} className="py-2 flex items-center justify-between gap-3">
                    <span>
                      {u.card.name} ({u.card.bank_name})
                    </span>
                    <span className="text-xs text-muted-foreground">{u.reason}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          <p className="text-xs text-muted-foreground">{data.disclaimer}</p>
        </>
      )}
    </div>
  )
}
