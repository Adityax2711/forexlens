import * as React from 'react'
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from 'lucide-react'
import { cn } from '@/lib/utils'

type AlertTone = 'info' | 'warning' | 'error' | 'success'

const toneStyles: Record<AlertTone, string> = {
  info: 'bg-[var(--info-bg)] text-[var(--info)] border-[var(--info)]/30',
  warning: 'bg-[var(--warning-bg)] text-[var(--warning)] border-[var(--warning)]/30',
  error: 'bg-destructive/10 text-destructive border-destructive/30',
  success: 'bg-[var(--success-bg)] text-[var(--success)] border-[var(--success)]/30',
}

const icons: Record<AlertTone, React.ComponentType<{ className?: string }>> = {
  info: Info,
  warning: AlertTriangle,
  error: AlertCircle,
  success: CheckCircle2,
}

export function Alert({
  tone = 'info',
  title,
  children,
  className,
}: {
  tone?: AlertTone
  title?: string
  children: React.ReactNode
  className?: string
}) {
  const Icon = icons[tone]
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={cn('flex gap-3 rounded-md border p-3.5 text-sm leading-relaxed', toneStyles[tone], className)}
    >
      <Icon className="h-4 w-4 shrink-0 mt-0.5" />
      <div className="min-w-0 flex-1 space-y-1">
        {title && <p className="font-semibold">{title}</p>}
        <div className="text-foreground/90">{children}</div>
      </div>
    </div>
  )
}
