import { CheckCircleIcon, WarningCircleIcon, XCircleIcon, MinusCircleIcon } from "@phosphor-icons/react"
import type { VerdictBadgeProps } from "../types/components"
import { formatVerdictLabel } from "../lib/verdict"

export function VerdictBadge({
  verdict,
  label,
  variant = "dot",
  authorColor = "violet",
}: VerdictBadgeProps) {
  const text = label ?? formatVerdictLabel(verdict)

  const dotColor =
    verdict === "author"
      ? authorColor === "good"
        ? "bg-ev-good"
        : "bg-ev-violet"
      : verdict === "inconclusive"
        ? "bg-ev-warn"
        : verdict === "not_author"
          ? "bg-ev-bad"
          : "bg-muted-foreground"

  if (variant === "pill") {
    const pillClass =
      verdict === "author"
        ? "bg-ev-good/15 text-ev-good"
        : verdict === "inconclusive"
          ? "bg-ev-warn/15 text-ev-warn"
          : verdict === "not_author"
            ? "bg-ev-bad/15 text-ev-bad"
            : "bg-muted text-muted-foreground"
    const Icon =
      verdict === "author"
        ? CheckCircleIcon
        : verdict === "inconclusive"
          ? WarningCircleIcon
          : verdict === "not_author"
            ? XCircleIcon
            : MinusCircleIcon
    return (
      <span className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[12px] font-medium ${pillClass}`}>
        <Icon weight="fill" className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{text}</span>
      </span>
    )
  }

  return (
    <span className="inline-flex items-center gap-2 text-[13.5px] text-foreground whitespace-nowrap">
      <span className={`h-2 w-2 rounded-full shrink-0 ${dotColor}`} aria-hidden="true" />
      <span>{text}</span>
    </span>
  )
}
