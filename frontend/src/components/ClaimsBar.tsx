import type { ClaimsBarProps } from "../types/components"

export function ClaimsBar({ verified, total, compact = false }: ClaimsBarProps) {
  const safeTotal = Math.max(0, total)
  const safeVerified = Math.max(0, Math.min(verified, safeTotal || verified))
  const pct = safeTotal > 0 ? Math.round((safeVerified / safeTotal) * 100) : 0

  if (compact) {
    return (
      <span className="text-[12.5px] text-muted-foreground tabular-nums whitespace-nowrap">
        {safeVerified} of {safeTotal} verified
      </span>
    )
  }

  return (
    <div className="inline-flex items-center gap-3">
      <div className="h-[5px] w-20 overflow-hidden rounded-full bg-secondary" aria-hidden="true">
        <div
          className="h-full rounded-full bg-ev-violet transition-[width] duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="text-[13px] text-muted-foreground tabular-nums whitespace-nowrap">
        {safeVerified} / {safeTotal}
      </span>
    </div>
  )
}
