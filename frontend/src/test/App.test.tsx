import '@testing-library/jest-dom/vitest'
import React from 'react'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { vi } from 'vitest'
import { api } from '@/api/client'
import { ThemeProvider } from '@/context/ThemeContext'
import { AuthProvider } from '@/context/AuthContext'
import { LandingPage } from '@/pages/LandingPage'
import { CalculatorPage } from '@/pages/CalculatorPage'
import { ComparePage } from '@/pages/ComparePage'
import { AssistantPage } from '@/pages/AssistantPage'
import { HiddenFeePage } from '@/pages/HiddenFeePage'
import { formatINR, formatPct } from '@/lib/utils'

function renderWithProviders(ui: React.ReactElement, initialRoute = '/') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
        </AuthProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

describe('formatting utilities', () => {
  it('formats INR amounts with Indian grouping', () => {
    expect(formatINR('88510.50')).toContain('88,510.50')
    expect(formatINR(null)).toBe('—')
  })

  it('formats percentage changes with explicit signs', () => {
    expect(formatPct('1.25')).toBe('+1.25%')
    expect(formatPct('-0.5')).toBe('-0.50%')
    expect(formatPct(null)).toBe('—')
  })
})

describe('LandingPage', () => {
  it('renders tagline and all four modules', () => {
    renderWithProviders(<LandingPage />)
    expect(screen.getByText('See Beyond Exchange Rates.')).toBeInTheDocument()
    expect(screen.getByText('Forex Cost Calculator')).toBeInTheDocument()
    expect(screen.getByText('International Card Comparison')).toBeInTheDocument()
    expect(screen.getByText('AI Forex Assistant')).toBeInTheDocument()
    expect(screen.getByText('Rate & Fee Tracker')).toBeInTheDocument()
  })
})

describe('CalculatorPage', () => {
  afterEach(() => vi.restoreAllMocks())

  it('submits a calculation and renders itemized breakdown and disclaimer', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/forex/currencies')) {
        return { data: [{ code: 'USD', name: 'US Dollar', symbol: '$', decimals: 2, is_major: true }, { code: 'INR', name: 'Indian Rupee', symbol: '₹', decimals: 2, is_major: true }] } as never
      }
      if (url.includes('/banks')) {
        return { data: [{ id: 1, slug: 'hdfc-bank', name: 'HDFC Bank', website: null, card_count: 1 }] } as never
      }
      if (url.includes('/cards')) {
        return {
          data: [
            { id: 1, slug: 'hdfc-regalia-gold', name: 'HDFC Regalia Gold', card_type: 'credit', network: null, bank_id: 1, bank_name: 'HDFC Bank', is_demo: false, notes: null, current_rule: null },
          ],
        } as never
      }
      return { data: [] } as never
    })

    vi.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        id: null,
        foreign_amount: '1000',
        source_currency: 'USD',
        destination_currency: 'INR',
        reference_inr: '85000.00',
        line_items: [
          { key: 'converted', label: 'Converted amount (before bank charges)', amount_inr: '85000.00', kind: 'principal', charged: true, note: null },
          { key: 'markup', label: 'Bank forex markup (2%)', amount_inr: '1700.00', kind: 'markup', charged: true, note: null },
          { key: 'gst', label: 'GST (18% on markup and fees)', amount_inr: '306.00', kind: 'tax', charged: true, note: null },
        ],
        total_cost: '87006.00',
        effective_rate: '87.006000',
        overhead: '2006.00',
        overhead_pct: '2.36',
        concepts: {
          reference_rate: '85.00',
          estimated_conversion_rate: '85.00',
          estimated_conversion_rate_source: 'reference',
          estimated_total_inr: '87006.00',
          effective_rate: '87.006000',
          actual_settlement_amount: null,
        },
        rate: {
          base: 'USD',
          quote: 'INR',
          rate: '85.00',
          rate_date: '2026-12-16',
          fetched_at: '2026-12-16T10:00:00Z',
          provider: 'frankfurter',
          is_demo: false,
          is_stale: false,
          stale_reason: null,
          note: 'Reference rate only.',
        },
        fee_data: {
          card_id: 1,
          card_name: 'HDFC Regalia Gold',
          bank_name: 'HDFC Bank',
          card_type: 'credit',
          verification_status: 'unverified',
          is_demo: false,
          effective_from: '2026-12-16',
          last_verified_at: null,
          source_url: null,
          source_reference: null,
          is_stale: false,
          limitations: null,
        },
        assumptions: ['GST applies to markup and fees only.'],
        warnings: ['Fee values have not been verified against official documents.'],
        disclaimer: 'These figures are estimates and may differ from final settlement.',
        calculated_at: '2026-12-16T10:00:00Z',
      },
    } as never)

    renderWithProviders(<CalculatorPage />, '/calculator')
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: /calculate estimated cost/i }))

    await waitFor(() => {
      expect(screen.getByText('Bank forex markup (2%)')).toBeInTheDocument()
      expect(screen.getByText('GST (18% on markup and fees)')).toBeInTheDocument()
      expect(screen.getByText(/may differ from final settlement/i)).toBeInTheDocument()
      expect(screen.getByText('Unverified source')).toBeInTheDocument()
    })
  })
})

