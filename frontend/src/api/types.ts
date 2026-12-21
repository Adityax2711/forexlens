export type VerificationStatus = 'verified' | 'unverified' | 'demo'

export interface User {
  id: number
  email: string
  full_name: string
  default_currency: string
  preferred_bank_id: number | null
  preferred_card_id: number | null
  theme: 'light' | 'dark' | 'system'
  notify_in_app: boolean
  created_at: string
}

export interface TokenOut {
  access_token: string
  token_type: string
  user: User
}

export interface Currency {
  code: string
  name: string
  symbol: string | null
  decimals: number
  is_major: boolean
}

export interface Bank {
  id: number
  slug: string
  name: string
  website: string | null
  card_count: number
}

export interface FeeRule {
  id: number
  applies_to: 'purchase' | 'atm'
  markup_pct: string
  markup_application: 'separate_line' | 'embedded_in_rate'
  fee_pct: string
  fee_fixed_inr: string
  fee_min_inr: string | null
  fee_max_inr: string | null
  gst_pct: string
  limitations: string | null
  effective_from: string
  effective_to: string | null
  verification_status: VerificationStatus
  is_demo: boolean
  source_url: string | null
  source_reference: string | null
  last_verified_at: string | null
  updated_at: string
  is_stale: boolean
}

export interface CardItem {
  id: number
  slug: string
  name: string
  card_type: 'debit' | 'credit' | 'forex'
  network: string | null
  joining_fee_inr: string | null
  annual_fee_inr: string | null
  bank_id: number
  bank_name: string
  is_demo: boolean
  notes: string | null
  current_rule: FeeRule | null
}

export interface RateInfo {
  base: string
  quote: string
  rate: string
  rate_date: string
  fetched_at: string
  provider: string
  is_demo: boolean
  is_stale: boolean
  stale_reason: string | null
  note: string
}

export interface LineItem {
  key: string
  label: string
  amount_inr: string
  kind: string
  charged: boolean
  note: string | null
}

export interface FeeDataInfo {
  card_id: number
  card_name: string
  bank_name: string
  card_type: string
  verification_status: VerificationStatus
  is_demo: boolean
  effective_from: string
  last_verified_at: string | null
  source_url: string | null
  source_reference: string | null
  is_stale: boolean
  limitations: string | null
}

export interface RateConcepts {
  reference_rate: string
  estimated_conversion_rate: string
  estimated_conversion_rate_source: 'reference' | 'user_supplied'
  estimated_total_inr: string | null
  effective_rate: string | null
  actual_settlement_amount: null
}

export interface CalculateOut {
  id: number | null
  foreign_amount: string
  source_currency: string
  destination_currency: string
  reference_inr: string | null
  line_items: LineItem[]
  total_cost: string
  effective_rate: string
  overhead: string
  overhead_pct: string
  concepts: RateConcepts
  rate: RateInfo
  fee_data: FeeDataInfo | null
  assumptions: string[]
  warnings: string[]
  disclaimer: string
  calculated_at: string
}

export interface CalculationSummary {
  id: number
  source_currency: string
  destination_currency: string
  amount: string
  total_cost: string
  effective_rate: string
  card_id: number | null
  card_name: string | null
  created_at: string
}

export interface CompareRow {
  rank: number
  card: CardItem
  total_cost: string
  effective_rate: string
  overhead: string
  overhead_pct: string
  extra_vs_cheapest: string
  is_lowest: boolean
  line_items: LineItem[]
  fee_data: FeeDataInfo
  warnings: string[]
}

export interface UnavailableCard {
  card: CardItem
  reason: string
}

export interface CompareOut {
  foreign_amount: string
  source_currency: string
  reference_inr: string
  rate: RateInfo
  rows: CompareRow[]
  unavailable: UnavailableCard[]
  max_savings: string
  assumptions: string[]
  warnings: string[]
  disclaimer: string
  compared_at: string
}

export interface RateOverviewItem {
  base: string
  quote: string
  rate: string
  rate_date: string
  fetched_at: string
  provider: string
  is_demo: boolean
  is_stale: boolean
  stale_reason: string | null
  change_1d_pct: string | null
  change_7d_pct: string | null
  change_30d_pct: string | null
}

export interface RatesResponse {
  rates: RateOverviewItem[]
  errors: { pair: string; message: string }[]
  note: string
  provider: string
  provider_description: string
  as_of: string
}

export interface HistoryPoint {
  date: string
  rate: string
}

export interface HistoryResponse {
  base: string
  quote: string
  days: number
  points: HistoryPoint[]
  provider: string
  is_demo: boolean
  is_stale: boolean
  fetched_at: string
  change_pct: string | null
  high: string | null
  low: string | null
  note: string
}

export interface FeeChange {
  card_id: number
  card_name: string
  bank_name: string
  applies_to: string
  effective_from: string
  markup_pct: string
  previous_markup_pct: string | null
  fee_pct: string
  fee_fixed_inr: string
  verification_status: VerificationStatus
  is_demo: boolean
  last_verified_at: string | null
  updated_at: string
  source_url: string | null
  source_reference: string | null
  change_type: 'initial' | 'changed' | 'unchanged'
}

export interface FeesResponse {
  changes: FeeChange[]
  latest_verified_update: string | null
  note: string
}

