import React, { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Eye, FileUp, HelpCircle, History, ScanSearch, Trash2 } from 'lucide-react'
import { api, extractErrorMessage } from '@/api/client'
import type { Currency, HiddenFeeAnalysis, HiddenFeeHistoryItem } from '@/api/types'
import { useAuth } from '@/context/AuthContext'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label, Select } from '@/components/ui/input'
import { Alert } from '@/components/ui/alert'
import { AnalysisReportView, AnalysisStatusBadge } from '@/components/hidden-fees/AnalysisReportView'
import { DocumentUploadPanel } from '@/components/hidden-fees/DocumentUploadPanel'
import { formatINR, formatNumber } from '@/lib/utils'

const COMMON_INDIAN_BANKS = [
  'HDFC Bank',
  'SBI Card / State Bank of India',
  'ICICI Bank',
  'Axis Bank',
  'Kotak Mahindra Bank',
  'IndusInd Bank',
  'IDFC FIRST Bank',
  'Yes Bank',
  'Federal Bank',
  'Standard Chartered',
]

function FieldTip({ text }: { text: string }) {
  return (
    <span className="inline-flex items-center ml-1 text-muted-foreground cursor-help" title={text} aria-label={text}>
      <HelpCircle className="h-3.5 w-3.5" />
    </span>
  )
}