describe('ComparePage', () => {
  afterEach(() => vi.restoreAllMocks())

  it('renders ranked cards and highlights the lowest-cost card', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: [] } as never)
    vi.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        foreign_amount: '1000',
        source_currency: 'USD',
        reference_inr: '85000.00',
        rate: {
          base: 'USD',
          quote: 'INR',
          rate: '85.00',
          rate_date: '2026-12-16',
          fetched_at: '2026-12-16T10:00:00Z',
          provider: 'frankfurter',
          is_demo: false,
          is_stale: false,
          stale_reason: null,
          note: 'Reference rate',
        },
        rows: [
          {
            rank: 1,
            card: { id: 1, slug: 'sbi-elite', name: 'SBI Card ELITE', card_type: 'credit', network: null, bank_id: 2, bank_name: 'SBI Card', is_demo: false, notes: null, current_rule: { id: 1, applies_to: 'purchase', markup_pct: '1.99', markup_application: 'separate_line', fee_pct: '0', fee_fixed_inr: '0', fee_min_inr: null, fee_max_inr: null, gst_pct: '18', limitations: null, effective_from: '2026-12-16', effective_to: null, verification_status: 'unverified', is_demo: false, source_url: null, source_reference: null, last_verified_at: null, updated_at: '2026-12-16T00:00:00Z', is_stale: false } },
            total_cost: '86995.97',
            effective_rate: '86.995970',
            overhead: '1995.97',
            overhead_pct: '2.35',
            extra_vs_cheapest: '0.00',
            is_lowest: true,
            line_items: [],
            fee_data: { card_id: 1, card_name: 'SBI Card ELITE', bank_name: 'SBI Card', card_type: 'credit', verification_status: 'unverified', is_demo: false, effective_from: '2026-12-16', last_verified_at: null, source_url: null, source_reference: null, is_stale: false, limitations: null },
            warnings: [],
          },
        ],
        unavailable: [],
        max_savings: '1514.53',
        assumptions: [],
        warnings: [],
        disclaimer: 'Estimates only.',
        compared_at: '2026-12-16T10:00:00Z',
      },
    } as never)

    renderWithProviders(<ComparePage />, '/compare')
    await waitFor(() => {
      expect(screen.getAllByText('SBI Card ELITE').length).toBeGreaterThan(0)
      expect(screen.getByText('Lowest')).toBeInTheDocument()
    })
  })
})

describe('AssistantPage', () => {
  afterEach(() => vi.restoreAllMocks())

  it('opens directly without requiring sign in and shows starter prompts', () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: [] } as never)
    renderWithProviders(<AssistantPage />, '/assistant')
    expect(screen.getByText(/ai forex financial assistant/i)).toBeInTheDocument()
    expect(screen.getByText(/explain forex markup\./i)).toBeInTheDocument()
  })
})


