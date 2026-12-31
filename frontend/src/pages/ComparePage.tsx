import {
  ArrowRightIcon,
  CaretRightIcon,
  ChartBarIcon,
  CheckSquareIcon,
  ChecksIcon,
  InfoIcon,
  PencilSimpleIcon,
  QuestionIcon,
  RankingIcon,
  XSquareIcon,
} from "@phosphor-icons/react"
import { useEffect } from "react"
import { useNavigate } from "react-router-dom"
import { ClaimsBar } from "../components/ClaimsBar"
import { EmptyState } from "../components/EmptyState"
import { LevelMeter } from "../components/LevelMeter"
import { VerdictBadge } from "../components/VerdictBadge"
import { Button } from "../components/ui/button"
import { useCompareController } from "../controllers/useCompareController"
import { RANKING_RULES, computeJobFitLevel, formatJobFitCoverage } from "../lib/compare-selectors"
import { formatRelativeCompleted } from "../lib/date"
import { formatClock } from "../lib/integrity"
import { formatVerdictLabel, normalizeVerdictKey } from "../lib/verdict"

export function ComparePage() {
  const navigate = useNavigate()
  const ctrl = useCompareController()
  const { state, runs, setHelpOpen, setDetailRun } = ctrl

  const isRanked = state.phase.kind === "ranked"
  const activeDetailEntry =
    isRanked && state.activeDetailRunId
      ? state.phase.result.ranking.find((entry) => entry.run_id === state.activeDetailRunId) ?? null
      : null
  const activeDetailRunMeta = activeDetailEntry
    ? runs.find((run) => run.id === activeDetailEntry.run_id) ?? null
    : null

  useEffect(() => {
    if (!state.howRankingWorksOpen && !state.activeDetailRunId) return
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return
      if (state.howRankingWorksOpen) {
        setHelpOpen(false)
      } else if (state.activeDetailRunId) {
        setDetailRun(null)
      }
    }
    window.addEventListener("keydown", handleKeyDown)
    return () => window.removeEventListener("keydown", handleKeyDown)
  }, [setDetailRun, setHelpOpen, state.activeDetailRunId, state.howRankingWorksOpen])

  const detailMetaParts: string[] = []
  if (activeDetailRunMeta?.role) detailMetaParts.push(activeDetailRunMeta.role)
  if (activeDetailRunMeta?.createdMs !== null && activeDetailRunMeta?.createdMs !== undefined) {
    detailMetaParts.push(formatRelativeCompleted(activeDetailRunMeta.createdMs))
  }
  if (activeDetailRunMeta) {
    const turnCount = activeDetailRunMeta.turns
    detailMetaParts.push(`${turnCount} ${turnCount === 1 ? "turn" : "turns"}`)
  }

  return (
    <div>
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[24px] font-semibold tracking-[-0.55px] text-foreground">
            {isRanked ? "Ranked results" : "Compare candidates"}
          </h1>
          <p className="mt-[9px] text-[13.5px] text-muted-foreground">
            {isRanked
              ? "Sorted by authorship first. Select a run to see the evidence behind its position."
              : "Choose saved interviews to rank by authorship, skill levels and job fit."}
          </p>
        </div>
        {isRanked ? (
          <Button variant="outline" size="sm" onClick={ctrl.resetResult}>
            <PencilSimpleIcon weight="fill" className="mr-1.5 h-4 w-4 text-muted-foreground" aria-hidden="true" />
            Edit selection
          </Button>
        ) : (
          <Button variant="outline" size="sm" onClick={() => ctrl.setHelpOpen(true)}>
            <QuestionIcon weight="fill" className="mr-1.5 h-4 w-4 text-muted-foreground" aria-hidden="true" />
            How ranking works
          </Button>
        )}
      </header>

      {ctrl.isLoading ? (
        <div className="mt-[29px] h-[340px] animate-pulse rounded-xl border border-border bg-card" />
      ) : ctrl.errorMessage ? (
        <div className="mt-[29px]">
          <EmptyState
            title="Could not load runs for comparison"
            description={ctrl.errorMessage}
            actionLabel="Retry"
            onAction={ctrl.retry}
          />
        </div>
      ) : runs.length === 0 ? (
        <div className="mt-[29px]">
          <EmptyState
            title="No saved runs to compare"
            description="Complete at least two interviews to rank candidates side by side."
            actionLabel="Start an interview"
            onAction={() => navigate("/new")}
          />
        </div>
      ) : state.phase.kind === "ranked" ? (
        <section className="mt-[26px]">
          <div className="overflow-x-auto">
            <div className="min-w-[820px]">
              <div className="grid grid-cols-[70px_minmax(190px,1.55fr)_minmax(130px,1.05fr)_minmax(125px,1fr)_minmax(135px,1.1fr)_minmax(145px,1.15fr)_minmax(110px,0.9fr)_24px] items-center border-b border-border pb-2.5 text-[12px] text-muted-foreground">
                <span>Rank</span>
                <span>Candidate</span>
                <span>Verdict</span>
                <span>Ownership</span>
                <span>Understanding</span>
                <span>Design reasoning</span>
                <span>Job fit</span>
                <span aria-hidden="true" />
              </div>

              <div>
                {state.phase.result.ranking.map((entry, idx) => {
                  const vk = normalizeVerdictKey(entry.verdict)
                  const runMeta = runs.find((run) => run.id === entry.run_id)
                  const jobFitLevel = computeJobFitLevel(entry.detail?.job_fit)
                  return (
                    <button
                      key={entry.run_id}
                      type="button"
                      onClick={() => ctrl.setDetailRun(entry.run_id)}
                      className="grid h-[72px] w-full grid-cols-[70px_minmax(190px,1.55fr)_minmax(130px,1.05fr)_minmax(125px,1fr)_minmax(135px,1.1fr)_minmax(145px,1.15fr)_minmax(110px,0.9fr)_24px] items-center border-b border-border text-left transition-colors hover:bg-secondary/35 focus-visible:bg-secondary/35 focus-visible:outline-none"
                    >
                      <span className="text-[18px] font-medium text-foreground tabular-nums">
                        {idx + 1}
                      </span>
                      <span className="min-w-0 pr-3">
                        <span className="block truncate text-[14px] font-medium text-foreground">
                          {entry.name}
                        </span>
                        <span className="mt-[2px] block truncate text-[12.5px] text-muted-foreground">
                          {runMeta?.role || "Candidate"}
                        </span>
                      </span>
                      <span className="pr-2">
                        <VerdictBadge
                          verdict={vk}
                          label={formatVerdictLabel(vk, entry.verdict)}
                          authorColor="good"
                        />
                      </span>
                      <span>
                        <LevelMeter level={entry.skills.ownership} />
                      </span>
                      <span>
                        <LevelMeter level={entry.skills.understanding} />
                      </span>
                      <span>
                        <LevelMeter level={entry.skills.design_reasoning} />
                      </span>
                      <span className="block">
                        <LevelMeter level={jobFitLevel} />
                        <span className="mt-0.5 block text-[11px] text-muted-foreground">
                          {formatJobFitCoverage(entry.detail?.job_fit)}
                        </span>
                      </span>
                      <span className="flex justify-end text-muted-foreground">
                        <CaretRightIcon weight="fill" className="h-[15px] w-[15px]" aria-hidden="true" />
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          <div className="mt-6 rounded-xl border border-border bg-card p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="text-[14px] font-semibold text-foreground">Timing and integrity vs the group</h3>
              {(() => {
                const timed = state.phase.result.ranking
                  .map((entry) => runs.find((run) => run.id === entry.run_id)?.raw.integrity?.avg_question_seconds)
                  .filter((value): value is number => typeof value === "number")
                const avg = timed.length ? Math.round((timed.reduce((sum, v) => sum + v, 0) / timed.length) * 10) / 10 : null
                return (
                  <span className="text-[12px] text-muted-foreground tabular-nums">
                    Group average per question: {avg === null ? "—" : formatClock(avg)}
                  </span>
                )
              })()}
            </div>
            <p className="mt-1 text-[12px] text-muted-foreground">
              Integrity flags are facts beside the verdict. They never change the ranking.
            </p>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-[12.5px] text-foreground [&_th]:pb-2 [&_th]:pr-3 [&_th]:text-[11.5px] [&_th]:font-medium [&_th]:text-muted-foreground [&_td]:py-1.5 [&_td]:pr-3">
                <thead>
                  <tr className="border-b border-border">
                    <th>Rank</th>
                    <th>Candidate</th>
                    <th>Avg time / question</th>
                    <th>Flags</th>
                    <th>Tab switches</th>
                  </tr>
                </thead>
                <tbody>
                  {state.phase.result.ranking.map((entry, idx) => {
                    const meta = runs.find((run) => run.id === entry.run_id)?.raw.integrity
                    return (
                      <tr key={`integrity-${entry.run_id}`} className="border-b border-border/60">
                        <td className="tabular-nums">{idx + 1}</td>
                        <td>{entry.name}</td>
                        <td className="tabular-nums">{meta?.avg_question_seconds != null ? formatClock(meta.avg_question_seconds) : "—"}</td>
                        <td className="tabular-nums">{meta?.flagged ?? "—"}</td>
                        <td className="tabular-nums">{meta?.tab_switches ?? "—"}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>

          <footer className="mt-[25px] flex flex-wrap items-center justify-between gap-4">
            <span className="inline-flex items-center gap-2 text-[13px] text-muted-foreground">
              <ChartBarIcon weight="fill" className="h-[17px] w-[17px] text-ev-lav" aria-hidden="true" />
              Skill levels range from 1 to 4. Unassessed skills have no score.
            </span>
            <button
              type="button"
              onClick={() => ctrl.setHelpOpen(true)}
              className="inline-flex items-center gap-1.5 text-[13px] font-medium text-foreground transition-colors hover:text-ev-lav"
            >
              How ranking works
              <ArrowRightIcon weight="fill" className="h-[15px] w-[15px] text-muted-foreground" aria-hidden="true" />
            </button>
          </footer>
        </section>
      ) : (
        <section className="mt-[29px]">
          <div className="flex items-center justify-between gap-4">
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={ctrl.selectAll}>
                <ChecksIcon weight="fill" className="mr-1.5 h-4 w-4 text-muted-foreground" aria-hidden="true" />
                Select all
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={ctrl.clearSelection}
                className="text-muted-foreground hover:text-foreground"
              >
                Clear
              </Button>
            </div>
            <span className="text-[13px] text-muted-foreground tabular-nums">
              {state.selectedIds.length} selected
            </span>
          </div>

          {state.phase.kind === "error" && (
            <div className="mt-3 rounded-lg border border-ev-bad/40 bg-ev-bad/10 px-4 py-2.5 text-[13px] text-ev-bad">
              {state.phase.message}
            </div>
          )}

          <div className="mt-[13px] overflow-x-auto">
            <div className="min-w-[720px]">
              <div className="grid grid-cols-[42px_minmax(180px,1.35fr)_minmax(160px,1.15fr)_minmax(145px,1fr)_minmax(160px,1.05fr)_minmax(130px,0.9fr)] items-center px-3 pb-2 text-[12px] text-muted-foreground">
                <span aria-hidden="true" />
                <span>Candidate</span>
                <span>Role</span>
                <span>Verdict</span>
                <span>Verified claims</span>
                <span>Completed</span>
              </div>

              <div className="space-y-1">
                {runs.map((run) => {
                  const selected = state.selectedIds.includes(run.id)
                  return (
                    <button
                      key={run.id}
                      type="button"
                      role="checkbox"
                      aria-checked={selected}
                      onClick={() => ctrl.toggleRun(run.id)}
                      className={`grid h-[68px] w-full grid-cols-[42px_minmax(180px,1.35fr)_minmax(160px,1.15fr)_minmax(145px,1fr)_minmax(160px,1.05fr)_minmax(130px,0.9fr)] items-center rounded-[8px] border px-3 text-left transition-colors ${
                        selected
                          ? "border-ev-violet/35 bg-ev-selected"
                          : "border-border/60 bg-card hover:bg-secondary/35"
                      }`}
                    >
                      <span className="flex items-center">
                        {selected ? (
                          <CheckSquareIcon
                            weight="fill"
                            className="h-[21px] w-[21px] text-ev-violet"
                            aria-hidden="true"
                          />
                        ) : (
                          <span
                            className="block h-[17px] w-[17px] rounded-[4px] border border-border bg-background/40"
                            aria-hidden="true"
                          />
                        )}
                      </span>
                      <span className="truncate pr-3 text-[14px] font-medium text-foreground">
                        {run.name}
                      </span>
                      <span className="truncate pr-3 text-[13px] text-muted-foreground">
                        {run.role}
                      </span>
                      <span className="pr-2">
                        <VerdictBadge
                          verdict={run.verdictKey}
                          label={run.verdictLabel}
                          authorColor="good"
                        />
                      </span>
                      <span>
                        <ClaimsBar verified={run.verifiedClaims} total={run.totalClaims} />
                      </span>
                      <span className="text-[13px] text-muted-foreground tabular-nums">
                        {formatRelativeCompleted(run.createdMs)}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          <footer className="mt-[27px] flex flex-wrap items-center justify-between gap-4">
            <span className="inline-flex items-center gap-2 text-[13px] text-muted-foreground">
              <InfoIcon weight="fill" className="h-[17px] w-[17px]" aria-hidden="true" />
              Selections last for this session.
            </span>
            <Button
              disabled={state.selectedIds.length === 0 || state.phase.kind === "ranking"}
              onClick={() => void ctrl.rankSelected()}
              className="bg-ev-accent text-white hover:bg-ev-accent-hover disabled:bg-secondary disabled:text-muted-foreground"
            >
              <RankingIcon weight="fill" className="mr-1.5 h-4 w-4" aria-hidden="true" />
              {state.phase.kind === "ranking" ? "Ranking…" : "Rank selected"}
            </Button>
          </footer>
        </section>
      )}

      {activeDetailEntry && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={activeDetailEntry.name}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) ctrl.setDetailRun(null)
          }}
        >
          <div className="w-full max-w-[540px] rounded-xl border border-border bg-popover p-6 shadow-2xl">
            <div className="flex items-center justify-between gap-4">
              <h2 className="text-[18px] font-semibold tracking-[-0.2px] text-foreground">
                {activeDetailEntry.name}
              </h2>
              <Button variant="outline" size="sm" onClick={() => ctrl.setDetailRun(null)}>
                <XSquareIcon weight="fill" className="mr-1.5 h-4 w-4 text-muted-foreground" aria-hidden="true" />
                Close
              </Button>
            </div>

            {detailMetaParts.length > 0 && (
              <p className="mt-1 text-[13px] text-muted-foreground">
                {detailMetaParts.join(" · ")}
              </p>
            )}

            <div className="mt-[22px] flex flex-wrap items-center justify-between gap-3">
              <VerdictBadge
                verdict={normalizeVerdictKey(activeDetailEntry.verdict)}
                label={formatVerdictLabel(
                  normalizeVerdictKey(activeDetailEntry.verdict),
                  activeDetailEntry.verdict,
                )}
                authorColor="good"
              />
              {activeDetailRunMeta && (
                <span className="text-[13px] text-muted-foreground tabular-nums">
                  {activeDetailRunMeta.verifiedClaims} of {activeDetailRunMeta.totalClaims} claims
                  verified · {activeDetailRunMeta.contradictedClaims} contradicted
                </span>
              )}
            </div>

            {activeDetailEntry.reason && (
              <p className="mt-3 text-[13.5px] leading-relaxed text-foreground/90">
                {activeDetailEntry.reason}
              </p>
            )}

            <div className="mt-[17px] divide-y divide-border border-y border-border">
              <div className="flex h-[45px] items-center justify-between gap-4 text-[13.5px]">
                <span className="text-foreground">Ownership</span>
                <LevelMeter
                  level={activeDetailEntry.skills.ownership}
                  size="lg"
                  labelVariant="level"
                />
              </div>
              <div className="flex h-[45px] items-center justify-between gap-4 text-[13.5px]">
                <span className="text-foreground">Understanding</span>
                <LevelMeter
                  level={activeDetailEntry.skills.understanding}
                  size="lg"
                  labelVariant="level"
                />
              </div>
              <div className="flex h-[45px] items-center justify-between gap-4 text-[13.5px]">
                <span className="text-foreground">Design reasoning</span>
                <LevelMeter
                  level={activeDetailEntry.skills.design_reasoning}
                  size="lg"
                  labelVariant="level"
                />
              </div>
              <div className="flex min-h-[45px] items-center justify-between gap-4 py-2 text-[13.5px]">
                <span className="text-foreground">
                  Job fit
                  <span className="mt-0.5 block text-[11.5px] font-normal text-muted-foreground">
                    {formatJobFitCoverage(activeDetailEntry.detail?.job_fit)} — coverage, not a fit score
                  </span>
                </span>
                <LevelMeter
                  level={computeJobFitLevel(activeDetailEntry.detail?.job_fit)}
                  size="lg"
                  labelVariant="level"
                />
              </div>
            </div>

            <div className="mt-[21px] flex items-center justify-between gap-4">
              <span className="text-[12.5px] text-muted-foreground">
                {activeDetailEntry.origin === "ui" ? "Local interviews" : "Sample runs"}
              </span>
              <Button
                onClick={() => {
                  const id = activeDetailEntry.run_id
                  ctrl.setDetailRun(null)
                  navigate(`/report/${encodeURIComponent(id)}`)
                }}
                className="bg-ev-accent text-white hover:bg-ev-accent-hover"
              >
                Open report
                <ArrowRightIcon weight="fill" className="ml-1.5 h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </div>
      )}

      {state.howRankingWorksOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="How ranking works"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) ctrl.setHelpOpen(false)
          }}
        >
          <div className="w-full max-w-[540px] rounded-xl border border-border bg-popover p-6 shadow-2xl">
            <div className="flex items-center justify-between gap-4">
              <h2 className="text-[18px] font-semibold tracking-[-0.2px] text-foreground">
                How ranking works
              </h2>
              <Button variant="outline" size="sm" onClick={() => ctrl.setHelpOpen(false)}>
                <XSquareIcon weight="fill" className="mr-1.5 h-4 w-4 text-muted-foreground" aria-hidden="true" />
                Close
              </Button>
            </div>

            <p className="mt-[14px] text-[13.5px] leading-relaxed text-foreground/90">
              The first difference decides the order. If two runs match on a rule, the next rule
              breaks the tie.
            </p>

            <div className="mt-[14px] divide-y divide-border border-y border-border">
              {RANKING_RULES.map((rule) => (
                <div
                  key={rule.order}
                  className="flex h-[45px] items-center gap-3 text-[13.5px]"
                >
                  <span className="w-[21px] text-muted-foreground tabular-nums">{rule.order}</span>
                  <span className="flex-1 text-foreground">{rule.title}</span>
                  <span className="text-[13px] text-muted-foreground">{rule.detail}</span>
                </div>
              ))}
            </div>

            <p className="mt-[20px] text-[12.5px] text-muted-foreground">
              The ranking uses saved scores. A model does not decide the order.
            </p>
          </div>
        </div>
      )}
    </div>
  )
}
