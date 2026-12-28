import {
  ArrowLeftIcon,
  ArrowRightIcon,
  CheckCircleIcon,
  FolderIcon,
  GitBranchIcon,
  LightbulbIcon,
  PaperPlaneRightIcon,
  PlusSquareIcon,
  SignOutIcon,
  SparkleIcon,
} from "@phosphor-icons/react"
import { useNavigate, useParams } from "react-router-dom"
import { CitationModal } from "../components/CitationModal"
import { EmptyState } from "../components/EmptyState"
import { EvidenceChip } from "../components/EvidenceChip"
import { Button } from "../components/ui/button"
import { useCitationModalController } from "../controllers/useCitationModalController"
import { useInterviewController } from "../controllers/useInterviewController"
import { selectInterviewSavedSummary } from "../lib/interview-summary"
import { formatModeLabel } from "../lib/verdict"

const QUESTION_PLAN = [
  { key: "understanding", label: "Understanding", desc: "How each project works" },
  { key: "ownership", label: "Ownership", desc: "Contributions and commits" },
  { key: "design_reasoning", label: "Design reasoning", desc: "Trade-offs and alternatives" },
  { key: "job_fit", label: "Job fit", desc: "Evidence for role requirements" },
] as const

export function InterviewPage() {
  const { sessionId = "" } = useParams()
  const navigate = useNavigate()
  const ctrl = useInterviewController(sessionId)
  const citation = useCitationModalController("session", sessionId, ctrl.session)
  const { state, session } = ctrl

  if (ctrl.isLoading) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="h-10 w-64 animate-pulse rounded-lg bg-card" />
        <div className="grid min-h-[calc(100vh-11rem)] gap-6 lg:grid-cols-[1fr_296px]">
          <div className="h-[420px] animate-pulse rounded-xl border border-border bg-card" />
          <div className="h-[420px] animate-pulse rounded-xl border border-border bg-card" />
        </div>
      </div>
    )
  }

  if (ctrl.loadError || !session) {
    return (
      <EmptyState
        title="This interview session is not open"
        description={ctrl.loadError || "The session may have expired or been finished."}
        actionLabel="Start a new interview"
        onAction={() => navigate("/new")}
        secondaryLabel="Browse runs"
        onSecondary={() => navigate("/runs")}
      />
    )
  }

  if (state.phase.kind === "finished") {
    const runId = state.phase.result.run_id || session.run_id
    const summary = selectInterviewSavedSummary(session, state.phase.result.report)
    const roleLabel = session.brief?.role?.title || ""
    const candidateLabel = session.candidate || "Candidate"
    const subtitle = roleLabel ? `${candidateLabel} · ${roleLabel}` : candidateLabel

    const metrics = [
      ["Answers graded", summary.answersGraded],
      ["Areas covered", summary.areasCovered],
      ["Projects reviewed", summary.projectsReviewed],
    ] as const

    return (
      <div>
        <header className="flex items-center justify-between gap-4">
          <h1 className="text-[25px] leading-[34px] font-[570] tracking-[-0.8px]">
            Interview
          </h1>
          <Button
            variant="ghost"
            onClick={() => navigate("/runs")}
            className="h-[36px] gap-[8px] px-[6px] text-[14px] text-foreground/75"
          >
            <FolderIcon weight="fill" className="size-[16px]" aria-hidden="true" />
            View all runs
          </Button>
        </header>

        <section
          aria-labelledby="saved-title"
          className="mx-auto mt-[clamp(36px,calc(50svh-268px),135px)] flex w-full max-w-[578px] flex-col items-center text-center"
        >
          <CheckCircleIcon
            weight="fill"
            className="size-[46px] text-ev-good dark:text-[#76d9aa]"
            aria-hidden="true"
          />
          <h2 id="saved-title" className="mt-[18px] text-[25px] leading-[34px] font-[570] tracking-[-0.8px]">
            Interview saved
          </h2>
          <p className="mt-[9px] max-w-full text-[16px] leading-[26px] break-words text-foreground/90">
            {subtitle}
          </p>

          <dl className="mt-[32px] grid w-full grid-cols-3 gap-2 rounded-[14px] bg-card px-2 py-[24px] sm:gap-[15px] sm:px-[22px] dark:bg-[#191919]">
            {metrics.map(([label, count]) => (
              <div key={label} className="flex flex-col-reverse justify-end gap-[5px]">
                <dt className="text-[13px] leading-[21px] text-muted-foreground sm:text-[14px] dark:text-[#b0b0b0]">
                  {label}
                </dt>
                <dd className="text-[25px] leading-[34px] font-[570] tracking-[-0.8px] tabular-nums">
                  {count}
                </dd>
              </div>
            ))}
          </dl>

          {summary.endedEarly && (
            <p className="mt-3 text-[13px] text-muted-foreground">
              Only submitted answers are included in the report.
            </p>
          )}

          <div className="mt-[30px] flex flex-wrap items-center justify-center gap-[12px]">
            <Button
              variant="secondary"
              onClick={() => navigate("/new")}
              className="h-[36px] gap-[8px] rounded-[8px] px-[12px] text-[14px] dark:bg-[#292929] dark:hover:bg-[#393939]"
            >
              <PlusSquareIcon weight="fill" className="size-[16px] text-foreground/80" aria-hidden="true" />
              New interview
            </Button>
            {runId && (
              <Button
                onClick={() => navigate(`/report/${encodeURIComponent(runId)}`)}
                className="h-[38px] gap-[8px] rounded-[8px] bg-ev-accent px-[15px] text-[14px] text-white hover:bg-ev-accent-hover"
              >
                Open report
                <ArrowRightIcon weight="fill" className="size-[16px]" aria-hidden="true" />
              </Button>
            )}
          </div>
        </section>
      </div>
    )
  }

  const busy =
    state.phase.kind === "suggesting" ||
    state.phase.kind === "asking" ||
    state.phase.kind === "recording" ||
    state.phase.kind === "finishing" ||
    state.phase.kind === "discarding"

  const answeredCount = session.turns.length
  const maxQuestions = session.max_questions || 10
  const limitReached = answeredCount >= maxQuestions
  const showLimitCard =
    limitReached &&
    (state.phase.kind === "brief" ||
      state.phase.kind === "finishing" ||
      (state.phase.kind === "question_ready" && !state.questionDraft.trim()))
  const briefProjects = session.brief?.projects ?? []
  const suggestion = session.suggestion
  const roleTitle = session.brief?.role?.title || "Technical interview"

  return (
    <div>
      {/* Header */}
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.5px] text-foreground">
            {session.candidate || "Candidate interview"}
          </h1>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            {roleTitle} · {formatModeLabel(session.mode)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={() => navigate("/runs")}>
            <SignOutIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Leave
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={ctrl.openEndConfirm}
          >
            Finish interview
          </Button>
        </div>
      </header>

      {state.errorMessage && (
        <div className="mb-5 flex items-center justify-between rounded-lg border border-ev-bad/40 bg-ev-bad/10 px-4 py-2.5 text-[13px] text-ev-bad">
          <span>{state.errorMessage}</span>
          <button type="button" onClick={ctrl.dismissError} className="font-medium underline">
            Dismiss
          </button>
        </div>
      )}

      <div className="grid min-h-[calc(100vh-11rem)] gap-6 lg:grid-cols-[1fr_296px]">
        {/* Main interview column */}
        <div className="space-y-5 min-w-0">
          {showLimitCard && (
            <section className="rounded-xl border border-border bg-card p-6 space-y-4">
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-[18px] font-semibold text-foreground">All questions answered</h2>
                <span className="text-[12.5px] text-muted-foreground tabular-nums">
                  {answeredCount} of {maxQuestions} completed
                </span>
              </div>
              <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                The interview has reached its {maxQuestions}-question limit. Finish to compute
                verdicts, save the run bundle, and open the full report.
              </p>
              <div className="pt-1">
                <Button
                  disabled={busy}
                  onClick={() => void ctrl.finish()}
                  className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                >
                  {state.phase.kind === "finishing" ? "Saving report…" : "Finish & open report"}
                  <ArrowRightIcon weight="fill" className="ml-1.5 h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
            </section>
          )}

          {state.phase.kind === "brief" && !limitReached && (
            <section className="rounded-xl border border-border bg-card p-6 space-y-4">
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-[18px] font-semibold text-foreground">Interview brief</h2>
                <span className="text-[12.5px] text-muted-foreground">
                  {answeredCount} of {maxQuestions} completed
                </span>
              </div>
              <p className="text-[13.5px] text-muted-foreground leading-relaxed">
                {session.brief?.summary || "Generate the next evidence-backed question based on the candidate's resume and repositories."}
              </p>
              {briefProjects.length > 0 && (
                <div className="space-y-2 pt-2">
                  <div className="text-[12px] font-medium text-muted-foreground">Projects in scope</div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {briefProjects.map((proj, i) => (
                      <div key={proj.name || i} className="rounded-lg border border-border bg-background p-3">
                        <div className="font-medium text-foreground">{proj.name || "Project"}</div>
                        <div className="mt-0.5 text-[12px] text-muted-foreground">
                          {(proj.claims?.length ?? 0)} claims checked
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              <div className="pt-2">
                <Button
                  disabled={busy}
                  onClick={() => void ctrl.suggest()}
                  className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                >
                  <SparkleIcon weight="fill" className="mr-1.5 h-4 w-4" />
                  Suggest next question
                </Button>
              </div>
            </section>
          )}

          {!showLimitCard && (state.phase.kind === "suggesting" || state.phase.kind === "question_ready" || state.phase.kind === "asking") && (
            <section className="space-y-5">
              <div className="flex items-center justify-between">
                <h2 className="text-[18px] font-semibold text-foreground">Suggested question</h2>
                <span className="text-[12.5px] text-muted-foreground tabular-nums">
                  {Math.min(answeredCount + 1, maxQuestions)} of {maxQuestions}
                </span>
              </div>

              <div className="flex flex-wrap gap-2">
                {suggestion?.area && (
                  <span className="rounded-md bg-ev-selected px-2.5 py-1 text-[12px] font-medium text-ev-lav capitalize">
                    {suggestion.area.replace(/_/g, " ")}
                  </span>
                )}
                {suggestion?.project && (
                  <span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 text-[12px] text-foreground">
                    <GitBranchIcon weight="fill" className="h-3.5 w-3.5 text-muted-foreground" />
                    {suggestion.project}
                  </span>
                )}
              </div>

              <div className="rounded-xl border border-border bg-card p-5 space-y-4">
                <textarea
                  rows={3}
                  disabled={busy}
                  value={state.questionDraft}
                  onChange={(e) => ctrl.setQuestionDraft(e.target.value)}
                  placeholder={
                    state.phase.kind === "suggesting"
                      ? "Generating question…"
                      : "Type or edit your question…"
                  }
                  aria-label="Interview question"
                  className="w-full resize-none bg-transparent text-[18px] font-medium leading-[1.45] text-foreground placeholder:text-muted-foreground focus:outline-none"
                />
                {Array.isArray(suggestion?.evidence) && suggestion.evidence.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {suggestion.evidence.map((ev, i) => (
                      <EvidenceChip key={i} reference={ev} onClick={citation.openCitation} />
                    ))}
                  </div>
                )}
              </div>

              {(suggestion?.reason || suggestion?.why) && (
                <div className="space-y-1.5">
                  <div className="inline-flex items-center gap-2 text-[13.5px] font-semibold text-foreground">
                    <LightbulbIcon weight="fill" className="h-4 w-4 text-ev-lav" aria-hidden="true" />
                    <span>Why this question?</span>
                  </div>
                  <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                    {suggestion.reason || suggestion.why}
                  </p>
                </div>
              )}

              <footer className="flex items-center justify-between border-t border-border pt-4">
                <Button variant="ghost" disabled={busy} onClick={() => void ctrl.suggest()}>
                  <ArrowLeftIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" />
                  Refresh suggestion
                </Button>
                <Button
                  disabled={busy || !state.questionDraft.trim()}
                  onClick={() => void ctrl.ask()}
                  className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                >
                  {state.phase.kind === "asking" ? "Asking…" : "Ask question"}
                  <PaperPlaneRightIcon weight="fill" className="ml-1.5 h-3.5 w-3.5" />
                </Button>
              </footer>
            </section>
          )}

          {(state.phase.kind === "answering" || state.phase.kind === "recording") && (
            <section className="space-y-4">
              <div className="rounded-xl border border-border bg-card p-5">
                <div className="mb-1.5 text-[12px] font-medium text-muted-foreground">Current question</div>
                <p className="text-[16px] font-medium text-foreground">
                  {state.questionDraft || session.question}
                </p>
              </div>

              <div className="rounded-xl border border-border bg-card p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <label htmlFor="answer-input" className="text-[13px] font-medium text-foreground">
                    Candidate answer
                  </label>
                  {state.prefetch.kind === "running" && (
                    <span className="text-[12px] text-ev-lav">Prefetching check…</span>
                  )}
                  {state.prefetch.kind === "completed" && (
                    <span className="text-[12px] text-ev-good">Prefetch ready</span>
                  )}
                  {state.prefetch.kind === "cancelled" && (
                    <span className="text-[12px] text-muted-foreground">Draft updated</span>
                  )}
                </div>
                <textarea
                  id="answer-input"
                  rows={6}
                  disabled={busy}
                  value={state.answerDraft}
                  onChange={(e) => ctrl.setAnswerDraft(e.target.value)}
                  placeholder="Enter or paste the candidate's response…"
                  className="w-full rounded-lg border border-border bg-background p-3 text-[14px] leading-relaxed text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                />
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busy || !state.answerDraft.trim()}
                      onClick={() => void ctrl.runPrefetch()}
                    >
                      Prefetch
                    </Button>
                    {state.prefetch.kind === "running" && (
                      <Button variant="ghost" size="sm" onClick={() => void ctrl.cancelActivePrefetch()}>
                        Cancel prefetch
                      </Button>
                    )}
                  </div>
                  <Button
                    disabled={busy || !state.answerDraft.trim()}
                    onClick={() => void ctrl.record()}
                    className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                  >
                    {state.phase.kind === "recording" ? "Assessing…" : "Submit answer"}
                  </Button>
                </div>
              </div>
            </section>
          )}

          {/* Previous turns summary */}
          {session.turns.length > 0 && (
            <section className="space-y-3 pt-4 border-t border-border">
              <h3 className="text-[14px] font-semibold text-foreground">Recorded turns</h3>
              <div className="space-y-2.5">
                {session.turns.map((turn, i) => (
                  <div key={turn.number || i} className="rounded-xl border border-border bg-card p-4 space-y-2">
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="text-[13.5px] font-medium text-foreground">
                        {turn.number || i + 1}. {turn.question}
                      </span>
                      {turn.level !== null && (
                        <span className="shrink-0 rounded bg-ev-selected px-2 py-0.5 text-[11.5px] font-medium text-ev-lav tabular-nums">
                          L{turn.level}
                        </span>
                      )}
                    </div>
                    {turn.assessment && (
                      <p className="text-[12.5px] text-muted-foreground">{turn.assessment}</p>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>

        {/* Right progress rail */}
        <aside className="flex flex-col gap-6 rounded-xl border border-border bg-card p-5 lg:h-full">
          <div>
            <div className="text-[13.5px] font-medium text-foreground">Interview progress</div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-[28px] font-semibold leading-none text-foreground tabular-nums">
                {answeredCount}
              </span>
              <span className="text-[13px] text-muted-foreground">of {maxQuestions} answered</span>
            </div>
            <div className="mt-3 flex gap-1">
              {Array.from({ length: maxQuestions }).map((_, idx) => (
                <span
                  key={idx}
                  className={`h-1.5 flex-1 rounded-full ${
                    idx < answeredCount ? "bg-ev-violet" : "bg-secondary"
                  }`}
                />
              ))}
            </div>
          </div>

          <div className="space-y-3">
            <div className="text-[13px] font-medium text-foreground">Question plan</div>
            <ul className="space-y-3">
              {QUESTION_PLAN.map((item, idx) => {
                const active = idx === 0 && answeredCount === 0
                return (
                  <li key={item.key} className="flex items-start gap-2.5">
                    <span
                      className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-full border ${
                        active ? "border-ev-violet bg-ev-violet" : "border-border bg-transparent"
                      }`}
                      aria-hidden="true"
                    />
                    <div>
                      <div className={`text-[13px] font-medium ${active ? "text-ev-lav" : "text-foreground"}`}>
                        {item.label}
                      </div>
                      <div className="text-[12px] text-muted-foreground">{item.desc}</div>
                    </div>
                  </li>
                )
              })}
            </ul>
          </div>

          <div className="mt-auto space-y-2.5 border-t border-border pt-4">
            <div className="text-[13px] font-medium text-foreground">Repositories</div>
            {briefProjects.length === 0 ? (
              <p className="text-[12.5px] text-muted-foreground">No repositories added</p>
            ) : (
              <ul className="space-y-2">
                {briefProjects.map((proj, idx) => (
                  <li key={proj.name || idx} className="flex items-center justify-between gap-2 text-[12.5px]">
                    <span className="inline-flex items-center gap-1.5 truncate text-foreground">
                      <GitBranchIcon weight="fill" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                      <span className="truncate">{proj.name}</span>
                    </span>
                    <span className="font-mono text-[11.5px] text-muted-foreground">
                      {String(proj.commit || proj.head || proj.ref || "local").slice(0, 7)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </aside>
      </div>

      {/* End confirmation modal */}
      {state.endConfirmOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Finish interview"
        >
          <div className="w-full max-w-md rounded-xl border border-border bg-popover p-6 shadow-2xl space-y-4">
            <h2 className="text-[17px] font-semibold text-foreground">Finish this interview?</h2>
            <p className="text-[13.5px] text-muted-foreground">
              Evident will finalize verdicts, save the run bundle, and generate the report from the {answeredCount} recorded turn(s).
            </p>
            <div className="flex items-center justify-between pt-2">
              <Button variant="ghost" className="text-ev-bad hover:text-ev-bad" onClick={() => void ctrl.discard()}>
                Discard session
              </Button>
              <div className="flex gap-2">
                <Button variant="outline" onClick={ctrl.closeEndConfirm}>Keep going</Button>
                <Button
                  disabled={busy}
                  onClick={() => void ctrl.finish()}
                  className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                >
                  Finish &amp; save
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      <CitationModal
        open={citation.open}
        request={citation.request}
        showContext={citation.showContext}
        showFullDocument={citation.showFullDocument}
        jobDescriptionContext={citation.jobDescriptionContext}
        evidence={citation.evidence}
        isLoading={citation.isLoading}
        errorMessage={citation.errorMessage}
        onToggleContext={citation.toggleContext}
        onToggleFullDocument={citation.toggleFullDocument}
        onClose={citation.closeCitation}
      />
    </div>
  )
}