export function HiddenFeePage() {
  const { user } = useAuth()
  const { id } = useParams<{ id?: string }>()
  const navigate = useNavigate()
  const qc = useQueryClient()

  const [activeTab, setActiveTab] = useState<'analyze' | 'upload' | 'history'>('analyze')

  // Form fields (all 12 required inputs + double-count guard)
  const [description, setDescription] = useState('')
  const [bankName, setBankName] = useState('')
  const [cardType, setCardType] = useState<'debit' | 'credit'>('credit')
  const [foreignCurrency, setForeignCurrency] = useState('USD')
  const [foreignAmount, setForeignAmount] = useState('')
  const [txDate, setTxDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [bankRate, setBankRate] = useState('')
  const [refRate, setRefRate] = useState('')
  const [actualInr, setActualInr] = useState('')
  const [fxFee, setFxFee] = useState('')
  const [gstInr, setGstInr] = useState('')
  const [otherCharges, setOtherCharges] = useState('')
  const [feesIncludedInRate, setFeesIncludedInRate] = useState(false)
  const [clientError, setClientError] = useState<string | null>(null)
  const [latestResult, setLatestResult] = useState<HiddenFeeAnalysis | null>(null)

  const currenciesQ = useQuery({
    queryKey: ['currencies'],
    queryFn: async () => (await api.get<Currency[]>('/forex/currencies')).data,
    staleTime: 600_000,
  })

  const historyQ = useQuery({
    queryKey: ['hidden-fee-history'],
    queryFn: async () => (await api.get<HiddenFeeHistoryItem[]>('/hidden-fees/history')).data,
  })

  const singleReportQ = useQuery({
    queryKey: ['hidden-fee-report', id],
    queryFn: async () => (await api.get<HiddenFeeAnalysis>(`/hidden-fees/${id}`)).data,
    enabled: Boolean(id),
  })

  const analyzeMutation = useMutation({
    mutationFn: async () => {
      const payload: Record<string, unknown> = {
        description: description.trim(),
        bank_name: bankName.trim(),
        card_type: cardType,
        foreign_currency: foreignCurrency,
        foreign_amount: foreignAmount.trim(),
        transaction_date: txDate,
        actual_inr_debit: actualInr.trim(),
        fees_included_in_bank_rate: feesIncludedInRate,
      }
      if (bankRate.trim()) payload.bank_exchange_rate = bankRate.trim()
      if (refRate.trim()) payload.reference_exchange_rate = refRate.trim()
      if (fxFee.trim()) payload.foreign_tx_fee_inr = fxFee.trim()
      if (gstInr.trim()) payload.gst_inr = gstInr.trim()
      if (otherCharges.trim()) payload.other_charges_inr = otherCharges.trim()

      const { data } = await api.post<HiddenFeeAnalysis>('/hidden-fees/analyze', payload)
      return data
    },
    onSuccess: (data) => {
      setLatestResult(data)
      void qc.invalidateQueries({ queryKey: ['hidden-fee-history'] })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: async (txId: number) => {
      await api.delete(`/hidden-fees/${txId}`)
      return txId
    },
    onSuccess: (deletedId) => {
      if (latestResult?.id === deletedId) setLatestResult(null)
      void qc.invalidateQueries({ queryKey: ['hidden-fee-history'] })
      if (id && Number(id) === deletedId) {
        navigate('/hidden-fees')
        setActiveTab('history')
      }
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setClientError(null)
    if (!description.trim()) {
      setClientError('Please enter a transaction description.')
      return
    }
    if (!bankName.trim()) {
      setClientError('Please enter your bank name.')
      return
    }
    if (!foreignAmount.trim() || Number(foreignAmount) <= 0) {
      setClientError('Foreign transaction amount must be greater than zero.')
      return
    }
    if (!actualInr.trim() || Number(actualInr) <= 0) {
      setClientError('Actual INR amount debited must be greater than zero.')
      return
    }
    if (bankRate.trim() && Number(bankRate) <= 0) {
      setClientError('Bank exchange rate must be greater than zero.')
      return
    }
    if (refRate.trim() && Number(refRate) <= 0) {
      setClientError('Reference exchange rate must be greater than zero.')
      return
    }
    for (const [val, name] of [
      [fxFee, 'Foreign transaction fee'],
      [gstInr, 'GST amount'],
      [otherCharges, 'Other charges'],
    ] as const) {
      if (val.trim() && Number(val) < 0) {
        setClientError(`${name} cannot be negative.`)
        return
      }
    }
    analyzeMutation.mutate()
  }

  const nonInrCurrencies = (
    currenciesQ.data ?? [
      { code: 'USD', name: 'United States Dollar' },
      { code: 'EUR', name: 'Euro' },
      { code: 'GBP', name: 'British Pound' },
    ]
  ).filter((c) => c.code !== 'INR')

  // Individual saved report view (/hidden-fees/:id)
  if (id) {
    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              navigate('/hidden-fees')
              setActiveTab('history')
            }}
          >
            <ArrowLeft className="h-4 w-4" />
            Back to transaction history
          </Button>
          {singleReportQ.data && (
            <Button
              variant="destructive"
              size="sm"
              disabled={deleteMutation.isPending}
              onClick={() => deleteMutation.mutate(singleReportQ.data.id)}
            >
              <Trash2 className="h-4 w-4" />
              Delete record
            </Button>
          )}
        </div>

        {singleReportQ.isLoading ? (
          <Card>
            <CardContent className="py-16">
              <div className="h-32 rounded bg-muted animate-pulse" />
            </CardContent>
          </Card>
        ) : singleReportQ.isError ? (
          <Alert tone="error" title="Could not load transaction report">
            {extractErrorMessage(singleReportQ.error)}
          </Alert>
        ) : singleReportQ.data ? (
          <AnalysisReportView report={singleReportQ.data} />
        ) : null}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Page Header & Tab Switcher */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <ScanSearch className="h-6 w-6 text-[var(--success)]" />
            Hidden Fee Detection
          </h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Compare your actual INR card debit against reference exchange rates to see exactly where your money went.
          </p>
        </div>

        <div role="tablist" aria-label="Hidden Fee Detection views" className="inline-flex rounded-md border border-border bg-card p-1 self-start">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'analyze'}
            onClick={() => setActiveTab('analyze')}
            className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
              activeTab === 'analyze'
                ? 'bg-emerald-600 text-white'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            <ScanSearch className="h-4 w-4" />
            Analyze Transaction
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'upload'}
            onClick={() => setActiveTab('upload')}
            className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
              activeTab === 'upload'
                ? 'bg-emerald-600 text-white'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            <FileUp className="h-4 w-4" />
            Upload Document
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'history'}
            onClick={() => setActiveTab('history')}
            className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
              activeTab === 'history'
                ? 'bg-emerald-600 text-white'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            <History className="h-4 w-4" />
            Transaction History ({historyQ.data?.length ?? 0})
          </button>
        </div>
      </div>

      {activeTab === 'upload' ? (
        <DocumentUploadPanel
          currencies={currenciesQ.data ?? []}
          onAnalysisConfirmed={(report) => {
            setLatestResult(report)
            setActiveTab('analyze')
          }}
        />
      ) : activeTab === 'analyze' ? (
        <div className="grid gap-6 xl:grid-cols-12 items-start">
          {/* A. Transaction Input Form */}
          <Card className="xl:col-span-5">
            <CardHeader>
              <CardTitle>Manual transaction entry</CardTitle>
              <CardDescription>
                Enter details from your bank or card statement. Optional fields help narrow down unexplained charges.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSubmit} className="space-y-4" noValidate>
                <div>
                  <Label htmlFor="hfd-desc">Transaction description</Label>
                  <Input
                    id="hfd-desc"
                    required
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="e.g. AWS Cloud Invoice / Hotel Booking Paris"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <Label htmlFor="hfd-bank">Bank name</Label>
                    <Input
                      id="hfd-bank"
                      list="indian-banks-list"
                      required
                      value={bankName}
                      onChange={(e) => setBankName(e.target.value)}
                      placeholder="e.g. HDFC Bank"
                    />
                    <datalist id="indian-banks-list">
                      {COMMON_INDIAN_BANKS.map((b) => (
                        <option key={b} value={b} />
                      ))}
                    </datalist>
                  </div>

                  <div>
                    <Label htmlFor="hfd-card-type">Card type</Label>
                    <Select
                      id="hfd-card-type"
                      value={cardType}
                      onChange={(e) => setCardType(e.target.value as 'debit' | 'credit')}
                    >
                      <option value="credit">Credit Card</option>
                      <option value="debit">Debit Card</option>
                    </Select>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <Label htmlFor="hfd-currency">Transaction currency</Label>
                    <Select
                      id="hfd-currency"
                      value={foreignCurrency}
                      onChange={(e) => setForeignCurrency(e.target.value)}
                    >
                      {nonInrCurrencies.map((c) => (
                        <option key={c.code} value={c.code}>
                          {c.code} — {c.name}
                        </option>
                      ))}
                    </Select>
                  </div>

                  <div>
                    <Label htmlFor="hfd-amount">Foreign amount ({foreignCurrency})</Label>
                    <Input
                      id="hfd-amount"
                      type="number"
                      step="any"
                      min="0.01"
                      required
                      value={foreignAmount}
                      onChange={(e) => setForeignAmount(e.target.value)}
                      placeholder="100.00"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <Label htmlFor="hfd-date">Transaction date</Label>
                    <Input
                      id="hfd-date"
                      type="date"
                      required
                      max={new Date().toISOString().slice(0, 10)}
                      value={txDate}
                      onChange={(e) => setTxDate(e.target.value)}
                    />
                  </div>

                  <div>
                    <Label htmlFor="hfd-actual">
                      Actual INR debited
                      <FieldTip text="Total INR amount posted on your bank or card statement for this transaction." />
                    </Label>
                    <Input
                      id="hfd-actual"
                      type="number"
                      step="0.01"
                      min="0.01"
                      required
                      value={actualInr}
                      onChange={(e) => setActualInr(e.target.value)}
                      placeholder="8850.00"
                    />
                  </div>
                </div>

                {/* Optional Exchange Rates */}
                <div className="border-t border-border pt-3 space-y-3">
                  <p className="text-xs font-semibold text-muted-foreground">Exchange rates (Optional)</p>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <Label htmlFor="hfd-bank-rate" className="text-xs">
                        Bank exchange rate <span className="text-muted-foreground font-normal">(Optional)</span>
                        <FieldTip text="Conversion rate shown on your card statement, if available." />
                      </Label>
                      <Input
                        id="hfd-bank-rate"
                        type="number"
                        step="any"
                        min="0"
                        value={bankRate}
                        onChange={(e) => setBankRate(e.target.value)}
                        placeholder="e.g. 86.20"
                      />
                    </div>
                    <div>
                      <Label htmlFor="hfd-ref-rate" className="text-xs">
                        Reference rate <span className="text-muted-foreground font-normal">(Optional)</span>
                        <FieldTip text="Leave blank to automatically fetch the historical/latest reference rate." />
                      </Label>
                      <Input
                        id="hfd-ref-rate"
                        type="number"
                        step="any"
                        min="0"
                        value={refRate}
                        onChange={(e) => setRefRate(e.target.value)}
                        placeholder="Auto-fetched if blank"
                      />
                    </div>
                  </div>
                </div>

                {/* Optional Separately Reported Charges */}
                <div className="border-t border-border pt-3 space-y-3">
                  <p className="text-xs font-semibold text-muted-foreground">
                    Separately reported statement charges in INR (Optional)
                  </p>
                  <div className="grid grid-cols-3 gap-2.5">
                    <div>
                      <Label htmlFor="hfd-fxfee" className="text-xs">
                        FX Fee <span className="text-muted-foreground font-normal">(Opt.)</span>
                        <FieldTip text="Separately billed foreign currency markup or cross-currency fee in INR." />
                      </Label>
                      <Input
                        id="hfd-fxfee"
                        type="number"
                        step="0.01"
                        min="0"
                        value={fxFee}
                        onChange={(e) => setFxFee(e.target.value)}
                        placeholder="0.00"
                      />
                    </div>
                    <div>
                      <Label htmlFor="hfd-gst" className="text-xs">
                        GST <span className="text-muted-foreground font-normal">(Opt.)</span>
                        <FieldTip text="Separately billed GST amount in INR. ForexLens never assumes GST." />
                      </Label>
                      <Input
                        id="hfd-gst"
                        type="number"
                        step="0.01"
                        min="0"
                        value={gstInr}
                        onChange={(e) => setGstInr(e.target.value)}
                        placeholder="0.00"
                      />
                    </div>
                    <div>
                      <Label htmlFor="hfd-other" className="text-xs">
                        Other <span className="text-muted-foreground font-normal">(Opt.)</span>
                        <FieldTip text="Any other separately listed surcharge (e.g. ATM or merchant fee) in INR." />
                      </Label>
                      <Input
                        id="hfd-other"
                        type="number"
                        step="0.01"
                        min="0"
                        value={otherCharges}
                        onChange={(e) => setOtherCharges(e.target.value)}
                        placeholder="0.00"
                      />
                    </div>
                  </div>

                  {bankRate.trim() && (
                    <label className="flex items-start gap-2 text-xs text-muted-foreground cursor-pointer pt-1">
                      <input
                        type="checkbox"
                        checked={feesIncludedInRate}
                        onChange={(e) => setFeesIncludedInRate(e.target.checked)}
                        className="mt-0.5"
                      />
                      <span>
                        My entered bank exchange rate already includes the separately listed fees (prevents
                        double-counting).
                      </span>
                    </label>
                  )}
                </div>

                {clientError && <Alert tone="error">{clientError}</Alert>}
                {analyzeMutation.isError && <Alert tone="error">{extractErrorMessage(analyzeMutation.error)}</Alert>}

                <Button
                  type="submit"
                  className="w-full bg-emerald-600 hover:bg-emerald-700 text-white"
                  disabled={analyzeMutation.isPending}
                >
                  {analyzeMutation.isPending ? 'Analyzing Transaction...' : 'Analyze Transaction'}
                </Button>
              </form>
            </CardContent>
          </Card>

          {/* B. Analysis Results Dashboard */}
          <div className="xl:col-span-7">
            {latestResult ? (
              <AnalysisReportView report={latestResult} />
            ) : (
              <Card>
                <CardContent className="py-16 text-center space-y-2.5">
                  <ScanSearch className="h-10 w-10 mx-auto text-[var(--success)] opacity-80" />
                  <p className="text-base font-semibold">Ready to analyze your international transaction</p>
                  <p className="text-sm text-muted-foreground max-w-md mx-auto">
                    Enter your transaction amount, currency, and actual INR debit. ForexLens will compare it against
                    reference rates using exact Python Decimal math, isolate identifiable charges, and flag any
                    unexplained difference transparently.
                  </p>
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      ) : (
        /* C. Transaction History */
        <Card>
          <CardHeader>
            <CardTitle>Analyzed transaction history</CardTitle>
            <CardDescription>
              Open any past analysis to inspect the full classified breakdown and explanation, or delete records you no
              longer need.
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            {historyQ.isLoading ? (
              <div className="p-6">
                <div className="h-28 rounded bg-muted animate-pulse" />
              </div>
            ) : historyQ.isError ? (
              <div className="p-5">
                <Alert tone="error">{extractErrorMessage(historyQ.error, 'Could not load transaction history.')}</Alert>
              </div>
            ) : !historyQ.data?.length ? (
              <div className="py-14 text-center space-y-3 px-4">
                <p className="text-sm font-medium">No transactions analyzed yet</p>
                <p className="text-xs text-muted-foreground">
                  Switch to Analyze Transaction to inspect your first international card charge.
                </p>
                <Button size="sm" onClick={() => setActiveTab('analyze')}>
                  Analyze a transaction
                </Button>
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead className="bg-muted/60 text-left text-xs text-muted-foreground border-y border-border">
                  <tr>
                    <th className="px-4 py-3 font-medium">Date</th>
                    <th className="px-4 py-3 font-medium">Description & Bank</th>
                    <th className="px-4 py-3 font-medium text-right">Foreign Amt</th>
                    <th className="px-4 py-3 font-medium text-right">Actual Debit</th>
                    <th className="px-4 py-3 font-medium text-right">Extra Cost</th>
                    <th className="px-4 py-3 font-medium text-right">Unexplained</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {historyQ.data.map((item) => (
                    <tr key={item.id} className="hover:bg-muted/40">
                      <td className="px-4 py-3 text-xs text-muted-foreground whitespace-nowrap">
                        {item.transaction_date}
                      </td>
                      <td className="px-4 py-3">
                        <p className="font-medium text-foreground">{item.description}</p>
                        <p className="text-xs text-muted-foreground capitalize">
                          {item.bank_name} · {item.card_type} card
                        </p>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums whitespace-nowrap">
                        {formatNumber(item.foreign_amount, 2)} {item.foreign_currency}
                      </td>
                      <td className="px-4 py-3 text-right font-semibold tabular-nums whitespace-nowrap">
                        {formatINR(item.actual_inr_debit)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums whitespace-nowrap">
                        {item.total_additional_cost_inr !== null ? formatINR(item.total_additional_cost_inr) : '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums whitespace-nowrap text-[var(--warning)]">
                        {item.unexplained_difference_inr !== null ? formatINR(item.unexplained_difference_inr) : '—'}
                      </td>
                      <td className="px-4 py-3">
                        <AnalysisStatusBadge status={item.analysis_status} />
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => navigate(`/hidden-fees/${item.id}`)}
                            aria-label={`View report for ${item.description}`}
                          >
                            <Eye className="h-3.5 w-3.5" />
                            View
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            disabled={deleteMutation.isPending}
                            onClick={() => deleteMutation.mutate(item.id)}
                            aria-label={`Delete ${item.description}`}
                          >
                            <Trash2 className="h-4 w-4 text-muted-foreground" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
