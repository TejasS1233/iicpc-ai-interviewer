import type { ActivityChartCardProps } from "../../types/components"

export function ActivityChartCard({
  totalCompleted,
  dateSpanLabel,
  buckets,
  maxBucketCount,
}: ActivityChartCardProps) {
  const yMax = Math.max(6, Math.ceil(maxBucketCount / 2) * 2)
  const ticks = [yMax, Math.round((yMax * 2) / 3), Math.round(yMax / 3), 0]
  const completedLabel = totalCompleted === 1 ? "completed interview" : "completed interviews"

  return (
    <section className="rounded-xl border border-border bg-card p-4 sm:p-5 lg:p-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-[13.5px] font-medium text-foreground sm:text-[14px]">
            Interview activity
          </h2>
          <div className="mt-1 flex items-baseline gap-2 sm:mt-1.5 sm:gap-2.5">
            <span className="text-[28px] font-semibold leading-none tracking-[-0.8px] text-foreground tabular-nums sm:text-[32px]">
              {totalCompleted}
            </span>
            <span className="text-[12.5px] text-muted-foreground sm:text-[13px]">
              {completedLabel}
            </span>
          </div>
        </div>
        <span className="whitespace-nowrap text-[12px] text-muted-foreground sm:text-[12.5px]">
          {dateSpanLabel}
        </span>
      </div>

      <div className="mt-4 flex gap-2.5 sm:mt-5 sm:gap-3">
        {/* Y-axis ticks */}
        <div
          className="flex h-[112px] w-4 shrink-0 flex-col justify-between text-right text-[11px] text-muted-foreground tabular-nums sm:h-[156px] sm:text-[11.5px]"
          aria-hidden="true"
        >
          {ticks.map((tick, i) => (
            <span key={`${tick}-${i}`} className="leading-none">
              {tick}
            </span>
          ))}
        </div>

        {/* Bars */}
        <div className="relative min-w-0 flex-1">
          {/* Grid lines */}
          <div
            className="pointer-events-none absolute inset-x-0 top-0 bottom-0 flex flex-col justify-between"
            aria-hidden="true"
          >
            {ticks.map((_, i) => (
              <div key={i} className="h-px w-full bg-border/70" />
            ))}
          </div>

          <div
            className="relative flex h-[112px] items-end justify-between gap-1 sm:h-[156px] sm:gap-2"
            role="img"
            aria-label={`Daily completed interviews: ${totalCompleted} total across ${buckets.length} days`}
          >
            {buckets.map((bucket) => {
              const heightPct = yMax > 0 ? Math.max(bucket.count > 0 ? 6 : 0, (bucket.count / yMax) * 100) : 0
              return (
                <div
                  key={bucket.dateKey}
                  className="flex h-full min-w-0 flex-1 flex-col items-center justify-end"
                  title={`${bucket.dateKey}: ${bucket.count} interview${bucket.count === 1 ? "" : "s"}`}
                >
                  <div className="flex w-full flex-1 items-end justify-center">
                    <div
                      className={`w-full max-w-[20px] rounded-t-[4px] rounded-b-[2px] transition-[height] duration-300 ${
                        bucket.isLatest ? "bg-ev-lav" : "bg-ev-violet"
                      }`}
                      style={{ height: `${heightPct}%` }}
                    />
                  </div>
                </div>
              )
            })}
          </div>

          <div className="mt-2 flex items-center justify-between gap-1 sm:gap-2">
            {buckets.map((bucket) => (
              <span
                key={bucket.dateKey}
                className="flex-1 truncate text-center text-[10.5px] text-muted-foreground tabular-nums sm:text-[11.5px]"
              >
                {bucket.dayLabel}
              </span>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}