describe('Phase 2 functional checks', () => {
  afterEach(() => vi.restoreAllMocks())

  it('validates calculator inputs before calling the backend', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: [] } as never)
    const postSpy = vi.spyOn(api, 'post')
    renderWithProviders(<CalculatorPage />, '/calculator')
    const user = userEvent.setup()

    const amountInput = screen.getByLabelText(/transaction amount/i)
    await user.clear(amountInput)
    await user.type(amountInput, '-50')
    await user.click(screen.getByRole('button', { name: /calculate estimated cost/i }))

    expect(screen.getByText(/greater than zero/i)).toBeInTheDocument()
    expect(postSpy).not.toHaveBeenCalled()
  })

  it('renders DEMO DATA badge and fee columns in Card Comparison', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: [] } as never)
    vi.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        foreign_amount: '500',
        source_currency: 'USD',
        reference_inr: '42500.00',
        rate: {
          base: 'USD',
          quote: 'INR',
          rate: '85.00',
          rate_date: '2026-12-16',
          fetched_at: '2026-12-16T10:00:00Z',
          provider: 'frankfurter',
          is_demo: false,
          is_stale: false,
          stale_reason: null,
          note: 'Reference rate',
        },
        rows: [
          {
            rank: 1,
            card: {
              id: 7,
              slug: 'demo-axis-forex-card',
              name: 'Axis Bank Forex Card (DEMO values)',
              card_type: 'forex',
              network: null,
              joining_fee_inr: null,
              annual_fee_inr: null,
              bank_id: 4,
              bank_name: 'Axis Bank',
              is_demo: true,
              notes: null,
              current_rule: {
                id: 7,
                applies_to: 'purchase',
                markup_pct: '1.0',
                markup_application: 'separate_line',
                fee_pct: '0',
                fee_fixed_inr: '75',
                fee_min_inr: null,
                fee_max_inr: null,
                gst_pct: '18',
                limitations: 'DEMO values.',
                effective_from: '2026-12-16',
                effective_to: null,
                verification_status: 'demo',
                is_demo: true,
                source_url: null,
                source_reference: null,
                last_verified_at: null,
                updated_at: '2026-12-16T00:00:00Z',
                is_stale: false,
              },
            },
            total_cost: '43090.00',
            effective_rate: '86.180000',
            overhead: '590.00',
            overhead_pct: '1.39',
            extra_vs_cheapest: '0.00',
            is_lowest: true,
            line_items: [],
            fee_data: {
              card_id: 7,
              card_name: 'Axis Bank Forex Card (DEMO values)',
              bank_name: 'Axis Bank',
              card_type: 'forex',
              verification_status: 'demo',
              is_demo: true,
              effective_from: '2026-12-16',
              last_verified_at: null,
              source_url: null,
              source_reference: null,
              is_stale: false,
              limitations: 'DEMO values.',
            },
            warnings: [],
          },
        ],
        unavailable: [],
        max_savings: '0.00',
        assumptions: [],
        warnings: [],
        disclaimer: 'Estimates only.',
        compared_at: '2026-12-16T10:00:00Z',
      },
    } as never)

    renderWithProviders(<ComparePage />, '/compare')
    await waitFor(() => {
      expect(screen.getByText('DEMO DATA')).toBeInTheDocument()
      expect(screen.getByText('₹75')).toBeInTheDocument()
      expect(screen.getByText('Not recorded')).toBeInTheDocument()
    })
  })
})


