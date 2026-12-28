import {
  ArrowCounterClockwiseIcon,
  CaretDownIcon,
  CaretRightIcon,
  FileTextIcon,
  PlusSquareIcon,
  ScalesIcon,
} from "@phosphor-icons/react"
import { useNavigate } from "react-router-dom"
import { ClaimsBar } from "../components/ClaimsBar"
import { EmptyState } from "../components/EmptyState"
import { VerdictBadge } from "../components/VerdictBadge"
import { Button } from "../components/ui/button"
import { useRunsController } from "../controllers/useRunsController"
import { formatRelativeCompleted } from "../lib/date"
import type { RunsFilterOrigin } from "../types/domain"

export function RunsPage() {
  const navigate = useNavigate()
  const ctrl = useRunsController()

  const tabs = [
    { key: "all", label: "All runs", count: ctrl.counts.all },
    { key: "author", label: "Author", count: ctrl.counts.author },
    { key: "inconclusive", label: "Inconclusive", count: ctrl.counts.inconclusive },
    { key: "not_author", label: "Not author", count: ctrl.counts.not_author },
  ] as const

  const hasFilters =
    ctrl.filter.verdict !== "all" ||
    ctrl.filter.origin !== "all" ||
    ctrl.filter.candidate !== "all" ||
    Boolean(ctrl.filter.query.trim())

  return (
    <div>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[24px] font-semibold tracking-[-0.55px] text-foreground">Runs</h1>
          <p className="mt-1 text-[13.5px] text-muted-foreground">
            {ctrl.counts.all} completed interview{ctrl.counts.all === 1 ? "" : "s"} saved in this workspace.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <Button variant="outline" size="sm" onClick={() => navigate("/compare")}>
            <ScalesIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Compare
          </Button>
          <Button
            size="sm"
            onClick={() => navigate("/new")}
            className="bg-ev-accent text-white hover:bg-ev-accent-hover"
          >
            <PlusSquareIcon weight="fill" className="mr-1.5 h-4 w-4" aria-hidden="true" />
            New interview
          </Button>
        </div>
      </header>

      {ctrl.isLoading ? (
        <div className="h-[340px] animate-pulse rounded-xl border border-border bg-card" />
      ) : ctrl.errorMessage ? (
        <EmptyState
          title="Could not load runs"
          description={ctrl.errorMessage}
          actionLabel="Retry"
          onAction={ctrl.retry}
        />
      ) : ctrl.allRuns.length === 0 ? (
        <EmptyState
          title="No saved runs yet"
          description="Completed interviews and harness runs will appear here with full reports and citations."
          actionLabel="Start an interview"
          onAction={() => navigate("/new")}
        />
      ) : (
        <>
          {/* Filter bar */}
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex flex-wrap items-center gap-1 rounded-lg border border-border bg-card p-1">
              {tabs.map((tab) => {
                const active = ctrl.filter.verdict === tab.key
                return (
                  <button
                    key={tab.key}
                    type="button"
                    onClick={() => ctrl.setVerdict(tab.key)}
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12.5px] font-medium transition-colors ${
                      active ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <span>{tab.label}</span>
                    <span className="tabular-nums opacity-75">{tab.count}</span>
                  </button>
                )
              })}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="relative inline-flex items-center">
                <select
                  aria-label="Filter by candidate"
                  value={ctrl.filter.candidate}
                  onChange={(e) => ctrl.setCandidate(e.target.value)}
                  className="h-9 appearance-none rounded-lg border border-border bg-card pl-3 pr-8 text-[13px] text-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                >
                  <option value="all" className="bg-popover">All candidates</option>
                  {ctrl.candidates.map((c) => (
                    <option key={c} value={c} className="bg-popover">{c}</option>
                  ))}
                </select>
                <CaretDownIcon weight="fill" className="pointer-events-none absolute right-2.5 h-3 w-3 text-muted-foreground" />
              </div>

              <div className="relative inline-flex items-center">
                <select
                  aria-label="Filter by source"
                  value={ctrl.filter.origin}
                  onChange={(e) => ctrl.setOrigin(e.target.value as RunsFilterOrigin)}
                  className="h-9 appearance-none rounded-lg border border-border bg-card pl-3 pr-8 text-[13px] text-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                >
                  <option value="all" className="bg-popover">All sources</option>
                  <option value="ui" className="bg-popover">This UI</option>
                  <option value="harness" className="bg-popover">Harness</option>
                </select>
                <CaretDownIcon weight="fill" className="pointer-events-none absolute right-2.5 h-3 w-3 text-muted-foreground" />
              </div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-border text-[12px] text-muted-foreground">
                  <th className="py-2.5 pr-4 font-normal">Candidate</th>
                  <th className="hidden md:table-cell py-2.5 pr-4 font-normal">Role</th>
                  <th className="py-2.5 pr-4 font-normal">Verdict</th>
                  <th className="hidden sm:table-cell py-2.5 pr-4 font-normal">Verified claims</th>
                  <th className="hidden lg:table-cell py-2.5 pr-4 font-normal">Turns</th>
                  <th className="hidden sm:table-cell py-2.5 pr-4 font-normal">Completed</th>
                  <th className="py-2.5 w-8" aria-label="Open" />
                </tr>
              </thead>
              <tbody>
                {ctrl.filteredRuns.map((run) => (
                  <tr
                    key={run.id}
                    onClick={() => navigate(`/report/${encodeURIComponent(run.id)}`)}
                    className="group cursor-pointer border-b border-border transition-colors hover:bg-card"
                  >
                    <td className="py-3.5 pr-4">
                      <div className="flex items-center gap-2.5">
                        <FileTextIcon
                          weight="fill"
                          className="h-4 w-4 shrink-0 text-muted-foreground group-hover:text-ev-lav"
                          aria-hidden="true"
                        />
                        <div className="min-w-0">
                          <div className="truncate font-medium text-foreground">{run.name}</div>
                          <div className="truncate text-[12px] text-muted-foreground md:hidden">{run.role}</div>
                        </div>
                      </div>
                    </td>
                    <td className="hidden md:table-cell py-3.5 pr-4 text-[13.5px] text-muted-foreground">
                      {run.role}
                    </td>
                    <td className="py-3.5 pr-4">
                      <VerdictBadge verdict={run.verdictKey} label={run.verdictLabel} />
                    </td>
                    <td className="hidden sm:table-cell py-3.5 pr-4">
                      <ClaimsBar verified={run.verifiedClaims} total={run.totalClaims} />
                    </td>
                    <td className="hidden lg:table-cell py-3.5 pr-4 text-[13.5px] font-medium text-foreground tabular-nums">
                      {run.turns}
                    </td>
                    <td className="hidden sm:table-cell py-3.5 pr-4 text-[13px] text-muted-foreground tabular-nums whitespace-nowrap">
                      {formatRelativeCompleted(run.createdMs)}
                    </td>
                    <td className="py-3.5 text-right">
                      <CaretRightIcon
                        weight="fill"
                        className="ml-auto h-3.5 w-3.5 text-muted-foreground group-hover:text-foreground"
                        aria-hidden="true"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {hasFilters && (
            <div className="mt-4 flex justify-end">
              <button
                type="button"
                onClick={ctrl.resetFilters}
                className="inline-flex items-center gap-1.5 text-[13px] text-muted-foreground hover:text-foreground"
              >
                <ArrowCounterClockwiseIcon weight="fill" className="h-3.5 w-3.5" />
                Reset filters
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}
