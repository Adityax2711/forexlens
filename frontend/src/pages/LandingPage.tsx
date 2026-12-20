import { Link } from 'react-router-dom'
import { Calculator, CreditCard, MessageSquare, Moon, ScanSearch, ShieldCheck, Sun, TrendingUp } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useTheme } from '@/context/ThemeContext'
import { useAuth } from '@/context/AuthContext'

const modules = [
  {
    icon: Calculator,
    title: 'Forex Cost Calculator',
    description:
      'Estimate final INR cost before paying. Separates reference rate, bank markup, foreign transaction fees, and GST without double counting.',
    to: '/calculator',
    cta: 'Open calculator',
  },
  {
    icon: ScanSearch,
    title: 'Hidden Fee Detection',
    description:
      'Audit past international card statements by comparing your actual INR debit against reference rates to isolate conversion spreads, fees, GST, and unexplained charges.',
    to: '/hidden-fees',
    cta: 'Analyze a transaction',
  },
  {
    icon: CreditCard,
    title: 'International Card Comparison',
    description:
      'Rank Indian debit, credit, and forex cards side by side for the exact same foreign purchase, with data verification badges.',
    to: '/compare',
    cta: 'Compare cards',
  },
  {
    icon: MessageSquare,
    title: 'AI Forex Assistant',
    description:
      'Ask questions about forex markups, GST, Dynamic Currency Conversion, and your own calculation results with grounded document citations.',
    to: '/assistant',
    cta: 'Ask assistant',
  },
  {
    icon: TrendingUp,
    title: 'Rate & Fee Tracker',
    description:
      'Monitor INR reference rates, 30-to-365-day historical charts, configurable threshold alerts, and bank fee-rule updates.',
    to: '/tracker',
    cta: 'View tracker',
  },
]

export function LandingPage() {
  const { resolved, toggle } = useTheme()
  const { user } = useAuth()

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      <header className="border-b border-border bg-card">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2.5 font-semibold text-foreground">
            <span className="flex h-8 w-8 items-center justify-center rounded-md bg-primary text-primary-foreground text-sm font-bold">
              FL
            </span>
            <span className="text-base tracking-tight">ForexLens</span>
          </Link>

          <div className="flex items-center gap-3">
            <Button variant="ghost" size="icon" onClick={toggle} aria-label="Toggle theme">
              {resolved === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
            {user ? (
              <Link to="/dashboard">
                <Button size="sm">Open dashboard</Button>
              </Link>
            ) : (
              <>
                <Link to="/login">
                  <Button variant="ghost" size="sm">
                    Sign in
                  </Button>
                </Link>
                <Link to="/register">
                  <Button size="sm">Create account</Button>
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">
        <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-16 lg:py-24">
          <div className="max-w-2xl space-y-6">
            <h1 className="text-3xl sm:text-5xl font-bold tracking-tight text-foreground leading-tight">
              See Beyond Exchange Rates.
            </h1>
            <p className="text-base sm:text-lg text-muted-foreground leading-relaxed">
              Know what an international card payment will actually cost in INR before you pay — markup, transaction
              fees, GST, and cheaper card options in one transparent view.
            </p>
            <div className="flex flex-wrap gap-3 pt-2">
              <Link to="/calculator">
                <Button size="lg">Calculate transaction cost</Button>
              </Link>
              <Link to="/compare">
                <Button variant="outline" size="lg">
                  Compare Indian cards
                </Button>
              </Link>
            </div>
          </div>
        </section>

        <section className="border-t border-border bg-card/60">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
            <div className="mb-8">
              <h2 className="text-2xl font-semibold tracking-tight">Four integrated tools for Indian consumers</h2>
              <p className="text-sm text-muted-foreground mt-1">
                Built around exact Decimal arithmetic, explicit source provenance, and honest disclaimers.
              </p>
            </div>
            <div className="grid gap-5 sm:grid-cols-2">
              {modules.map(({ icon: Icon, title, description, to, cta }) => (
                <Card key={title} className="flex flex-col justify-between">
                  <CardHeader>
                    <div className="h-9 w-9 rounded-md bg-secondary flex items-center justify-center mb-2 text-primary">
                      <Icon className="h-5 w-5" />
                    </div>
                    <CardTitle>{title}</CardTitle>
                    <CardDescription className="leading-relaxed">{description}</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <Link to={to} className="text-sm font-medium text-[var(--accent-blue)] hover:underline">
                      {cta}
                    </Link>
                  </CardContent>
                </Card>
              ))}
            </div>
          </div>
        </section>

        <section className="border-t border-border">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-12 flex flex-col sm:flex-row gap-4 items-start sm:items-center justify-between">
            <div className="flex items-start gap-3 max-w-2xl">
              <ShieldCheck className="h-5 w-5 text-primary shrink-0 mt-0.5" />
              <div className="space-y-1">
                <p className="text-sm font-semibold">Transparency and privacy by design</p>
                <p className="text-sm text-muted-foreground">
                  ForexLens never asks for card numbers, CVV, or PIN. Every rate is clearly distinguished from actual
                  bank settlement, and demo or unverified fee records are labelled openly.
                </p>
              </div>
            </div>
            <Link to="/register">
              <Button variant="secondary">Get started free</Button>
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-border bg-card py-6">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>ForexLens — Forex Cost Transparency Platform</span>
          <span>Estimates only. Final amounts posted by issuing banks may differ.</span>
        </div>
      </footer>
    </div>
  )
}
