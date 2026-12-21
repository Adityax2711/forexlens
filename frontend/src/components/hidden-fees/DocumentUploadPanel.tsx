import React, { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import axios from 'axios'
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  FileSpreadsheet,
  FileText,
  Image as ImageIcon,
  Loader2,
  SlidersHorizontal,
  Trash2,
  Upload,
  X,
  XCircle,
} from 'lucide-react'
import { api, extractErrorMessage } from '@/api/client'
import type {
  Currency,
  DocumentStatus,
  DocumentSummary,
  ExtractedFieldMeta,
  ExtractedFieldStatus,
  ExtractedTransaction,
  HiddenFeeAnalysis,
} from '@/api/types'
import { Alert } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label, Select } from '@/components/ui/input'
import { formatINR, formatNumber } from '@/lib/utils'

const MAX_BYTES = 10 * 1024 * 1024
const ACCEPTED_EXTS = ['.pdf', '.jpg', '.jpeg', '.png', '.csv']

const STAGES: { key: string; label: string }[] = [
  { key: 'uploaded', label: 'Document uploaded' },
  { key: 'validating', label: 'Document validation' },
  { key: 'extracting_text', label: 'Text extraction' },
  { key: 'extracting_transactions', label: 'Transaction extraction' },
  { key: 'validating_data', label: 'Data validation' },
  { key: 'awaiting_review', label: 'Awaiting user review' },
]

const CSV_MAPPING_FIELDS: { key: string; label: string }[] = [
  { key: 'date', label: 'Transaction Date' },
  { key: 'description', label: 'Description / Merchant' },
  { key: 'debit', label: 'INR Debit Amount' },
  { key: 'credit', label: 'Credit / Refund' },
  { key: 'currency', label: 'Foreign Currency' },
  { key: 'foreign_amount', label: 'Foreign Amount' },
  { key: 'exchange_rate', label: 'Bank Exchange Rate' },
  { key: 'fx_fee', label: 'Foreign Txn Fee (INR)' },
  { key: 'gst', label: 'GST (INR)' },
  { key: 'other_charges', label: 'Other Charges (INR)' },
]

function ConfidenceBadge({ status, confidence }: { status: ExtractedFieldStatus; confidence?: number | null }) {
  const confSuffix =
    typeof confidence === 'number' ? ` (${Math.round(confidence * 100)}%)` : ''
  switch (status) {
    case 'high_confidence':
      return <Badge variant="verified">High confidence{confSuffix}</Badge>
    case 'needs_review':
      return <Badge variant="unverified">Needs review{confSuffix}</Badge>
    case 'missing':
      return <Badge variant="default">Missing</Badge>
    case 'invalid':
      return <Badge variant="destructive">Invalid</Badge>
  }
}

function FieldLabelRow({
  htmlFor,
  label,
  meta,
  required,
}: {
  htmlFor: string
  label: string
  meta?: ExtractedFieldMeta
  required?: boolean
}) {
  return (
    <div className="flex items-center justify-between gap-2 mb-1.5">
      <Label htmlFor={htmlFor} className="mb-0 text-xs">
        {label} {required ? <span className="text-destructive">*</span> : <span className="text-muted-foreground font-normal">(Optional)</span>}
      </Label>
      {meta && <ConfidenceBadge status={meta.status} confidence={meta.confidence} />}
    </div>
  )
}

