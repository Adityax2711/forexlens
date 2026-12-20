import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { HelpCircle, Lightbulb, ShieldAlert } from 'lucide-react'
import type { ChargeStatus, HiddenFeeAnalysis, HiddenFeeStatus } from '@/api/types'
import { Alert } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { formatDateTime, formatINR, formatNumber } from '@/lib/utils'

function InfoTip({ text }: { text: string }) {
  return (
    <span className="inline-flex items-center ml-1 text-muted-foreground cursor-help" title={text} aria-label={text}>
      <HelpCircle className="h-3.5 w-3.5" />
    </span>
  )
}

export function ChargeStatusBadge({ status }: { status: ChargeStatus }) {
  switch (status) {
    case 'verified':
      return <Badge variant="verified">Verified</Badge>
    case 'user_provided':
      return <Badge variant="demo">User-provided</Badge>
    case 'estimated':
      return <Badge variant="unverified">Estimated</Badge>
    case 'unexplained':
      return <Badge variant="destructive">Unexplained</Badge>
  }
}

export function AnalysisStatusBadge({ status }: { status: HiddenFeeStatus }) {
  switch (status) {
    case 'complete':
      return <Badge variant="verified">Fully attributed</Badge>
    case 'partial':
      return <Badge variant="unverified">Partially attributed</Badge>
    case 'unverified_difference':
      return <Badge variant="destructive">Unverified difference</Badge>
    case 'incomplete_data':
      return <Badge variant="default">Incomplete rate data</Badge>
  }
}

const CHARGE_COLORS: Record<string, string> = {
  currency_conversion_difference: '#10b981',
  foreign_transaction_fee: '#3b82f6',
  gst: '#0ea5e9',
  other_identifiable_charges: '#64748b',
  unexplained_difference: '#f59e0b',
}

