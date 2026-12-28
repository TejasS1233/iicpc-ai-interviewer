import { CalendarBlankIcon, CaretDownIcon, PlusSquareIcon } from "@phosphor-icons/react"
import { useNavigate } from "react-router-dom"
import { EmptyState } from "../components/EmptyState"
import { ActivityChartCard } from "../components/overview/ActivityChartCard"
import { RecentInterviews } from "../components/overview/RecentInterviews"
import { VerdictMixCard } from "../components/overview/VerdictMixCard"
import { Button } from "../components/ui/button"
import { useOverviewController } from "../controllers/useOverviewController"
import { rangeLabel } from "../lib/date"
import type { OverviewRangeKey } from "../types/domain"

const RANGE_OPTIONS: readonly OverviewRangeKey[] = ["7d", "14d", "30d", "all"]

export function OverviewPage() {
  const navigate = useNavigate()
  const { range, setRange, metrics, renderState, retry } = useOverviewController()

  return (
    <div>
      {/* Page header */}
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[24px] font-semibold tracking-[-0.55px] text-foreground">
          Overview
        </h1>
        <div className="flex items-center gap-2.5">
          <div className="relative hidden sm:inline-flex items-center">
            <CalendarBlankIcon
              weight="fill"
              className="pointer-events-none absolute left-3 h-3.5 w-3.5 text-muted-foreground"
              aria-hidden="true"
            />
            <select
              aria-label="Date range"
              value={range}
              onChange={(e) => setRange(e.target.value as OverviewRangeKey)}
              className="h-9 appearance-none rounded-lg border border-border bg-card pl-8 pr-8 text-[13px] font-medium text-foreground transition-colors hover:border-ring/50 focus:outline-none focus:ring-2 focus:ring-ring/40"
            >
              {RANGE_OPTIONS.map((opt) => (
                <option key={opt} value={opt} className="bg-popover text-popover-foreground">
                  {rangeLabel(opt)}
                </option>
              ))}
            </select>
            <CaretDownIcon
              weight="fill"
              className="pointer-events-none absolute right-2.5 h-3 w-3 text-muted-foreground"
              aria-hidden="true"
            />
          </div>

          <Button
            onClick={() => navigate("/new")}
            className="h-9 rounded-lg bg-ev-accent px-3.5 text-[13px] font-medium text-white hover:bg-ev-accent-hover"
          >
            <PlusSquareIcon weight="fill" className="mr-1.5 h-4 w-4" aria-hidden="true" />
            <span>New interview</span>
          </Button>
        </div>
      </header>

      {renderState.kind === "loading" && (
        <div className="space-y-6" aria-busy="true" aria-label="Loading overview">
          <div className="grid gap-4 lg:grid-cols-[1.65fr_1fr]">
            <div className="h-[268px] animate-pulse rounded-xl border border-border bg-card" />
            <div className="h-[268px] animate-pulse rounded-xl border border-border bg-card" />
          </div>
          <div className="h-[280px] animate-pulse rounded-xl border border-border bg-card" />
        </div>
      )}

      {renderState.kind === "error" && (
        <EmptyState
          title="Could not load workspace data"
          description={renderState.message}
          actionLabel="Retry"
          onAction={retry}
        />
      )}

      {renderState.kind === "empty" && (
        <EmptyState
          title="No interviews yet"
          description="Start your first evidence-first interview to verify candidate claims against code, commits, and answers."
          actionLabel="Start an interview"
          onAction={() => navigate("/new")}
          secondaryLabel="Open runs library"
          onSecondary={() => navigate("/runs")}
        />
      )}

      {renderState.kind === "populated" && metrics && (
        <>
          <div className="grid gap-4 lg:grid-cols-[1.65fr_1fr]">
            <ActivityChartCard
              totalCompleted={metrics.totalCompleted}
              dateSpanLabel={metrics.dateSpanLabel}
              buckets={metrics.dailyBuckets}
              maxBucketCount={metrics.maxBucketCount}
            />
            <VerdictMixCard
              totalCompleted={metrics.totalCompleted}
              items={metrics.verdictMix}
            />
          </div>

          <RecentInterviews
            runs={metrics.recentRuns}
            onOpenRun={(runId) => navigate(`/report/${encodeURIComponent(runId)}`)}
            onViewAll={() => navigate("/runs")}
          />
        </>
      )}
    </div>
  )
}