export interface WatchlistItem {
  id: number
  base: string
  quote: string
  alert_above: string | null
  alert_below: string | null
  created_at: string
  current_rate: string | null
  rate_date: string | null
  change_1d_pct: string | null
  is_stale: boolean
  is_demo: boolean
}

export interface NotificationItem {
  id: number
  kind: string
  title: string
  body: string
  is_read: boolean
  created_at: string
}

export interface Citation {
  document_slug: string
  title: string
  heading: string | null
  verification_status: VerificationStatus
  source_url: string | null
  snippet: string
}

export interface ChatOut {
  conversation_id: number
  answer: string
  citations: Citation[]
  grounded: boolean
  provider: string
  disclaimer: string
}

export interface ConversationSummary {
  id: number
  title: string
  created_at: string
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  citations: Citation[] | null
  created_at: string
}

export interface ReportedTransaction {
  id: number
  calculation_id: number | null
  card_id: number | null
  source_currency: string
  amount: string
  actual_inr_charged: string
  transaction_date: string
  notes: string | null
  created_at: string
  estimated_inr: string | null
  difference_inr: string | null
}

export type ChargeCategory =
  | 'currency_conversion_difference'
  | 'foreign_transaction_fee'
  | 'gst'
  | 'other_identifiable_charges'
  | 'unexplained_difference'

export type ChargeStatus = 'verified' | 'user_provided' | 'estimated' | 'unexplained'

export type HiddenFeeStatus = 'complete' | 'partial' | 'unverified_difference' | 'incomplete_data'

export interface DetectedCharge {
  category: ChargeCategory
  label: string
  amount_inr: string
  calculation_method: string
  source: string
  status: ChargeStatus
  note: string | null
}

export interface HiddenFeeExplanation {
  summary: string
  identified_charges: string[]
  unexplained_note: string | null
  improvement_suggestions: string[]
}

export interface HiddenFeeAnalysis {
  id: number
  description: string
  bank_name: string
  card_type: 'debit' | 'credit'
  foreign_currency: string
  foreign_amount: string
  transaction_date: string
  reference_exchange_rate: string | null
  reference_rate_source: string
  reference_rate_date: string | null
  bank_exchange_rate: string | null
  actual_inr_debit: string
  reported_foreign_tx_fee_inr: string | null
  reported_gst_inr: string | null
  reported_other_charges_inr: string | null
  fees_included_in_bank_rate: boolean
  reference_inr_amount: string | null
  bank_converted_inr: string | null
  exchange_rate_diff: string | null
  exchange_rate_diff_inr: string | null
  identifiable_charges_inr: string
  unexplained_difference_inr: string | null
  total_additional_cost_inr: string | null
  additional_cost_pct: string | null
  effective_exchange_rate: string
  analysis_status: HiddenFeeStatus
  charges: DetectedCharge[]
  warnings: string[]
  assumptions: string[]
  unverified_cost_notice: string | null
  explanation: HiddenFeeExplanation
  created_at: string
}

export interface HiddenFeeHistoryItem {
  id: number
  description: string
  bank_name: string
  card_type: string
  foreign_currency: string
  foreign_amount: string
  transaction_date: string
  actual_inr_debit: string
  reference_inr_amount: string | null
  identifiable_charges_inr: string
  unexplained_difference_inr: string | null
  total_additional_cost_inr: string | null
  effective_exchange_rate: string
  analysis_status: HiddenFeeStatus
  created_at: string
}

export type ExtractedFieldStatus = 'high_confidence' | 'needs_review' | 'missing' | 'invalid'

export interface ExtractedFieldMeta {
  value: string | null
  raw_text: string | null
  confidence: number | null
  status: ExtractedFieldStatus
  source: string
}

export interface StageEvent {
  stage: string
  timestamp: string
  detail: string | null
}

export interface DocumentSummary {
  id: number
  original_filename: string
  file_type: 'pdf' | 'jpg' | 'png' | 'csv'
  file_size_bytes: number
  processing_status: string
  extraction_method: string | null
  transaction_count: number
  error_message: string | null
  uploaded_at: string
  extracted_at: string | null
}

export interface DocumentStatus {
  id: number
  original_filename: string
  file_type: 'pdf' | 'jpg' | 'png' | 'csv'
  file_size_bytes: number
  processing_status: string
  extraction_method: string | null
  stage_history: StageEvent[]
  csv_columns: { headers: string[]; mapping: Record<string, string | null> } | null
  warnings: string[]
  transaction_count: number
  error_message: string | null
  uploaded_at: string
  extracted_at: string | null
}

export interface ExtractedTransaction {
  id: number
  document_id: number
  row_index: number
  description: string | null
  transaction_date: string | null
  bank_name: string | null
  card_type: 'debit' | 'credit' | null
  foreign_currency: string | null
  foreign_amount: string | null
  actual_inr_debit: string | null
  bank_exchange_rate: string | null
  reference_exchange_rate: string | null
  foreign_tx_fee_inr: string | null
  gst_inr: string | null
  other_charges_inr: string | null
  fees_included_in_bank_rate: boolean
  field_metadata: Record<string, ExtractedFieldMeta>
  overall_status: ExtractedFieldStatus
  validation_warnings: string[]
  is_duplicate: boolean
  duplicate_of_id: number | null
  user_corrections: Record<string, { before: string | null; after: string | null }> | null
  is_confirmed: boolean
  linked_analysis_id: number | null
  created_at: string
  updated_at: string
}