export function DocumentUploadPanel({
  currencies,
  onAnalysisConfirmed,
}: {
  currencies: Currency[]
  onAnalysisConfirmed: (report: HiddenFeeAnalysis) => void
}) {
  const qc = useQueryClient()
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const [dragging, setDragging] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<number>(0)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)

  const [activeDocId, setActiveDocId] = useState<number | null>(null)
  const [selectedTxId, setSelectedTxId] = useState<number | null>(null)
  const [showCsvMapper, setShowCsvMapper] = useState(false)
  const [csvMappingDraft, setCsvMappingDraft] = useState<Record<string, string | null>>({})

  // Editable review form state
  const [description, setDescription] = useState('')
  const [txDate, setTxDate] = useState('')
  const [bankName, setBankName] = useState('')
  const [cardType, setCardType] = useState<'debit' | 'credit'>('credit')
  const [foreignCurrency, setForeignCurrency] = useState('USD')
  const [foreignAmount, setForeignAmount] = useState('')
  const [actualInr, setActualInr] = useState('')
  const [bankRate, setBankRate] = useState('')
  const [refRate, setRefRate] = useState('')
  const [fxFee, setFxFee] = useState('')
  const [gstInr, setGstInr] = useState('')
  const [otherCharges, setOtherCharges] = useState('')
  const [feesIncludedInRate, setFeesIncludedInRate] = useState(false)
  const [reviewError, setReviewError] = useState<string | null>(null)
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null)

  const docsQ = useQuery({
    queryKey: ['uploaded-documents'],
    queryFn: async () => (await api.get<DocumentSummary[]>('/hidden-fees/documents')).data,
  })

  const statusQ = useQuery({
    queryKey: ['document-status', activeDocId],
    queryFn: async () => (await api.get<DocumentStatus>(`/hidden-fees/documents/${activeDocId}/status`)).data,
    enabled: Boolean(activeDocId),
    refetchInterval: (query) => {
      const st = query.state.data?.processing_status
      if (!st || ['awaiting_review', 'confirmed', 'failed'].includes(st)) return false
      return 1200
    },
  })

  const txListQ = useQuery({
    queryKey: ['document-transactions', activeDocId],
    queryFn: async () =>
      (await api.get<ExtractedTransaction[]>(`/hidden-fees/documents/${activeDocId}/transactions`)).data,
    enabled: Boolean(
      activeDocId &&
        statusQ.data &&
        ['awaiting_review', 'confirmed'].includes(statusQ.data.processing_status),
    ),
  })

  // Sync CSV mapping draft when document status loads
  useEffect(() => {
    if (statusQ.data?.csv_columns?.mapping) {
      setCsvMappingDraft(statusQ.data.csv_columns.mapping)
    }
  }, [statusQ.data?.csv_columns])

  // Auto-select first extracted transaction once loaded
  useEffect(() => {
    if (txListQ.data && txListQ.data.length > 0) {
      const stillExists = txListQ.data.some((t) => t.id === selectedTxId)
      if (!stillExists) {
        setSelectedTxId(txListQ.data[0].id)
      }
    } else if (txListQ.data && txListQ.data.length === 0) {
      setSelectedTxId(null)
    }
  }, [txListQ.data, selectedTxId])

  const selectedTx = txListQ.data?.find((t) => t.id === selectedTxId) ?? null

  // Hydrate editable review fields when user picks a transaction
  useEffect(() => {
    if (!selectedTx) return
    setDescription(selectedTx.description ?? '')
    setTxDate(selectedTx.transaction_date ?? '')
    setBankName(selectedTx.bank_name ?? '')
    setCardType(selectedTx.card_type ?? 'credit')
    setForeignCurrency(selectedTx.foreign_currency ?? 'USD')
    setForeignAmount(selectedTx.foreign_amount ?? '')
    setActualInr(selectedTx.actual_inr_debit ?? '')
    setBankRate(selectedTx.bank_exchange_rate ?? '')
    setRefRate(selectedTx.reference_exchange_rate ?? '')
    setFxFee(selectedTx.foreign_tx_fee_inr ?? '')
    setGstInr(selectedTx.gst_inr ?? '')
    setOtherCharges(selectedTx.other_charges_inr ?? '')
    setFeesIncludedInRate(selectedTx.fees_included_in_bank_rate)
    setReviewError(null)
    setSaveSuccess(null)
  }, [selectedTx])

  const validateAndUpload = async (file: File) => {
    setUploadError(null)
    const lower = file.name.toLowerCase()
    if (!ACCEPTED_EXTS.some((ext) => lower.endsWith(ext))) {
      setUploadError('Unsupported file type. Please upload a PDF, JPG, PNG, or CSV document.')
      return
    }
    if (file.size === 0) {
      setUploadError('The selected file is empty.')
      return
    }
    if (file.size > MAX_BYTES) {
      setUploadError('File exceeds the 10 MB maximum upload limit.')
      return
    }

    const formData = new FormData()
    formData.append('file', file)
    const controller = new AbortController()
    abortRef.current = controller
    setUploading(true)
    setUploadProgress(0)

    try {
      const { data } = await api.post<DocumentStatus>('/hidden-fees/documents/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        signal: controller.signal,
        onUploadProgress: (evt) => {
          if (evt.total) {
            setUploadProgress(Math.round((evt.loaded / evt.total) * 100))
          }
        },
      })
      setActiveDocId(data.id)
      setSelectedTxId(null)
      setShowCsvMapper(false)
      void qc.invalidateQueries({ queryKey: ['uploaded-documents'] })
      void qc.invalidateQueries({ queryKey: ['document-status', data.id] })
      void qc.invalidateQueries({ queryKey: ['document-transactions', data.id] })
    } catch (err) {
      if (axios.isCancel(err)) {
        setUploadError('Upload cancelled.')
      } else {
        setUploadError(extractErrorMessage(err, 'Failed to upload document.'))
      }
    } finally {
      setUploading(false)
      abortRef.current = null
    }
  }

  const cancelUpload = () => {
    abortRef.current?.abort()
  }

  const buildOverridesPayload = () => {
    const out: Record<string, unknown> = {
      description: description.trim() || null,
      transaction_date: txDate || null,
      bank_name: bankName.trim() || null,
      card_type: cardType,
      foreign_currency: foreignCurrency,
      foreign_amount: foreignAmount.trim() || null,
      actual_inr_debit: actualInr.trim() || null,
      bank_exchange_rate: bankRate.trim() || null,
      reference_exchange_rate: refRate.trim() || null,
      foreign_tx_fee_inr: fxFee.trim() || null,
      gst_inr: gstInr.trim() || null,
      other_charges_inr: otherCharges.trim() || null,
      fees_included_in_bank_rate: feesIncludedInRate,
    }
    return out
  }

  const saveEditMutation = useMutation({
    mutationFn: async () => {
      if (!activeDocId || !selectedTx) throw new Error('No transaction selected')
      const { data } = await api.put<ExtractedTransaction>(
        `/hidden-fees/documents/${activeDocId}/transactions/${selectedTx.id}`,
        buildOverridesPayload(),
      )
      return data
    },
    onSuccess: () => {
      setSaveSuccess('Corrections saved and re-validated.')
      setReviewError(null)
      void qc.invalidateQueries({ queryKey: ['document-transactions', activeDocId] })
    },
    onError: (err) => setReviewError(extractErrorMessage(err)),
  })

  const confirmMutation = useMutation({
    mutationFn: async () => {
      if (!activeDocId || !selectedTx) throw new Error('No transaction selected')
      const { data } = await api.post<HiddenFeeAnalysis>(`/hidden-fees/documents/${activeDocId}/confirm`, {
        transaction_id: selectedTx.id,
        overrides: buildOverridesPayload(),
      })
      return data
    },
    onSuccess: (report) => {
      setReviewError(null)
      void qc.invalidateQueries({ queryKey: ['document-status', activeDocId] })
      void qc.invalidateQueries({ queryKey: ['document-transactions', activeDocId] })
      void qc.invalidateQueries({ queryKey: ['hidden-fee-history'] })
      onAnalysisConfirmed(report)
    },
    onError: (err) => setReviewError(extractErrorMessage(err)),
  })

  const remapCsvMutation = useMutation({
    mutationFn: async () => {
      if (!activeDocId) throw new Error('No active document')
      const { data } = await api.post<DocumentStatus>(`/hidden-fees/documents/${activeDocId}/remap-csv`, {
        mapping: csvMappingDraft,
      })
      return data
    },
    onSuccess: () => {
      setShowCsvMapper(false)
      void qc.invalidateQueries({ queryKey: ['document-status', activeDocId] })
      void qc.invalidateQueries({ queryKey: ['document-transactions', activeDocId] })
    },
  })

  const deleteDocMutation = useMutation({
    mutationFn: async (docId: number) => {
      await api.delete(`/hidden-fees/documents/${docId}`)
      return docId
    },
    onSuccess: (deletedId) => {
      if (activeDocId === deletedId) {
        setActiveDocId(null)
        setSelectedTxId(null)
      }
      void qc.invalidateQueries({ queryKey: ['uploaded-documents'] })
    },
  })

  const handleConfirm = (e: React.FormEvent) => {
    e.preventDefault()
    setReviewError(null)
    if (!description.trim() || !bankName.trim() || !txDate || !foreignAmount.trim() || !actualInr.trim()) {
      setReviewError('Please fill in all mandatory fields (description, date, bank name, foreign amount, and INR debit) before confirming.')
      return
    }
    confirmMutation.mutate()
  }

  const nonInrCurrencies = (
    currencies.length > 0
      ? currencies
      : [
          { code: 'USD', name: 'United States Dollar' },
          { code: 'EUR', name: 'Euro' },
          { code: 'GBP', name: 'British Pound' },
        ]
  ).filter((c) => c.code !== 'INR')

  const completedStageSet = new Set((statusQ.data?.stage_history ?? []).map((s) => s.stage))

  return (
    <div className="space-y-6">
      <div className="grid gap-6 xl:grid-cols-12 items-start">
        {/* Left column: Upload dropzone + Recent uploads + Processing pipeline status */}
        <div className="xl:col-span-5 space-y-5">
          <Card>
            <CardHeader>
              <CardTitle>Upload financial document</CardTitle>
              <CardDescription>
                Supports PDF statements/receipts, JPG/PNG images, and CSV exports (max 10 MB, one file at a time).
                Uploaded files are stored privately and never shared publicly.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div
                onDragOver={(e) => {
                  e.preventDefault()
                  setDragging(true)
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  e.preventDefault()
                  setDragging(false)
                  const file = e.dataTransfer.files?.[0]
                  if (file) void validateAndUpload(file)
                }}
                className={`rounded-lg border-2 border-dashed p-6 text-center transition-colors ${
                  dragging ? 'border-emerald-500 bg-emerald-500/10' : 'border-border bg-muted/20 hover:border-muted-foreground/50'
                }`}
              >
                <Upload className="h-8 w-8 mx-auto text-[var(--success)] mb-2" />
                <p className="text-sm font-medium">Drag and drop your statement or receipt here</p>
                <p className="text-xs text-muted-foreground mt-1">PDF, JPG, PNG, or CSV · up to 10 MB</p>

                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png,.csv"
                  className="hidden"
                  aria-label="Choose document file"
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (file) void validateAndUpload(file)
                    e.target.value = ''
                  }}
                />
                <div className="mt-4 flex justify-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={uploading}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    Browse files
                  </Button>
                  {uploading && (
                    <Button type="button" variant="destructive" size="sm" onClick={cancelUpload}>
                      <X className="h-3.5 w-3.5" />
                      Cancel upload
                    </Button>
                  )}
                </div>
              </div>

              {uploading && (
                <div className="space-y-1.5">
                  <div className="flex justify-between text-xs text-muted-foreground">
                    <span>Uploading & extracting...</span>
                    <span>{uploadProgress}%</span>
                  </div>
                  <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
                    <div
                      className="h-full bg-emerald-500 transition-all duration-150"
                      style={{ width: `${Math.max(uploadProgress, 10)}%` }}
                    />
                  </div>
                </div>
              )}

              {uploadError && <Alert tone="error">{uploadError}</Alert>}
            </CardContent>
          </Card>

          {/* 6-Stage Processing Status */}
          {statusQ.data && (
            <Card>
              <CardHeader className="pb-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <CardTitle className="text-sm truncate">{statusQ.data.original_filename}</CardTitle>
                    <CardDescription className="text-xs">
                      {statusQ.data.file_type.toUpperCase()} · {(statusQ.data.file_size_bytes / 1024).toFixed(1)} KB
                      {statusQ.data.extraction_method ? ` · Method: ${statusQ.data.extraction_method}` : ''}
                    </CardDescription>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => deleteDocMutation.mutate(statusQ.data.id)}
                    aria-label="Delete uploaded document"
                    title="Delete uploaded document"
                  >
                    <Trash2 className="h-4 w-4 text-muted-foreground" />
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <ol className="space-y-2 text-xs">
                  {STAGES.map((st, idx) => {
                    const isDone =
                      completedStageSet.has(st.key) ||
                      statusQ.data.processing_status === 'confirmed'
                    const isFailed =
                      statusQ.data.processing_status === 'failed' &&
                      !isDone &&
                      idx === completedStageSet.size
                    const isCurrent =
                      statusQ.data.processing_status === st.key &&
                      !['awaiting_review', 'confirmed', 'failed'].includes(st.key)
                    return (
                      <li key={st.key} className="flex items-center gap-2.5">
                        {isFailed ? (
                          <XCircle className="h-4 w-4 text-destructive shrink-0" />
                        ) : isDone ? (
                          <CheckCircle2 className="h-4 w-4 text-[var(--success)] shrink-0" />
                        ) : isCurrent ? (
                          <Loader2 className="h-4 w-4 text-[var(--accent-blue)] animate-spin shrink-0" />
                        ) : (
                          <Circle className="h-4 w-4 text-muted-foreground/40 shrink-0" />
                        )}
                        <span className={isDone ? 'text-foreground font-medium' : 'text-muted-foreground'}>
                          {idx + 1}. {st.label}
                        </span>
                      </li>
                    )
                  })}
                </ol>

                {statusQ.data.error_message && (
                  <Alert tone="error" title="Document processing failed">
                    {statusQ.data.error_message}
                  </Alert>
                )}

                {statusQ.data.warnings.length > 0 && (
                  <Alert tone="warning" title="Extraction notices">
                    <ul className="list-disc pl-4 space-y-0.5 text-xs">
                      {statusQ.data.warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </Alert>
                )}

                {statusQ.data.file_type === 'csv' && statusQ.data.csv_columns && (
                  <div className="pt-1">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="w-full"
                      onClick={() => setShowCsvMapper((s) => !s)}
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5" />
                      {showCsvMapper ? 'Hide CSV column mapper' : 'Map CSV columns manually'}
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {/* CSV Manual Column Mapper */}
          {showCsvMapper && statusQ.data?.csv_columns && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">Manual CSV column mapping</CardTitle>
                <CardDescription className="text-xs">
                  Match your bank&apos;s CSV headers to ForexLens fields, then re-extract.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="grid grid-cols-2 gap-2.5">
                  {CSV_MAPPING_FIELDS.map((f) => (
                    <div key={f.key}>
                      <Label htmlFor={`csv-map-${f.key}`} className="text-[11px]">
                        {f.label}
                      </Label>
                      <Select
                        id={`csv-map-${f.key}`}
                        className="h-8 text-xs"
                        value={csvMappingDraft[f.key] ?? ''}
                        onChange={(e) =>
                          setCsvMappingDraft((prev) => ({
                            ...prev,
                            [f.key]: e.target.value || null,
                          }))
                        }
                      >
                        <option value="">Not mapped</option>
                        {statusQ.data.csv_columns!.headers.map((h) => (
                          <option key={h} value={h}>
                            {h}
                          </option>
                        ))}
                      </Select>
                    </div>
                  ))}
                </div>
                <Button
                  type="button"
                  size="sm"
                  className="w-full"
                  disabled={remapCsvMutation.isPending}
                  onClick={() => remapCsvMutation.mutate()}
                >
                  {remapCsvMutation.isPending ? 'Re-extracting...' : 'Apply mapping & re-extract'}
                </Button>
              </CardContent>
            </Card>
          )}

          {/* Recent Uploaded Documents */}
          {docsQ.data && docsQ.data.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">Recent uploaded documents</CardTitle>
              </CardHeader>
              <CardContent className="divide-y divide-border p-0">
                {docsQ.data.slice(0, 6).map((d) => {
                  const Icon = d.file_type === 'csv' ? FileSpreadsheet : d.file_type === 'pdf' ? FileText : ImageIcon
                  const isActive = activeDocId === d.id
                  return (
                    <div
                      key={d.id}
                      onClick={() => {
                        setActiveDocId(d.id)
                        setSelectedTxId(null)
                      }}
                      className={`px-4 py-2.5 flex items-center justify-between gap-2 text-xs cursor-pointer hover:bg-muted/40 ${
                        isActive ? 'bg-muted/60' : ''
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <Icon className="h-4 w-4 text-muted-foreground shrink-0" />
                        <div className="min-w-0">
                          <p className="font-medium truncate">{d.original_filename}</p>
                          <p className="text-[11px] text-muted-foreground">
                            {d.transaction_count} txn(s) · {d.processing_status.replace('_', ' ')}
                          </p>
                        </div>
                      </div>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 shrink-0"
                        onClick={(e) => {
                          e.stopPropagation()
                          deleteDocMutation.mutate(d.id)
                        }}
                        aria-label={`Delete ${d.original_filename}`}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                      </Button>
                    </div>
                  )
                })}
              </CardContent>
            </Card>
          )}
        </div>

        {/* Right column: Extracted Transactions Selection & Review Form */}
        <div className="xl:col-span-7 space-y-5">
          {!activeDocId ? (
            <Card>
              <CardContent className="py-16 text-center space-y-2.5">
                <FileText className="h-10 w-10 mx-auto text-[var(--success)] opacity-80" />
                <p className="text-base font-semibold">Upload a bank statement, receipt, or CSV to begin</p>
                <p className="text-sm text-muted-foreground max-w-md mx-auto">
                  ForexLens extracts candidate international transactions, flags missing or uncertain values, and lets
                  you review every field before sending it to the Phase 1 Hidden Fee Detection engine.
                </p>
              </CardContent>
            </Card>
          ) : txListQ.isLoading ? (
            <Card>
              <CardContent className="py-16">
                <div className="h-32 rounded bg-muted animate-pulse" />
              </CardContent>
            </Card>
          ) : txListQ.data && txListQ.data.length === 0 && statusQ.data?.processing_status !== 'failed' ? (
            <Card>
              <CardContent className="py-14 text-center space-y-2">
                <p className="text-sm font-medium">No international transactions were automatically identified</p>
                <p className="text-xs text-muted-foreground max-w-md mx-auto">
                  {statusQ.data?.file_type === 'csv'
                    ? 'Try using the Manual CSV Column Mapper on the left to match your bank’s headers.'
                    : 'Ensure the document contains a foreign currency code (e.g. USD, EUR, GBP) and an INR amount, or enter it manually in the Analyze Transaction tab.'}
                </p>
              </CardContent>
            </Card>
          ) : (
            <>
              {/* Multi-transaction selector when 1+ rows extracted */}
              {txListQ.data && txListQ.data.length > 0 && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm">
                      Extracted transactions ({txListQ.data.length}) — select one to review & analyze
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Uncertain or missing values are never auto-submitted. Select a transaction below to verify its
                      fields.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="p-0 overflow-x-auto max-h-60 overflow-y-auto">
                    <table className="w-full text-xs">
                      <thead className="bg-muted/60 text-left text-muted-foreground border-y border-border sticky top-0">
                        <tr>
                          <th className="px-3 py-2 font-medium">#</th>
                          <th className="px-3 py-2 font-medium">Date</th>
                          <th className="px-3 py-2 font-medium">Description</th>
                          <th className="px-3 py-2 font-medium text-right">Foreign</th>
                          <th className="px-3 py-2 font-medium text-right">INR Debit</th>
                          <th className="px-3 py-2 font-medium">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {txListQ.data.map((tx) => {
                          const isSelected = tx.id === selectedTxId
                          return (
                            <tr
                              key={tx.id}
                              onClick={() => setSelectedTxId(tx.id)}
                              className={`cursor-pointer transition-colors ${
                                isSelected ? 'bg-emerald-500/15' : 'hover:bg-muted/40'
                              }`}
                            >
                              <td className="px-3 py-2 font-mono">{tx.row_index + 1}</td>
                              <td className="px-3 py-2 whitespace-nowrap">{tx.transaction_date || '—'}</td>
                              <td className="px-3 py-2 max-w-[180px] truncate">
                                <span className="font-medium text-foreground">{tx.description || 'Missing description'}</span>
                                {tx.is_duplicate && (
                                  <Badge variant="unverified" className="ml-1.5 text-[10px]">
                                    Duplicate
                                  </Badge>
                                )}
                                {tx.is_confirmed && (
                                  <Badge variant="verified" className="ml-1.5 text-[10px]">
                                    Analyzed
                                  </Badge>
                                )}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">
                                {tx.foreign_amount && tx.foreign_currency
                                  ? `${formatNumber(tx.foreign_amount, 2)} ${tx.foreign_currency}`
                                  : '—'}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap font-medium">
                                {tx.actual_inr_debit ? formatINR(tx.actual_inr_debit) : '—'}
                              </td>
                              <td className="px-3 py-2">
                                <ConfidenceBadge status={tx.overall_status} />
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </CardContent>
                </Card>
              )}

              {/* Editable Review & Confirmation Form */}
              {selectedTx && (
                <Card className="border-emerald-500/30">
                  <CardHeader>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <CardTitle>Review extracted transaction #{selectedTx.row_index + 1}</CardTitle>
                        <CardDescription>
                          Verify or correct every field below. Clicking &ldquo;Confirm &amp; Analyze&rdquo; sends this
                          verified data to the Phase 1 Hidden Fee Detection engine.
                        </CardDescription>
                      </div>
                      <ConfidenceBadge status={selectedTx.overall_status} />
                    </div>
                  </CardHeader>
                  <CardContent>
                    {selectedTx.validation_warnings.length > 0 && (
                      <Alert tone="warning" title="Review warnings" className="mb-4">
                        <ul className="list-disc pl-4 space-y-0.5 text-xs">
                          {selectedTx.validation_warnings.map((w, i) => (
                            <li key={i}>{w}</li>
                          ))}
                        </ul>
                      </Alert>
                    )}

                    {selectedTx.is_duplicate && (
                      <Alert tone="warning" title="Possible duplicate transaction" className="mb-4">
                        <span className="flex items-center gap-1.5 text-xs">
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                          This transaction matches an existing record
                          {selectedTx.duplicate_of_id ? ` (#${selectedTx.duplicate_of_id})` : ''}. Confirm only if you
                          intend to analyze it again.
                        </span>
                      </Alert>
                    )}

                    <form onSubmit={handleConfirm} className="space-y-4" noValidate>
                      <div>
                        <FieldLabelRow
                          htmlFor="rev-desc"
                          label="Transaction description"
                          meta={selectedTx.field_metadata.description}
                          required
                        />
                        <Input
                          id="rev-desc"
                          value={description}
                          onChange={(e) => setDescription(e.target.value)}
                          placeholder="Merchant or transaction description"
                        />
                      </div>

                      <div className="grid sm:grid-cols-2 gap-3">
                        <div>
                          <FieldLabelRow
                            htmlFor="rev-date"
                            label="Transaction date"
                            meta={selectedTx.field_metadata.transaction_date}
                            required
                          />
                          <Input
                            id="rev-date"
                            type="date"
                            value={txDate}
                            max={new Date().toISOString().slice(0, 10)}
                            onChange={(e) => setTxDate(e.target.value)}
                          />
                        </div>
                        <div>
                          <FieldLabelRow
                            htmlFor="rev-bank"
                            label="Bank name"
                            meta={selectedTx.field_metadata.bank_name}
                            required
                          />
                          <Input
                            id="rev-bank"
                            value={bankName}
                            onChange={(e) => setBankName(e.target.value)}
                            placeholder="e.g. HDFC Bank"
                          />
                        </div>
                      </div>

                      <div className="grid sm:grid-cols-3 gap-3">
                        <div>
                          <FieldLabelRow
                            htmlFor="rev-card"
                            label="Card type"
                            meta={selectedTx.field_metadata.card_type}
                            required
                          />
                          <Select
                            id="rev-card"
                            value={cardType}
                            onChange={(e) => setCardType(e.target.value as 'debit' | 'credit')}
                          >
                            <option value="credit">Credit Card</option>
                            <option value="debit">Debit Card</option>
                          </Select>
                        </div>

                        <div>
                          <FieldLabelRow
                            htmlFor="rev-cur"
                            label="Foreign currency"
                            meta={selectedTx.field_metadata.foreign_currency}
                            required
                          />
                          <Select
                            id="rev-cur"
                            value={foreignCurrency}
                            onChange={(e) => setForeignCurrency(e.target.value)}
                          >
                            {nonInrCurrencies.map((c) => (
                              <option key={c.code} value={c.code}>
                                {c.code}
                              </option>
                            ))}
                          </Select>
                        </div>

                        <div>
                          <FieldLabelRow
                            htmlFor="rev-fxamt"
                            label="Foreign amount"
                            meta={selectedTx.field_metadata.foreign_amount}
                            required
                          />
                          <Input
                            id="rev-fxamt"
                            type="number"
                            step="any"
                            value={foreignAmount}
                            onChange={(e) => setForeignAmount(e.target.value)}
                            placeholder="100.00"
                          />
                        </div>
                      </div>

                      <div className="grid sm:grid-cols-3 gap-3">
                        <div>
                          <FieldLabelRow
                            htmlFor="rev-inr"
                            label="INR debited"
                            meta={selectedTx.field_metadata.actual_inr_debit}
                            required
                          />
                          <Input
                            id="rev-inr"
                            type="number"
                            step="0.01"
                            value={actualInr}
                            onChange={(e) => setActualInr(e.target.value)}
                            placeholder="8850.00"
                          />
                        </div>

                        <div>
                          <FieldLabelRow
                            htmlFor="rev-bankrate"
                            label="Exchange rate"
                            meta={selectedTx.field_metadata.bank_exchange_rate}
                          />
                          <Input
                            id="rev-bankrate"
                            type="number"
                            step="any"
                            value={bankRate}
                            onChange={(e) => setBankRate(e.target.value)}
                            placeholder="If shown on statement"
                          />
                        </div>

                        <div>
                          <FieldLabelRow
                            htmlFor="rev-refrate"
                            label="Reference rate"
                            meta={selectedTx.field_metadata.reference_exchange_rate}
                          />
                          <Input
                            id="rev-refrate"
                            type="number"
                            step="any"
                            value={refRate}
                            onChange={(e) => setRefRate(e.target.value)}
                            placeholder="Auto-fetched if blank"
                          />
                        </div>
                      </div>

                      <div className="grid sm:grid-cols-3 gap-3">
                        <div>
                          <FieldLabelRow
                            htmlFor="rev-fxfee"
                            label="Foreign txn fee (INR)"
                            meta={selectedTx.field_metadata.foreign_tx_fee_inr}
                          />
                          <Input
                            id="rev-fxfee"
                            type="number"
                            step="0.01"
                            value={fxFee}
                            onChange={(e) => setFxFee(e.target.value)}
                            placeholder="0.00"
                          />
                        </div>
                        <div>
                          <FieldLabelRow
                            htmlFor="rev-gst"
                            label="GST (INR)"
                            meta={selectedTx.field_metadata.gst_inr}
                          />
                          <Input
                            id="rev-gst"
                            type="number"
                            step="0.01"
                            value={gstInr}
                            onChange={(e) => setGstInr(e.target.value)}
                            placeholder="0.00"
                          />
                        </div>
                        <div>
                          <FieldLabelRow
                            htmlFor="rev-other"
                            label="Other charges (INR)"
                            meta={selectedTx.field_metadata.other_charges_inr}
                          />
                          <Input
                            id="rev-other"
                            type="number"
                            step="0.01"
                            value={otherCharges}
                            onChange={(e) => setOtherCharges(e.target.value)}
                            placeholder="0.00"
                          />
                        </div>
                      </div>

                      {bankRate.trim() && (
                        <label className="flex items-start gap-2 text-xs text-muted-foreground cursor-pointer">
                          <input
                            type="checkbox"
                            checked={feesIncludedInRate}
                            onChange={(e) => setFeesIncludedInRate(e.target.checked)}
                            className="mt-0.5"
                          />
                          <span>
                            Separately listed fees are already embedded in this bank exchange rate (prevents
                            double-counting).
                          </span>
                        </label>
                      )}

                      {saveSuccess && <Alert tone="success">{saveSuccess}</Alert>}
                      {reviewError && <Alert tone="error">{reviewError}</Alert>}

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border">
                        <div className="flex gap-2">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={saveEditMutation.isPending}
                            onClick={() => saveEditMutation.mutate()}
                          >
                            {saveEditMutation.isPending ? 'Saving...' : 'Save edits'}
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setSelectedTxId(null)
                              setActiveDocId(null)
                            }}
                          >
                            Cancel
                          </Button>
                        </div>

                        <Button
                          type="submit"
                          className="bg-emerald-600 hover:bg-emerald-700 text-white"
                          disabled={confirmMutation.isPending}
                        >
                          {confirmMutation.isPending ? 'Analyzing via Phase 1...' : 'Confirm & Analyze'}
                        </Button>
                      </div>
                    </form>
                  </CardContent>
                </Card>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
