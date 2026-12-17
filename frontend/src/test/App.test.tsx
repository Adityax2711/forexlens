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
  it('prompts anonymous users to sign in', () => {
    renderWithProviders(<AssistantPage />, '/assistant')
    expect(screen.getByText(/sign in to use the ai forex assistant/i)).toBeInTheDocument()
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
