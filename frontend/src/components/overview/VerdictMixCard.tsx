import type { VerdictArcSegment, VerdictMixCardProps } from "../../types/components"

const COLORS = {
  author: "var(--ev-violet)",
  inconclusive: "var(--ev-warn)",
  not_author: "var(--ev-bad)",
} as const

const DOT_CLASSES = {
  author: "bg-ev-violet",
  inconclusive: "bg-ev-warn",
  not_author: "bg-ev-bad",
} as const

export function VerdictMixCard({ totalCompleted, items }: VerdictMixCardProps) {
  const size = 148
  const stroke = 14
  const radius = (size - stroke) / 2
  const circumference = 2 * Math.PI * radius
  const gap = totalCompleted > 0 ? 3 : 0
  const verdictsLabel = totalCompleted === 1 ? "Verdict" : "Verdicts"

  const segments = items.reduce<VerdictArcSegment[]>((acc, item) => {
    const prevOffset = acc.length > 0 ? acc[acc.length - 1].nextOffset : 0
    const rawLen = totalCompleted > 0 ? (item.count / totalCompleted) * circumference : 0
    const len = rawLen > gap ? rawLen - gap : rawLen
    acc.push({
      key: item.key,
      strokeDasharray: `${Math.max(0, len)} ${circumference}`,
      strokeDashoffset: -prevOffset,
      color: COLORS[item.key],
      nextOffset: prevOffset + rawLen,
    })
    return acc
  }, [])

  return (
    <section className="rounded-xl border border-border bg-card p-4 sm:p-5 lg:p-6">
      <h2 className="text-[13.5px] font-medium text-foreground sm:text-[14px]">Verdict mix</h2>

      <div className="mt-3.5 flex items-center gap-5 sm:mt-5 sm:justify-start sm:gap-10 lg:justify-between lg:gap-6">
        <div className="relative flex h-[106px] w-[106px] shrink-0 items-center justify-center sm:h-[148px] sm:w-[148px]">
          <svg
            viewBox={`0 0 ${size} ${size}`}
            className="h-[106px] w-[106px] -rotate-90 sm:h-[148px] sm:w-[148px]"
            aria-hidden="true"
          >
            <circle
              cx={size / 2}
              cy={size / 2}
              r={radius}
              fill="none"
              stroke="currentColor"
              strokeWidth={stroke}
              className="text-secondary"
            />
            {segments.map((seg) =>
              seg.strokeDasharray.startsWith("0 ") ? null : (
                <circle
                  key={seg.key}
                  cx={size / 2}
                  cy={size / 2}
                  r={radius}
                  fill="none"
                  stroke={seg.color}
                  strokeWidth={stroke}
                  strokeDasharray={seg.strokeDasharray}
                  strokeDashoffset={seg.strokeDashoffset}
                />
              ),
            )}
          </svg>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
            <span className="text-[22px] font-semibold leading-none tracking-[-0.6px] text-foreground tabular-nums sm:text-[28px]">
              {totalCompleted}
            </span>
            <span className="mt-0.5 text-[11px] text-muted-foreground sm:mt-1 sm:text-[12px]">
              {verdictsLabel}
            </span>
          </div>
        </div>

        <ul className="flex min-w-0 flex-1 flex-col gap-2.5 sm:max-w-[230px] sm:gap-3.5">
          {items.map((item) => (
            <li key={item.key} className="flex items-center justify-between gap-3 text-[13px] sm:text-[13.5px]">
              <span className="inline-flex min-w-0 items-center gap-2 text-foreground">
                <span className={`h-2 w-2 shrink-0 rounded-full ${DOT_CLASSES[item.key]}`} aria-hidden="true" />
                <span className="truncate">{item.label}</span>
              </span>
              <span className="inline-flex shrink-0 items-center gap-3 tabular-nums sm:gap-4">
                <span className="font-semibold text-foreground">{item.count}</span>
                <span className="w-8 text-right text-muted-foreground sm:w-9">{item.percentage}%</span>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}
