import React, { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MessageSquare, Plus, Trash2 } from 'lucide-react'
import { api, extractErrorMessage } from '@/api/client'
import type { Bank, CalculateOut, CardItem, Currency } from '@/api/types'
import { useAuth } from '@/context/AuthContext'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label, Select } from '@/components/ui/input'
import { Badge, VerificationBadge } from '@/components/ui/badge'
import { Alert } from '@/components/ui/alert'
import { formatDateTime, formatINR, formatNumber } from '@/lib/utils'

interface ExtraRow {
  label: string
  amount_inr: string
}

export function CalculatorPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const qc = useQueryClient()

  const [amount, setAmount] = useState('1000')
  const [sourceCurrency, setSourceCurrency] = useState(user?.default_currency || 'USD')
  const [destinationCurrency, setDestinationCurrency] = useState('INR')
  const [bankId, setBankId] = useState<string>('')
  const [cardTypeFilter, setCardTypeFilter] = useState<string>('')
  const [cardId, setCardId] = useState<string>('')
  const [txType, setTxType] = useState<'purchase' | 'atm'>('purchase')
  const [customMarkup, setCustomMarkup] = useState('')
  const [customGst, setCustomGst] = useState('')
  const [rateOverride, setRateOverride] = useState('')
  const [extras, setExtras] = useState<ExtraRow[]>([])
  const [clientError, setClientError] = useState<string | null>(null)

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

  const cardsQ = useQuery({
    queryKey: ['cards'],
    queryFn: async () => (await api.get<CardItem[]>('/cards')).data,
    staleTime: 600_000,
  })

  const filteredCards = useMemo(() => {
    let list = cardsQ.data ?? []
    if (bankId) list = list.filter((c) => String(c.bank_id) === bankId)
    if (cardTypeFilter) list = list.filter((c) => c.card_type === cardTypeFilter)
    return list
  }, [cardsQ.data, bankId, cardTypeFilter])

  const selectedCard = useMemo(
    () => (cardsQ.data ?? []).find((c) => String(c.id) === cardId) ?? null,
    [cardsQ.data, cardId],
  )

  useEffect(() => {
    if (cardId && !filteredCards.some((c) => String(c.id) === cardId)) {
      setCardId('')
    }
  }, [filteredCards, cardId])

  const calcMutation = useMutation({
    mutationFn: async () => {
      const payload: Record<string, unknown> = {
        amount: amount.trim(),
        source_currency: sourceCurrency,
        destination_currency: destinationCurrency,
        transaction_type: txType,
      }
      if (cardId && destinationCurrency === 'INR') {
        payload.card_id = Number(cardId)
      }
      if (customMarkup.trim() && destinationCurrency === 'INR') {
        payload.custom_markup_pct = customMarkup.trim()
      }
      if (customGst.trim() && destinationCurrency === 'INR') {
        payload.custom_gst_pct = customGst.trim()
      }
      if (rateOverride.trim()) {
        payload.conversion_rate_override = rateOverride.trim()
      }
      const validExtras = extras
        .filter((e) => e.label.trim() && e.amount_inr.trim())
        .map((e) => ({ label: e.label.trim(), amount_inr: e.amount_inr.trim() }))
      if (validExtras.length > 0) {
        payload.additional_charges = validExtras
      }
      const { data } = await api.post<CalculateOut>('/forex/calculate', payload)
      return data
    },
    onSuccess: () => {
      if (user) {
        void qc.invalidateQueries({ queryKey: ['recent-calculations'] })
      }
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setClientError(null)
    const numAmt = Number(amount)
    if (!amount.trim() || !Number.isFinite(numAmt) || numAmt <= 0) {
      setClientError('Enter a transaction amount greater than zero.')
      return
    }
    if (sourceCurrency === destinationCurrency) {
      setClientError('Source and destination currencies must be different.')
      return
    }
    if (customMarkup.trim() && (Number(customMarkup) < 0 || Number(customMarkup) > 100)) {
      setClientError('Custom forex markup must be between 0% and 100%.')
      return
    }
    if (customGst.trim() && (Number(customGst) < 0 || Number(customGst) > 100)) {
      setClientError('Custom GST must be between 0% and 100%.')
      return
    }
    calcMutation.mutate()
  }

  const addExtra = () => setExtras((prev) => [...prev, { label: '', amount_inr: '' }])
  const removeExtra = (idx: number) => setExtras((prev) => prev.filter((_, i) => i !== idx))
  const updateExtra = (idx: number, field: keyof ExtraRow, val: string) =>
    setExtras((prev) => prev.map((row, i) => (i === idx ? { ...row, [field]: val } : row)))

  const result = calcMutation.data

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Forex Cost Calculator</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Estimate your total INR outflow with backend Decimal precision — separating reference rate, bank markup,
          transaction fees, and GST without double counting.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12 items-start">
        {/* Input Form */}
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Transaction details</CardTitle>
            <CardDescription>All monetary calculations run on the Python Decimal backend.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label htmlFor="calc-src">Source currency</Label>
                  <Select
                    id="calc-src"
                    value={sourceCurrency}
                    onChange={(e) => setSourceCurrency(e.target.value)}
                  >
                    {(currenciesQ.data ?? [{ code: 'USD', name: 'US Dollar' }]).map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.code} — {c.name}
                      </option>
                    ))}
                  </Select>
                </div>
                <div>
                  <Label htmlFor="calc-dst">Destination</Label>
                  <Select
                    id="calc-dst"
                    value={destinationCurrency}
                    onChange={(e) => setDestinationCurrency(e.target.value)}
                  >
                    {(currenciesQ.data ?? [{ code: 'INR', name: 'Indian Rupee' }]).map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.code} — {c.name}
                      </option>
                    ))}
                  </Select>
                </div>
              </div>

              <div>
                <Label htmlFor="calc-amount">Transaction amount ({sourceCurrency})</Label>
                <Input
                  id="calc-amount"
                  type="number"
                  step="any"
                  min="0.01"
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  placeholder="1000"
                />
              </div>

              {destinationCurrency === 'INR' && (
                <>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <Label htmlFor="calc-bank">Indian bank</Label>
                      <Select id="calc-bank" value={bankId} onChange={(e) => setBankId(e.target.value)}>
                        <option value="">All banks</option>
                        {banksQ.data?.map((b) => (
                          <option key={b.id} value={String(b.id)}>
                            {b.name}
                          </option>
                        ))}
                      </Select>
                    </div>
                    <div>
                      <Label htmlFor="calc-card-type">Card type</Label>
                      <Select
                        id="calc-card-type"
                        value={cardTypeFilter}
                        onChange={(e) => setCardTypeFilter(e.target.value)}
                      >
                        <option value="">All types</option>
                        <option value="credit">Credit card</option>
                        <option value="debit">Debit card</option>
                        <option value="forex">Forex card</option>
                      </Select>
                    </div>
                  </div>

                  <div>
                    <Label htmlFor="calc-card">Card</Label>
                    <Select id="calc-card" value={cardId} onChange={(e) => setCardId(e.target.value)}>
                      <option value="">No card (reference conversion or custom markup)</option>
                      {filteredCards.map((c) => (
                        <option key={c.id} value={String(c.id)}>
                          {c.name} ({c.card_type})
                        </option>
                      ))}
                    </Select>
                    {selectedCard?.current_rule && (
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <span>
                          Configured: <strong className="text-foreground">{Number(selectedCard.current_rule.markup_pct)}%</strong>{' '}
                          markup, <strong className="text-foreground">{Number(selectedCard.current_rule.gst_pct)}%</strong> GST
                        </span>
                        <VerificationBadge
                          status={selectedCard.current_rule.verification_status}
                          isDemo={selectedCard.is_demo}
                        />
                      </div>
                    )}
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <Label htmlFor="calc-markup">Forex markup % (optional)</Label>
                      <Input
                        id="calc-markup"
                        type="number"
                        step="0.01"
                        min="0"
                        max="100"
                        value={customMarkup}
                        onChange={(e) => setCustomMarkup(e.target.value)}
                        placeholder={
                          selectedCard?.current_rule
                            ? `Card default: ${Number(selectedCard.current_rule.markup_pct)}%`
                            : 'e.g. 3.5'
                        }
                      />
                    </div>
                    <div>
                      <Label htmlFor="calc-gst">GST % (optional)</Label>
                      <Input
                        id="calc-gst"
                        type="number"
                        step="0.01"
                        min="0"
                        max="100"
                        value={customGst}
                        onChange={(e) => setCustomGst(e.target.value)}
                        placeholder={
                          selectedCard?.current_rule
                            ? `Card default: ${Number(selectedCard.current_rule.gst_pct)}%`
                            : '18'
                        }
                      />
                    </div>
                  </div>

                  <div>
                    <Label htmlFor="calc-type">Transaction type</Label>
                    <Select
                      id="calc-type"
                      value={txType}
                      onChange={(e) => setTxType(e.target.value as 'purchase' | 'atm')}
                    >
                      <option value="purchase">Card purchase / online payment</option>
                      <option value="atm">International ATM withdrawal</option>
                    </Select>
                  </div>
                </>
              )}

              <div>
                <Label htmlFor="calc-override">Card-network conversion rate override (optional)</Label>
                <Input
                  id="calc-override"
                  type="number"
                  step="any"
                  min="0"
                  value={rateOverride}
                  onChange={(e) => setRateOverride(e.target.value)}
                  placeholder="Leave blank to use reference rate"
                />
              </div>

              <div className="space-y-2 pt-1">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium">Additional disclosed charges (INR)</span>
                  <Button type="button" variant="ghost" size="sm" onClick={addExtra}>
                    <Plus className="h-3.5 w-3.5" />
                    Add charge
                  </Button>
                </div>
                {extras.map((row, idx) => (
                  <div key={idx} className="flex gap-2 items-center">
                    <Input
                      placeholder="Label (e.g. ATM operator fee)"
                      value={row.label}
                      onChange={(e) => updateExtra(idx, 'label', e.target.value)}
                    />
                    <Input
                      type="number"
                      step="0.01"
                      min="0"
                      className="w-28"
                      placeholder="INR"
                      value={row.amount_inr}
                      onChange={(e) => updateExtra(idx, 'amount_inr', e.target.value)}
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      onClick={() => removeExtra(idx)}
                      aria-label="Remove charge"
                    >
                      <Trash2 className="h-4 w-4 text-muted-foreground" />
                    </Button>
                  </div>
                ))}
              </div>

              {clientError && <Alert tone="error">{clientError}</Alert>}
              {calcMutation.isError && (
                <Alert tone="error">{extractErrorMessage(calcMutation.error)}</Alert>
              )}

              <Button type="submit" className="w-full" disabled={calcMutation.isPending}>
                {calcMutation.isPending ? 'Calculating...' : 'Calculate estimated cost'}
              </Button>
            </form>
          </CardContent>
        </Card>

        {/* Results Panel */}
        <div className="lg:col-span-7 space-y-4">
          {!result ? (
            <Card>
              <CardContent className="py-16 text-center space-y-2">
                <p className="text-base font-medium">Enter a transaction to see the full cost breakdown</p>
                <p className="text-sm text-muted-foreground max-w-md mx-auto">
                  We separate the reference rate, base INR value, bank forex markup, transaction fees, and GST so you
                  can see exactly what you are paying before you transact.
                </p>
              </CardContent>
            </Card>
          ) : (
            <>
              {/* Top summary */}
              <Card>
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardDescription>
                        Estimated total for {formatNumber(result.foreign_amount, 2)} {result.source_currency}
                      </CardDescription>
                      <p className="text-3xl font-bold tabular-nums mt-1">
                        {result.destination_currency === 'INR'
                          ? formatINR(result.total_cost)
                          : `${formatNumber(result.total_cost, 2)} ${result.destination_currency}`}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {result.fee_data && (
                        <VerificationBadge
                          status={result.fee_data.verification_status}
                          isDemo={result.fee_data.is_demo}
                        />
                      )}
                      {result.rate.is_demo && <Badge variant="demo">DEMO RATE</Badge>}
                      {result.rate.is_stale && <Badge variant="unverified">Stale rate</Badge>}
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  {/* Distinct financial metrics */}
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 pt-2 border-t border-border text-sm">
                    <div>
                      <p className="text-xs text-muted-foreground">Reference rate</p>
                      <p className="font-semibold tabular-nums">{formatNumber(result.concepts.reference_rate, 4)}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Base INR value</p>
                      <p className="font-semibold tabular-nums">{formatINR(result.reference_inr)}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Network conv. rate</p>
                      <p className="font-semibold tabular-nums">
                        {formatNumber(result.concepts.estimated_conversion_rate, 4)}
                      </p>
                      <p className="text-[11px] text-muted-foreground">
                        {result.concepts.estimated_conversion_rate_source === 'user_supplied'
                          ? 'User-supplied'
                          : 'Est. from reference'}
                      </p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Effective rate</p>
                      <p className="font-semibold tabular-nums">{formatNumber(result.effective_rate, 4)}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Total overhead</p>
                      <p className="font-semibold tabular-nums">
                        {formatINR(result.overhead)} ({Number(result.overhead_pct).toFixed(2)}%)
                      </p>
                    </div>
                  </div>

                  {/* Itemised breakdown */}
                  <div className="rounded-md border border-border overflow-hidden">
                    <table className="w-full text-sm">
                      <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
                        <tr>
                          <th className="px-4 py-2.5 font-medium">Component</th>
                          <th className="px-4 py-2.5 font-medium text-right">Amount ({result.destination_currency})</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {result.line_items.map((item) => (
                          <tr key={item.key} className={!item.charged ? 'bg-muted/30 text-muted-foreground' : ''}>
                            <td className="px-4 py-2.5">
                              <p className={item.charged ? 'font-medium text-foreground' : 'italic'}>{item.label}</p>
                              {item.note && <p className="text-xs text-muted-foreground mt-0.5">{item.note}</p>}
                            </td>
                            <td className="px-4 py-2.5 text-right tabular-nums font-medium">
                              {item.charged ? '' : '('}
                              {result.destination_currency === 'INR'
                                ? formatINR(item.amount_inr)
                                : formatNumber(item.amount_inr, 2)}
                              {item.charged ? '' : ')'}
                            </td>
                          </tr>
                        ))}
                        <tr className="bg-secondary/60 font-semibold">
                          <td className="px-4 py-3">Estimated total transaction cost</td>
                          <td className="px-4 py-3 text-right tabular-nums">
                            {result.destination_currency === 'INR'
                              ? formatINR(result.total_cost)
                              : formatNumber(result.total_cost, 2)}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>

                  {/* Action shortcuts */}
                  <div className="flex flex-wrap gap-2">
                    {result.id && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => navigate(`/assistant?calculationId=${result.id}`)}
                      >
                        <MessageSquare className="h-4 w-4" />
                        Explain this result in AI Assistant
                      </Button>
                    )}
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        navigate(`/compare?amount=${encodeURIComponent(amount)}&currency=${sourceCurrency}`)
                      }
                    >
                      Compare all cards for this transaction
                    </Button>
                  </div>
                </CardContent>
              </Card>

              {/* Warnings */}
              {result.warnings.length > 0 && (
                <Alert tone="warning" title="Data notices">
                  <ul className="list-disc pl-4 space-y-1">
                    {result.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </Alert>
              )}

              {/* Assumptions, Source & Disclaimer */}
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm">Assumptions, data source & settlement disclaimer</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3 text-xs text-muted-foreground leading-relaxed">
                  <div className="grid sm:grid-cols-2 gap-2">
                    <p>
                      <span className="font-medium text-foreground">Rate source:</span> {result.rate.provider} (date:{' '}
                      {result.rate.rate_date})
                    </p>
                    <p>
                      <span className="font-medium text-foreground">Rate fetched:</span>{' '}
                      {formatDateTime(result.rate.fetched_at)}
                    </p>
                    <p>
                      <span className="font-medium text-foreground">Calculation timestamp:</span>{' '}
                      {formatDateTime(result.calculated_at)}
                    </p>
                    <p>
                      <span className="font-medium text-foreground">Actual final settlement:</span> Determined by
                      issuing bank at posting
                    </p>
                  </div>
                  <ul className="list-disc pl-4 space-y-1">
                    {result.assumptions.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                  <p className="border-t border-border pt-2 text-foreground/80">{result.disclaimer}</p>
                </CardContent>
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
