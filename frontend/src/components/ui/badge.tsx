import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium border',
  {
    variants: {
      variant: {
        default: 'bg-secondary text-secondary-foreground border-border',
        verified: 'bg-[var(--success-bg)] text-[var(--success)] border-[var(--success)]/30',
        unverified: 'bg-[var(--warning-bg)] text-[var(--warning)] border-[var(--warning)]/30',
        demo: 'bg-[var(--info-bg)] text-[var(--info)] border-[var(--info)]/30',
        destructive: 'bg-destructive/10 text-destructive border-destructive/30',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  },
)

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant, className }))} {...props} />
}

export function VerificationBadge({ status, isDemo }: { status?: string; isDemo?: boolean }) {
  if (isDemo || status === 'demo') {
    return <Badge variant="demo">DEMO DATA</Badge>
  }
  if (status === 'verified') {
    return <Badge variant="verified">Verified</Badge>
  }
  return <Badge variant="unverified">Unverified source</Badge>
}