describe('HiddenFeePage (Phase 1)', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('opens directly without requiring sign in', () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: [] } as never)
    renderWithProviders(<HiddenFeePage />, '/hidden-fees')
    expect(screen.getByText(/manual transaction entry/i)).toBeInTheDocument()
  })

  it('analyzes a transaction and renders classified breakdown with unverified notice', async () => {
    localStorage.setItem('forexlens_token', 'test-token')
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/users/me')) {
        return {
          data: {
            id: 1,
            email: 'u@example.com',
            full_name: 'Test User',
            default_currency: 'USD',
            preferred_bank_id: null,
            preferred_card_id: null,
            theme: 'dark',
            notify_in_app: true,
            created_at: '2026-12-10T00:00:00Z',
          },
        } as never
      }
      if (url.includes('/forex/currencies')) {
        return {
          data: [
            { code: 'USD', name: 'US Dollar', symbol: '$', decimals: 2, is_major: true },
            { code: 'INR', name: 'Indian Rupee', symbol: '₹', decimals: 2, is_major: true },
          ],
        } as never
      }
      return { data: [] } as never
    })

    vi.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        id: 42,
        description: 'AWS Cloud Invoice',
        bank_name: 'HDFC Bank',
        card_type: 'credit',
        foreign_currency: 'USD',
        foreign_amount: '100',
        transaction_date: '2026-12-10',
        reference_exchange_rate: '85.00',
        reference_rate_source: 'user_provided',
        reference_rate_date: '2026-12-10',
        bank_exchange_rate: '86.00',
        actual_inr_debit: '8850.00',
        reported_foreign_tx_fee_inr: '150.00',
        reported_gst_inr: null,
        reported_other_charges_inr: null,
        fees_included_in_bank_rate: false,
        reference_inr_amount: '8500.00',
        bank_converted_inr: '8600.00',
        exchange_rate_diff: '1.000000',
        exchange_rate_diff_inr: '100.00',
        identifiable_charges_inr: '250.00',
        unexplained_difference_inr: '100.00',
        total_additional_cost_inr: '350.00',
        additional_cost_pct: '4.12',
        effective_exchange_rate: '88.500000',
        analysis_status: 'partial',
        charges: [
          {
            category: 'currency_conversion_difference',
            label: 'Currency conversion difference (bank rate vs reference rate)',
            amount_inr: '100.00',
            calculation_method: '(100 USD x 86) - (100 USD x 85)',
            source: 'User-provided bank rate vs reference rate',
            status: 'estimated',
            note: null,
          },
          {
            category: 'foreign_transaction_fee',
            label: 'Foreign transaction / forex markup fee',
            amount_inr: '150.00',
            calculation_method: 'Directly entered from bank statement',
            source: 'User-provided statement value',
            status: 'user_provided',
            note: null,
          },
          {
            category: 'unexplained_difference',
            label: 'Unexplained difference',
            amount_inr: '100.00',
            calculation_method: 'Actual INR debit - Reference INR - Identifiable charges',
            source: 'Residual',
            status: 'unexplained',
            note: 'Additional cost detected, but its exact source could not be verified.',
          },
        ],
        warnings: [],
        assumptions: ['Reference INR equivalent is computed from the reference exchange rate you provided.'],
        unverified_cost_notice: 'Additional cost detected, but its exact source could not be verified.',
        explanation: {
          summary: 'Your bank debited INR 8,850.00 for 100 USD.',
          identified_charges: ['Foreign transaction / forex markup fee: INR 150.00 (User provided).'],
          unexplained_note: 'Additional cost detected, but its exact source could not be verified.',
          improvement_suggestions: ['Check if your statement lists a separate GST charge.'],
        },
        created_at: '2026-12-20T12:00:00Z',
      },
    } as never)

    renderWithProviders(<HiddenFeePage />, '/hidden-fees')
    const user = userEvent.setup()

    await waitFor(() => expect(screen.getByLabelText(/transaction description/i)).toBeInTheDocument())
    await user.type(screen.getByLabelText(/transaction description/i), 'AWS Cloud Invoice')
    await user.type(screen.getByLabelText(/bank name/i), 'HDFC Bank')
    await user.type(screen.getByLabelText(/foreign amount/i), '100')
    await user.type(screen.getByLabelText(/actual inr debited/i), '8850')
    await user.click(screen.getByRole('button', { name: /^analyze transaction$/i }))

    await waitFor(() => {
      expect(screen.getByText('AWS Cloud Invoice')).toBeInTheDocument()
      expect(screen.getAllByText('Additional cost detected, but its exact source could not be verified.').length).toBeGreaterThan(0)
      expect(screen.getByText('Estimated')).toBeInTheDocument()
      expect(screen.getByText('User-provided')).toBeInTheDocument()
      expect(screen.getByText('Unexplained')).toBeInTheDocument()
    })
  })
})


