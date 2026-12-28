import { Button } from "./ui/button"
import type { EmptyStateProps } from "../types/components"

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
  secondaryLabel,
  onSecondary,
}: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-border bg-card px-6 py-16 text-center">
      <h2 className="text-[17px] font-semibold tracking-[-0.3px] text-foreground">{title}</h2>
      <p className="mt-2 max-w-md text-[14px] text-muted-foreground">{description}</p>
      {(actionLabel || secondaryLabel) && (
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          {actionLabel && onAction && (
            <Button onClick={onAction} className="bg-ev-accent text-white hover:bg-ev-accent-hover">
              {actionLabel}
            </Button>
          )}
          {secondaryLabel && onSecondary && (
            <Button variant="outline" onClick={onSecondary}>
              {secondaryLabel}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}
