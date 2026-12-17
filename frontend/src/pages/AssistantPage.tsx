import React, { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, MessageSquarePlus, Send } from 'lucide-react'
import { api, extractErrorMessage } from '@/api/client'
import type { CalculationSummary, ChatMessage, ChatOut, Citation, ConversationSummary } from '@/api/types'
import { useAuth } from '@/context/AuthContext'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { Badge, VerificationBadge } from '@/components/ui/badge'
import { Alert } from '@/components/ui/alert'
import { cn, formatINR, formatNumber } from '@/lib/utils'

const SUGGESTIONS = [
  'Why is my international transaction more expensive?',
  'Explain forex markup.',
  'Compare international card fees.',
  'Explain the difference between reference and settlement rates.',
]

export function AssistantPage() {
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const qc = useQueryClient()

  const calcIdParam = params.get('calculationId')
  const [selectedCalcId, setSelectedCalcId] = useState<string>(calcIdParam || '')
  const [activeConvId, setActiveConvId] = useState<number | null>(null)
  const [input, setInput] = useState('')
  const [localMessages, setLocalMessages] = useState<
    {
      id: string
      role: 'user' | 'assistant'
      content: string
      citations?: Citation[] | null
      grounded?: boolean
      provider?: string
    }[]
  >([])

  const convosQ = useQuery({
    queryKey: ['assistant-conversations'],
    queryFn: async () => (await api.get<ConversationSummary[]>('/assistant/conversations')).data,
    enabled: Boolean(user),
  })

  const calcsQ = useQuery({
    queryKey: ['recent-calculations-assistant'],
    queryFn: async () => (await api.get<CalculationSummary[]>('/forex/calculations?limit=10')).data,
    enabled: Boolean(user),
  })

  const messagesQ = useQuery({
    queryKey: ['assistant-messages', activeConvId],
    queryFn: async () => (await api.get<ChatMessage[]>(`/assistant/conversations/${activeConvId}/messages`)).data,
    enabled: Boolean(user && activeConvId),
  })

  useEffect(() => {
    if (messagesQ.data) {
      setLocalMessages(
        messagesQ.data.map((m) => ({
          id: String(m.id),
          role: m.role,
          content: m.content,
          citations: m.citations,
        })),
      )
    }
  }, [messagesQ.data])

  const chatMutation = useMutation({
    mutationFn: async (message: string) => {
      const payload: Record<string, unknown> = { message }
      if (activeConvId) payload.conversation_id = activeConvId
      if (selectedCalcId) payload.calculation_id = Number(selectedCalcId)
      const { data } = await api.post<ChatOut>('/assistant/chat', payload)
      return data
    },
    onSuccess: (data) => {
      setActiveConvId(data.conversation_id)
      setLocalMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: data.answer,
          citations: data.citations,
          grounded: data.grounded,
          provider: data.provider,
        },
      ])
      if (calcIdParam) {
        params.delete('calculationId')
        setParams(params, { replace: true })
      }
      void qc.invalidateQueries({ queryKey: ['assistant-conversations'] })
    },
  })

  const sendMessage = (text: string) => {
    const trimmed = text.trim()
    if (!trimmed || chatMutation.isPending) return
    setLocalMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: 'user', content: trimmed }])
    setInput('')
    chatMutation.mutate(trimmed)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    sendMessage(input)
  }

  const startNew = () => {
    setActiveConvId(null)
    setLocalMessages([])
  }

  if (!user) {
    return (
      <div className="max-w-lg mx-auto py-12">
        <Card>
          <CardHeader>
            <CardTitle>Sign in to use the AI Forex Assistant</CardTitle>
            <CardDescription>
              Ask grounded questions about forex markups, GST, card fee schedules, and your saved calculations.
            </CardDescription>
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
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AI Forex Financial Assistant</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Grounded in retrieved ForexLens documents and backend Decimal calculations — never invented charges.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={startNew}>
          <MessageSquarePlus className="h-4 w-4" />
          New chat
        </Button>
      </div>

      {/* Optional saved calculation attachment */}
      {calcsQ.data && calcsQ.data.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium text-muted-foreground">Attach saved calculation context (optional):</span>
          <Select
            aria-label="Attach saved calculation"
            className="h-8 w-72 text-xs"
            value={selectedCalcId}
            onChange={(e) => setSelectedCalcId(e.target.value)}
          >
            <option value="">None</option>
            {calcsQ.data.map((c) => (
              <option key={c.id} value={String(c.id)}>
                #{c.id}: {formatNumber(c.amount, 2)} {c.source_currency} → {formatINR(c.total_cost)}
                {c.card_name ? ` (${c.card_name})` : ''}
              </option>
            ))}
          </Select>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-12 items-start">
        {/* Conversation list */}
        <Card className="lg:col-span-3">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Recent conversations</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1 max-h-[520px] overflow-y-auto">
            {!convosQ.data?.length ? (
              <p className="text-xs text-muted-foreground py-2">No conversations yet.</p>
            ) : (
              convosQ.data.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setActiveConvId(c.id)}
                  className={cn(
                    'w-full text-left rounded-md px-2.5 py-2 text-xs truncate transition-colors cursor-pointer',
                    activeConvId === c.id
                      ? 'bg-primary text-primary-foreground font-medium'
                      : 'text-muted-foreground hover:bg-muted hover:text-foreground',
                  )}
                >
                  {c.title}
                </button>
              ))
            )}
          </CardContent>
        </Card>

        {/* Chat window */}
        <Card className="lg:col-span-9 flex flex-col min-h-[540px]">
          <CardContent className="flex-1 flex flex-col justify-between pt-5 gap-4">
            <div className="space-y-4 overflow-y-auto max-h-[460px] pr-1">
              {localMessages.length === 0 ? (
                <div className="py-10 text-center space-y-4">
                  <p className="text-sm font-medium">Ask anything about international card costs</p>
                  <div className="flex flex-wrap justify-center gap-2 max-w-2xl mx-auto">
                    {SUGGESTIONS.map((q) => (
                      <button
                        key={q}
                        type="button"
                        onClick={() => sendMessage(q)}
                        className="rounded-md border border-border bg-muted/50 px-3 py-1.5 text-xs text-foreground hover:bg-muted transition-colors cursor-pointer"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                localMessages.map((m) => (
                  <div key={m.id} className={cn('flex flex-col gap-2', m.role === 'user' ? 'items-end' : 'items-start')}>
                    <div
                      className={cn(
                        'max-w-[85%] rounded-lg px-4 py-3 text-sm whitespace-pre-wrap leading-relaxed',
                        m.role === 'user'
                          ? 'bg-primary text-primary-foreground'
                          : 'bg-muted/70 text-foreground border border-border',
                      )}
                    >
                      {m.content}
                    </div>
                    {m.role === 'assistant' && m.provider && (
                      <div className="flex items-center gap-1.5">
                        <Badge variant={m.grounded ? 'verified' : 'unverified'}>
                          {m.grounded ? 'Grounded in ForexLens data' : 'No verified source found'}
                        </Badge>
                        <Badge>{m.provider === 'none' ? 'Retrieval-only' : `LLM: ${m.provider}`}</Badge>
                      </div>
                    )}
                    {m.role === 'assistant' && m.citations && m.citations.length > 0 && (
                      <div className="max-w-[85%] space-y-1.5">
                        <p className="text-xs font-medium text-muted-foreground flex items-center gap-1">
                          <BookOpen className="h-3.5 w-3.5" /> Sources referenced
                        </p>
                        <div className="grid gap-1.5 sm:grid-cols-2">
                          {m.citations.map((cit, idx) => (
                            <div
                              key={`${cit.document_slug}-${idx}`}
                              className="rounded-md border border-border bg-card p-2.5 text-xs space-y-1"
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-medium truncate">{cit.title}</span>
                                <VerificationBadge status={cit.verification_status} />
                              </div>
                              {cit.heading && <p className="text-muted-foreground font-medium">{cit.heading}</p>}
                              <p className="text-muted-foreground line-clamp-2">{cit.snippet}</p>
                              {cit.source_url && (
                                <a
                                  href={cit.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-[var(--accent-blue)] hover:underline inline-block"
                                >
                                  Reference link
                                </a>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                ))
              )}
              {chatMutation.isPending && (
                <div className="text-xs text-muted-foreground animate-pulse">Searching ForexLens knowledge base...</div>
              )}
            </div>

            <div className="space-y-2 border-t border-border pt-3">
              {chatMutation.isError && <Alert tone="error">{extractErrorMessage(chatMutation.error)}</Alert>}
              <form onSubmit={handleSubmit} className="flex gap-2">
                <Input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="Ask about forex markup, GST, bank card charges, or your calculation..."
                  disabled={chatMutation.isPending}
                />
                <Button type="submit" disabled={chatMutation.isPending || !input.trim()}>
                  <Send className="h-4 w-4" />
                  Send
                </Button>
              </form>
              <p className="text-[11px] text-muted-foreground">
                Information only. Numerical estimates come from the backend Decimal engine; actual bank settlement may
                differ.
              </p>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