describe('HiddenFeePage Document Intelligence (Phase 2)', () => {
  afterEach(() => vi.restoreAllMocks())

  it('switches to Upload Document tab, uploads a file, reviews extracted fields, and confirms into Phase 1', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/forex/currencies')) {
        return {
          data: [
            { code: 'USD', name: 'US Dollar', symbol: '$', decimals: 2, is_major: true },
            { code: 'INR', name: 'Indian Rupee', symbol: '₹', decimals: 2, is_major: true },
          ],
        } as never
      }
      if (url.includes('/documents/9/status')) {
        return {
          data: {
            id: 9,
            original_filename: 'statement.pdf',
            file_type: 'pdf',
            file_size_bytes: 2048,
            processing_status: 'awaiting_review',
            extraction_method: 'pdf_text',
            stage_history: [
              { stage: 'uploaded', timestamp: '2026-12-21T10:00:00Z', detail: null },
              { stage: 'validating', timestamp: '2026-12-21T10:00:00Z', detail: null },
              { stage: 'extracting_text', timestamp: '2026-12-21T10:00:00Z', detail: null },
              { stage: 'extracting_transactions', timestamp: '2026-12-21T10:00:00Z', detail: null },
              { stage: 'validating_data', timestamp: '2026-12-21T10:00:00Z', detail: null },
              { stage: 'awaiting_review', timestamp: '2026-12-21T10:00:00Z', detail: null },
            ],
            csv_columns: null,
            warnings: [],
            transaction_count: 1,
            error_message: null,
            uploaded_at: '2026-12-21T10:00:00Z',
            extracted_at: '2026-12-21T10:00:01Z',
          },
        } as never
      }
      if (url.includes('/documents/9/transactions')) {
        return {
          data: [
            {
              id: 101,
              document_id: 9,
              row_index: 0,
              description: 'VERCEL PRO',
              transaction_date: '2026-12-10',
              bank_name: 'HDFC Bank',
              card_type: 'credit',
              foreign_currency: 'USD',
              foreign_amount: '100.00',
              actual_inr_debit: '8850.00',
              bank_exchange_rate: '86.00',
              reference_exchange_rate: null,
              foreign_tx_fee_inr: '150.00',
              gst_inr: '27.00',
              other_charges_inr: null,
              fees_included_in_bank_rate: false,
              field_metadata: {
                description: { value: 'VERCEL PRO', raw_text: 'VERCEL PRO', confidence: null, status: 'high_confidence', source: 'pdf_text' },
              },
              overall_status: 'high_confidence',
              validation_warnings: [],
              is_duplicate: false,
              duplicate_of_id: null,
              user_corrections: null,
              is_confirmed: false,
              linked_analysis_id: null,
              created_at: '2026-12-21T10:00:01Z',
              updated_at: '2026-12-21T10:00:01Z',
            },
          ],
        } as never
      }
      return { data: [] } as never
    })

    vi.spyOn(api, 'post').mockImplementation(async (url: string) => {
      if (url.includes('/documents/upload')) {
        return {
          data: {
            id: 9,
            original_filename: 'statement.pdf',
            file_type: 'pdf',
            file_size_bytes: 2048,
            processing_status: 'awaiting_review',
            extraction_method: 'pdf_text',
            stage_history: [],
            csv_columns: null,
            warnings: [],
            transaction_count: 1,
            error_message: null,
            uploaded_at: '2026-12-21T10:00:00Z',
            extracted_at: '2026-12-21T10:00:01Z',
          },
        } as never
      }
      if (url.includes('/documents/9/confirm')) {
        return {
          data: {
            id: 77,
            description: 'VERCEL PRO',
            bank_name: 'HDFC Bank',
            card_type: 'credit',
            foreign_currency: 'USD',
            foreign_amount: '100.00',
            transaction_date: '2026-12-10',
            reference_exchange_rate: '85.00',
            reference_rate_source: 'provider_historical',
            reference_rate_date: '2026-12-10',
            bank_exchange_rate: '86.00',
            actual_inr_debit: '8850.00',
            reported_foreign_tx_fee_inr: '150.00',
            reported_gst_inr: '27.00',
            reported_other_charges_inr: null,
            fees_included_in_bank_rate: false,
            reference_inr_amount: '8500.00',
            bank_converted_inr: '8600.00',
            exchange_rate_diff: '1.000000',
            exchange_rate_diff_inr: '100.00',
            identifiable_charges_inr: '277.00',
            unexplained_difference_inr: '73.00',
            total_additional_cost_inr: '350.00',
            additional_cost_pct: '4.12',
            effective_exchange_rate: '88.500000',
            analysis_status: 'partial',
            charges: [],
            warnings: [],
            assumptions: [],
            unverified_cost_notice: 'Additional cost detected, but its exact source could not be verified.',
            explanation: {
              summary: 'Summary text.',
              identified_charges: [],
              unexplained_note: 'Additional cost detected, but its exact source could not be verified.',
              improvement_suggestions: [],
            },
            created_at: '2026-12-21T10:01:00Z',
          },
        } as never
      }
      return { data: {} } as never
    })

    renderWithProviders(<HiddenFeePage />, '/hidden-fees')
    const user = userEvent.setup()

    await user.click(screen.getByRole('tab', { name: /upload document/i }))
    expect(screen.getByText(/upload financial document/i)).toBeInTheDocument()

    const fileInput = screen.getByLabelText(/choose document file/i)
    const pdfFile = new File(['%PDF-1.7 test'], 'statement.pdf', { type: 'application/pdf' })
    await user.upload(fileInput, pdfFile)

    await waitFor(() => {
      expect(screen.getByText(/review extracted transaction #1/i)).toBeInTheDocument()
      expect(screen.getByDisplayValue('VERCEL PRO')).toBeInTheDocument()
    })

    await user.click(screen.getByRole('button', { name: /confirm & analyze/i }))

    await waitFor(() => {
      expect(screen.getByText('VERCEL PRO')).toBeInTheDocument()
      expect(screen.getAllByText('Additional cost detected, but its exact source could not be verified.').length).toBeGreaterThan(0)
    })
  })
})
