import { ArrowRightIcon, CaretRightIcon, FileTextIcon } from "@phosphor-icons/react"
import { formatRelativeCompleted } from "../../lib/date"
import type { RecentInterviewsProps } from "../../types/components"
import { ClaimsBar } from "../ClaimsBar"
import { VerdictBadge } from "../VerdictBadge"

export function RecentInterviews({ runs, onOpenRun, onViewAll }: RecentInterviewsProps) {
  return (
    <section className="mt-8">
      <div className="mb-3 flex items-center justify-between gap-4">
        <h2 className="text-[16px] font-semibold tracking-[-0.3px] text-foreground">
          Recent interviews
        </h2>
        <button
          type="button"
          onClick={onViewAll}
          className="inline-flex items-center gap-1.5 text-[13px] font-medium text-muted-foreground transition-colors hover:text-foreground"
        >
          <span className="hidden sm:inline">View all runs</span>
          <span className="sm:hidden">View all</span>
          <ArrowRightIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      {/* Desktop & Tablet table */}
      <div className="hidden sm:block overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-border text-[12px] font-normal text-muted-foreground">
              <th className="py-2.5 pr-4 font-normal">Candidate</th>
              <th className="hidden lg:table-cell py-2.5 pr-4 font-normal">Role</th>
              <th className="py-2.5 pr-4 font-normal">Verdict</th>
              <th className="py-2.5 pr-4 font-normal">Verified claims</th>
              <th className="py-2.5 pr-4 font-normal">Completed</th>
              <th className="py-2.5 w-8" aria-label="Open" />
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr
                key={run.id}
                onClick={() => onOpenRun(run.id)}
                className="group cursor-pointer border-b border-border transition-colors hover:bg-card"
              >
                <td className="py-3.5 pr-4">
                  <div className="flex items-center gap-2.5">
                    <FileTextIcon
                      weight="fill"
                      className="hidden lg:block h-4 w-4 shrink-0 text-muted-foreground group-hover:text-ev-lav"
                      aria-hidden="true"
                    />
                    <div className="min-w-0">
                      <div className="truncate font-medium text-foreground">{run.name}</div>
                      <div className="truncate text-[12px] text-muted-foreground lg:hidden">
                        {run.role}
                      </div>
                    </div>
                  </div>
                </td>
                <td className="hidden lg:table-cell py-3.5 pr-4 text-[13.5px] text-muted-foreground">
                  {run.role}
                </td>
                <td className="py-3.5 pr-4">
                  <VerdictBadge verdict={run.verdictKey} label={run.verdictLabel} />
                </td>
                <td className="py-3.5 pr-4">
                  <ClaimsBar verified={run.verifiedClaims} total={run.totalClaims} />
                </td>
                <td className="py-3.5 pr-4 text-[13px] text-muted-foreground tabular-nums whitespace-nowrap">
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

      {/* Phone compact list */}
      <ul className="divide-y divide-border border-t border-border sm:hidden">
        {runs.map((run) => (
          <li key={run.id}>
            <button
              type="button"
              onClick={() => onOpenRun(run.id)}
              className="flex w-full items-center justify-between gap-3 py-3.5 text-left transition-colors active:bg-card"
            >
              <div className="min-w-0">
                <div className="truncate text-[14px] font-medium text-foreground">{run.name}</div>
                <div className="mt-0.5 truncate text-[12.5px] text-muted-foreground">{run.role}</div>
              </div>
              <div className="flex shrink-0 flex-col items-end gap-0.5">
                <VerdictBadge verdict={run.verdictKey} label={run.verdictLabel} />
                <ClaimsBar verified={run.verifiedClaims} total={run.totalClaims} compact />
              </div>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