export function AnalysisReportView({ report }: { report: HiddenFeeAnalysis }) {
  const comparisonData =
    report.reference_inr_amount !== null
      ? [
          { name: 'Reference INR Cost', amount: Number(report.reference_inr_amount), fill: '#10b981' },
          { name: 'Actual INR Debit', amount: Number(report.actual_inr_debit), fill: '#1d4ed8' },
        ]
      : []

  const breakdownChartData = report.charges
    .filter((c) => Number(c.amount_inr) !== 0)
    .map((c) => ({
      name:
        c.category === 'currency_conversion_difference'
          ? 'Rate Diff'
          : c.category === 'foreign_transaction_fee'
            ? 'FX Fee'
            : c.category === 'gst'
              ? 'GST'
              : c.category === 'other_identifiable_charges'
                ? 'Other'
                : 'Unexplained',
      amount: Number(c.amount_inr),
      fill: CHARGE_COLORS[c.category] || '#10b981',
    }))

  const hasPositiveUnexplained =
    report.unexplained_difference_inr !== null && Number(report.unexplained_difference_inr) > 0

  return (
    <div className="space-y-5">
      {/* Header Banner */}
      <Card className="border-emerald-500/30">
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <CardDescription>
                {report.bank_name} · {report.card_type === 'credit' ? 'Credit card' : 'Debit card'} ·{' '}
                {report.transaction_date}
              </CardDescription>
              <CardTitle className="text-xl mt-0.5">{report.description}</CardTitle>
            </div>
            <AnalysisStatusBadge status={report.analysis_status} />
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {/* Primary Metric Grid */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-md border border-border bg-muted/30 p-3.5">
              <p className="text-xs text-muted-foreground">Original transaction</p>
              <p className="text-lg font-bold tabular-nums mt-1">
                {formatNumber(report.foreign_amount, 2)} {report.foreign_currency}
              </p>
              <p className="text-[11px] text-muted-foreground mt-0.5">
                Effective rate: ₹{formatNumber(report.effective_exchange_rate, 4)}
              </p>
            </div>

            <div className="rounded-md border border-emerald-500/30 bg-emerald-500/5 p-3.5">
              <p className="text-xs text-muted-foreground">
                Estimated INR (reference)
                <InfoTip text="Foreign amount multiplied by the mid-market reference exchange rate." />
              </p>
              <p className="text-lg font-bold tabular-nums text-[var(--success)] mt-1">
                {report.reference_inr_amount ? formatINR(report.reference_inr_amount) : 'Unavailable'}
              </p>
              <p className="text-[11px] text-muted-foreground mt-0.5">
                {report.reference_exchange_rate
                  ? `Ref rate: ₹${formatNumber(report.reference_exchange_rate, 4)} (${report.reference_rate_source.replace('_', ' ')})`
                  : 'No reference rate available'}
              </p>
            </div>

            <div className="rounded-md border border-border bg-muted/30 p-3.5">
              <p className="text-xs text-muted-foreground">Actual INR debit</p>
              <p className="text-lg font-bold tabular-nums mt-1">{formatINR(report.actual_inr_debit)}</p>
              <p className="text-[11px] text-muted-foreground mt-0.5">
                {report.bank_exchange_rate
                  ? `Bank rate: ₹${formatNumber(report.bank_exchange_rate, 4)}`
                  : 'Bank rate: Not provided'}
              </p>
            </div>

            <div className="rounded-md border border-border bg-muted/30 p-3.5">
              <p className="text-xs text-muted-foreground">
                Overall extra cost vs reference
                <InfoTip text="Actual INR debited minus the estimated INR equivalent at the reference rate." />
              </p>
              <p className="text-lg font-bold tabular-nums mt-1">
                {report.total_additional_cost_inr !== null ? formatINR(report.total_additional_cost_inr) : 'Unavailable'}
              </p>
              <p className="text-[11px] text-muted-foreground mt-0.5">
                {report.additional_cost_pct !== null ? `${Number(report.additional_cost_pct).toFixed(2)}% above reference` : '—'}
              </p>
            </div>
          </div>

          {/* Secondary Breakdown Metrics */}
          <div className="grid gap-3 sm:grid-cols-3 text-sm pt-2 border-t border-border">
            <div>
              <p className="text-xs text-muted-foreground">
                Exchange rate difference
                <InfoTip text="Difference caused by the bank's conversion rate compared to the reference rate." />
              </p>
              <p className="font-semibold tabular-nums mt-0.5">
                {report.exchange_rate_diff_inr !== null ? formatINR(report.exchange_rate_diff_inr) : 'Not calculable'}
              </p>
              {report.exchange_rate_diff !== null && (
                <p className="text-[11px] text-muted-foreground">
                  {Number(report.exchange_rate_diff) >= 0 ? '+' : ''}
                  {formatNumber(report.exchange_rate_diff, 4)} INR / {report.foreign_currency}
                </p>
              )}
            </div>
            <div>
              <p className="text-xs text-muted-foreground">
                Identifiable additional fees
                <InfoTip text="Sum of conversion rate difference (if calculable) plus user-provided or verified fees and GST." />
              </p>
              <p className="font-semibold tabular-nums mt-0.5">{formatINR(report.identifiable_charges_inr)}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">
                Total unexplained difference
                <InfoTip text="Remaining gap between actual INR debit and all identified components." />
              </p>
              <p
                className={`font-semibold tabular-nums mt-0.5 ${
                  hasPositiveUnexplained ? 'text-[var(--warning)]' : 'text-foreground'
                }`}
              >
                {report.unexplained_difference_inr !== null ? formatINR(report.unexplained_difference_inr) : 'Unavailable'}
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Required Unverified Cost Notice */}
      {report.unverified_cost_notice && (
        <Alert tone="warning" title={report.unverified_cost_notice}>
          {report.explanation.unexplained_note}
        </Alert>
      )}

      {/* Warnings */}
      {report.warnings.length > 0 && (
        <Alert tone="info" title="Analysis notices">
          <ul className="list-disc pl-4 space-y-1">
            {report.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </Alert>
      )}

      {/* Charts Row */}
      {comparisonData.length > 0 && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Reference cost vs actual INR debit</CardTitle>
              <CardDescription>Visual comparison of mid-market equivalent against bank debit</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={comparisonData} margin={{ top: 10, right: 16, left: 8, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                    <XAxis dataKey="name" tick={{ fontSize: 12, fill: 'var(--muted-foreground)' }} />
                    <YAxis tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} />
                    <Tooltip
                      formatter={(v) => [formatINR(Number(v)), 'Amount']}
                      contentStyle={{
                        backgroundColor: 'var(--card)',
                        borderColor: 'var(--border)',
                        borderRadius: '0.5rem',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="amount" radius={[4, 4, 0, 0]} maxBarSize={72}>
                      {comparisonData.map((entry, idx) => (
                        <Cell key={idx} fill={entry.fill} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Additional charge breakdown (INR)</CardTitle>
              <CardDescription>Detected charges grouped by attribution category</CardDescription>
            </CardHeader>
            <CardContent>
              {breakdownChartData.length === 0 ? (
                <div className="h-56 flex items-center justify-center text-sm text-muted-foreground">
                  No additional charges detected above the reference value.
                </div>
              ) : (
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={breakdownChartData} margin={{ top: 10, right: 16, left: 8, bottom: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} />
                      <YAxis tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} />
                      <Tooltip
                        formatter={(v) => [formatINR(Number(v)), 'INR']}
                        contentStyle={{
                          backgroundColor: 'var(--card)',
                          borderColor: 'var(--border)',
                          borderRadius: '0.5rem',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="amount" radius={[4, 4, 0, 0]} maxBarSize={64}>
                        {breakdownChartData.map((entry, idx) => (
                          <Cell key={idx} fill={entry.fill} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Classified Charge Breakdown Table */}
      <Card>
        <CardHeader>
          <CardTitle>Classified charge breakdown</CardTitle>
          <CardDescription>
            Every component is explicitly tagged with its calculation method, data source, and confidence status.
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {report.charges.length === 0 ? (
            <p className="px-5 py-6 text-sm text-muted-foreground">
              No additional charges or unexplained differences were detected for this transaction.
            </p>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-muted/60 text-left text-xs text-muted-foreground border-y border-border">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Category</th>
                  <th className="px-4 py-2.5 font-medium text-right">Amount (INR)</th>
                  <th className="px-4 py-2.5 font-medium">Calculation method</th>
                  <th className="px-4 py-2.5 font-medium">Source of information</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {report.charges.map((c, idx) => (
                  <tr key={`${c.category}-${idx}`}>
                    <td className="px-4 py-3">
                      <p className="font-medium text-foreground">{c.label}</p>
                      {c.note && <p className="text-xs text-muted-foreground mt-0.5 max-w-md">{c.note}</p>}
                    </td>
                    <td className="px-4 py-3 text-right font-semibold tabular-nums">{formatINR(c.amount_inr)}</td>
                    <td className="px-4 py-3 text-xs text-muted-foreground max-w-xs">{c.calculation_method}</td>
                    <td className="px-4 py-3 text-xs text-muted-foreground max-w-xs">{c.source}</td>
                    <td className="px-4 py-3">
                      <ChargeStatusBadge status={c.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      {/* Deterministic Financial Insights & Explanation */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Lightbulb className="h-4 w-4 text-[var(--success)]" />
            <CardTitle className="text-base">Financial insights & explanation</CardTitle>
          </div>
          <CardDescription>Generated deterministically from your exact Decimal calculation results.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-sm leading-relaxed">
          <p className="text-foreground">{report.explanation.summary}</p>

          {report.explanation.identified_charges.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-xs font-semibold text-foreground">Identified charges</p>
              <ul className="list-disc pl-5 space-y-1 text-xs text-muted-foreground">
                {report.explanation.identified_charges.map((item, i) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {report.explanation.unexplained_note && !report.unverified_cost_notice && (
            <div className="rounded-md border border-border bg-muted/40 p-3 text-xs text-muted-foreground flex gap-2">
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-[var(--warning)]" />
              <span>{report.explanation.unexplained_note}</span>
            </div>
          )}

          <div className="space-y-1.5">
            <p className="text-xs font-semibold text-foreground">How to improve this analysis</p>
            <ul className="list-disc pl-5 space-y-1 text-xs text-muted-foreground">
              {report.explanation.improvement_suggestions.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ul>
          </div>

          <div className="border-t border-border pt-3 text-xs text-muted-foreground space-y-1">
            <p>Analyzed on: {formatDateTime(report.created_at)}</p>
            {report.assumptions.map((a, i) => (
              <p key={i}>• {a}</p>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
