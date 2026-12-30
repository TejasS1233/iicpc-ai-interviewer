import {
  ArrowLeftIcon,
  ArrowRightIcon,
  CameraIcon,
  CheckCircleIcon,
  ClockIcon,
  CopyIcon,
  FolderIcon,
  GitBranchIcon,
  LightbulbIcon,
  LinkSimpleIcon,
  MicrophoneIcon,
  MonitorIcon,
  PaperPlaneRightIcon,
  PlusSquareIcon,
  ShieldCheckIcon,
  SignOutIcon,
  SparkleIcon,
  SpeakerHighIcon,
} from "@phosphor-icons/react"
import { useEffect, useState } from "react"
import { useNavigate, useParams, useSearchParams } from "react-router-dom"
import { CitationModal } from "../components/CitationModal"
import { EmptyState } from "../components/EmptyState"
import { EvidenceChip } from "../components/EvidenceChip"
import { InterviewerNotes } from "../components/InterviewerNotes"
import { VieweeTurns } from "../components/VieweeTurns"
import { Button } from "../components/ui/button"
import { useCitationModalController } from "../controllers/useCitationModalController"
import { useInterviewController } from "../controllers/useInterviewController"
import { useInterviewMedia } from "../controllers/useInterviewMedia"
import { formatClock, formatDuration, remainingQuestions } from "../lib/integrity"
import { roleTitle as interviewRoleTitle } from "../lib/interview-roles"
import { selectInterviewSavedSummary } from "../lib/interview-summary"
import { formatModeLabel } from "../lib/verdict"

const QUESTION_PLAN = [
  { key: "understanding", label: "Understanding", desc: "How each project works" },
  { key: "ownership", label: "Ownership", desc: "Contributions and commits" },
  { key: "design_reasoning", label: "Design reasoning", desc: "Trade-offs and alternatives" },
  { key: "job_fit", label: "Job fit", desc: "Evidence for role requirements" },
] as const

function suggestionText(value: unknown): string {
  return typeof value === "string" ? value.trim() : ""
}

function suggestionIntent(rawReason: string): "Press deeper" | "Move on" {
  const value = rawReason.trim().toLowerCase()
  if (
    value.startsWith("follow-up") ||
    value.startsWith("follow up") ||
    value.startsWith("second follow-up") ||
    value.startsWith("second follow up")
  ) {
    return "Press deeper"
  }
  return "Move on"
}

export function InterviewPage() {
  const { sessionId = "" } = useParams()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [copiedLink, setCopiedLink] = useState(false)
  const ctrl = useInterviewController(sessionId)
  const citation = useCitationModalController("session", sessionId, ctrl.session)
  const { state, session } = ctrl
  const sttStatus = ctrl.sttStatus
  const [speechOn, setSpeechOn] = useState(false)
  const [copiedQuestion, setCopiedQuestion] = useState(false)
  const role = ctrl.role
  const isInterviewer = role === "interviewer"
  const {
    videoRef,
    cameraOn,
    screenOn,
    recording,
    transcribing,
    mediaError,
    speechText,
    audioSummary,
    toggleCamera,
    toggleScreen,
    startSpeech,
    stopSpeech,
    buildSubmitExtra,
    resetTurn,
    clearError,
  } = useInterviewMedia({
    sttConfigured: Boolean(sttStatus?.configured),
    onEvent: ctrl.noteEvent,
    onSpeech: (text) => {
      const current = ctrl.state.answerDraft
      const next = current.trim() ? `${current.trimEnd()} ${text}` : text
      ctrl.setAnswerDraft(next)
    },
    transcribe: ctrl.transcribe,
  })
  const activeQuestionKey = session?.question ?? ""
  useEffect(() => {
    resetTurn()
  }, [activeQuestionKey, resetTurn])
  useEffect(() => {
    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel()
    }
  }, [])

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
    const runId = state.phase.result.run_id || session.run_id || ""
    const isPractice = Boolean(state.phase.result.practice || session.practice)
    const logged = state.phase.result.integrity ?? session.integrity ?? null
    const loggedSummary = (logged?.summary ?? {}) as Record<string, unknown>
    const loggedFlags = (logged?.flags ?? []).filter(
      (flag) => flag.severity === "flag" || flag.severity === "notice",
    )
    const loggedTimeline = (logged?.timeline ?? []).slice(-12)
    const summary = selectInterviewSavedSummary(session, state.phase.result.report)
    const roleLabel = session.brief?.role?.title || ""
    const candidateLabel = session.candidate || "Candidate"
    const subtitle = roleLabel ? `${candidateLabel} · ${roleLabel}` : candidateLabel
    const submittedCount = session.turns.length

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
            {isPractice ? "Practice complete" : isInterviewer ? "Interview saved" : "Interview complete"}
          </h2>
          <p className="mt-[9px] max-w-full text-[16px] leading-[26px] break-words text-foreground/90">
            {subtitle}
          </p>
          {isPractice && (
            <p className="mt-2 text-[13px] text-muted-foreground">
              {isInterviewer
                ? "This practice run is not scored and is not saved to the runs list or the ranking."
                : "This practice run is not saved to the runs list."}
            </p>
          )}

          {isInterviewer ? (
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
          ) : (
            <p className="mt-[26px] text-[14px] text-muted-foreground">
              {submittedCount === 1 ? "1 answer submitted." : `${submittedCount} answers submitted.`}
            </p>
          )}

          {isInterviewer && summary.endedEarly && (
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
            {isInterviewer && runId && (
              <Button
                onClick={() => navigate(`/report/${encodeURIComponent(runId)}`)}
                className="h-[38px] gap-[8px] rounded-[8px] bg-ev-accent px-[15px] text-[14px] text-white hover:bg-ev-accent-hover"
              >
                Open report
                <ArrowRightIcon weight="fill" className="size-[16px]" aria-hidden="true" />
              </Button>
            )}
            {isPractice && (
              <Button
                variant="ghost"
                onClick={() => void ctrl.discard()}
                className="h-[36px] text-[14px] text-ev-bad hover:text-ev-bad"
              >
                Delete practice session
              </Button>
            )}
          </div>

          {!isInterviewer && submittedCount > 0 && (
            <div className="mt-8 w-full text-left">
              <VieweeTurns turns={session.turns} />
            </div>
          )}

          {!isInterviewer && logged && (
            <p className="mt-6 w-full text-[12.5px] leading-relaxed text-muted-foreground">
              Timing and integrity signals for this session were logged for the interviewer. They do not
              affect your answers on their own.
            </p>
          )}

          {isInterviewer && logged && (
            <details className="mt-8 w-full rounded-xl border border-border bg-card p-5 text-left">
              <summary className="flex cursor-pointer flex-wrap items-center gap-2 text-[13.5px] font-semibold text-foreground">
                <ShieldCheckIcon weight="fill" className="h-4 w-4 text-ev-lav" aria-hidden="true" />
                What was logged
                <span className="ml-auto text-[11.5px] font-normal text-muted-foreground">
                  Session logging details
                </span>
              </summary>
              <p className="mt-3 text-[12.5px] leading-relaxed text-muted-foreground">
                Flags: {String(loggedSummary.flagged ?? 0)} · notices: {String(loggedSummary.notices ?? 0)} ·
                tab switches: {String(loggedSummary.tab_switches ?? 0)} · paste events:{" "}
                {String(loggedSummary.paste_events ?? 0)}
              </p>
              {loggedFlags.length > 0 && (
                <ul className="mt-3 space-y-1.5 text-[12.5px] text-foreground/90">
                  {loggedFlags.map((flag) => (
                    <li key={flag.id} className="flex flex-wrap items-baseline gap-2">
                      <span className="rounded bg-secondary px-1.5 py-0.5 text-[11px] uppercase tracking-wide text-muted-foreground">
                        {flag.severity}
                      </span>
                      <span>{flag.title}</span>
                      {flag.time && <span className="text-muted-foreground">{flag.time.slice(11, 19)}</span>}
                    </li>
                  ))}
                </ul>
              )}
              {loggedTimeline.length > 0 && (
                <div className="mt-3 max-h-44 overflow-y-auto rounded-lg border border-border bg-background p-3">
                  <ul className="space-y-1 text-[12px] text-muted-foreground">
                    {loggedTimeline.map((row, index) => (
                      <li key={`${row.at}-${row.type}-${index}`} className="flex gap-2">
                        <span className="font-mono tabular-nums">{row.at.slice(11, 19)}</span>
                        <span className="text-foreground/90">{row.label}</span>
                        {row.detail && <span>{row.detail}</span>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </details>
          )}
        </section>
      </div>
    )
  }

  const isCopilot = session.mode === "copilot"
  const canFinish = !isCopilot || isInterviewer
  const personRoleLabel = interviewRoleTitle(role, session.mode)
  const switchRole = (next: "interviewer" | "viewee") => {
    const nextParams = new URLSearchParams(searchParams)
    nextParams.set("role", next)
    setSearchParams(nextParams, { replace: true })
  }
  const token = ctrl.token
  const displayedQuestion = session.question || state.questionDraft
  const suggestion = session.suggestion
  const bridge = suggestionText(suggestion?.bridge)
  const closing = suggestionText(suggestion?.closing)
  const clarification = suggestionText(ctrl.clarificationText)
  const clarifying = Boolean(ctrl.clarifying)
  const showClosing = Boolean(closing) && !session.question
  const intent = suggestionIntent(suggestion?.reason || suggestion?.why || "")
  const copyVieweeLink = async () => {
    const link = `${window.location.origin}${window.location.pathname}#/interview/${encodeURIComponent(sessionId)}?role=viewee${token ? `&token=${encodeURIComponent(token)}` : ""}`
    try {
      await navigator.clipboard.writeText(link)
      setCopiedLink(true)
      window.setTimeout(() => setCopiedLink(false), 2000)
    } catch {
      // Clipboard can be unavailable; the URL is still in the address bar.
    }
  }
  const copyQuestion = async () => {
    if (!displayedQuestion) return
    try {
      await navigator.clipboard.writeText(displayedQuestion)
      setCopiedQuestion(true)
      window.setTimeout(() => setCopiedQuestion(false), 2000)
    } catch {
      // Clipboard can be unavailable.
    }
  }
  const readQuestionAloud = () => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return
    if (!displayedQuestion) return
    if (speechOn) {
      window.speechSynthesis.cancel()
      setSpeechOn(false)
      return
    }
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(displayedQuestion)
    utterance.onend = () => setSpeechOn(false)
    utterance.onerror = () => setSpeechOn(false)
    window.speechSynthesis.speak(utterance)
    setSpeechOn(true)
  }
  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen()
      } else {
        await document.documentElement.requestFullscreen()
      }
    } catch {
      // Fullscreen can be blocked by the browser.
    }
  }

  const busy =
    state.phase.kind === "suggesting" ||
    state.phase.kind === "asking" ||
    state.phase.kind === "recording" ||
    state.phase.kind === "finishing" ||
    state.phase.kind === "discarding"
  const canClarify = !busy && !clarifying

  const answeredCount = session.turns.length
  const maxQuestions = session.max_questions || 10
  const limitReached = answeredCount >= maxQuestions
  const showLimitCard =
    limitReached &&
    (state.phase.kind === "brief" ||
      state.phase.kind === "finishing" ||
      (state.phase.kind === "question_ready" && !state.questionDraft.trim()))
  const briefProjects = session.brief?.projects ?? []
  const roleTitle = session.brief?.role?.title || "Technical interview"
  const timer = ctrl.timerView
  const settings = ctrl.settings
  const canPause = Boolean(settings?.allow_pause)
  const canExtend = Boolean(settings?.allow_extend)
  const needsConsent = !isInterviewer && !ctrl.consentAck
  const questionRemaining = timer?.questionRemaining ?? null
  const totalRemaining = timer?.totalRemaining ?? null
  const warnList = timer?.warn_seconds ?? [60, 10]
  const shortWarn = warnList.length > 1 ? warnList[1] : 10
  const longWarn = warnList[0] ?? 60
  const questionWarning =
    questionRemaining === null || timer?.paused
      ? ""
      : questionRemaining <= shortWarn
        ? `Only ${Math.ceil(questionRemaining)} s left on this question. Submit before the timer ends.`
        : questionRemaining <= longWarn
          ? `One minute left on this question.`
          : ""
  const questionsLeft = remainingQuestions(maxQuestions, answeredCount)
  const lastTurn = session.turns.length > 0 ? session.turns[session.turns.length - 1] : null

  return (
    <div>
      {/* Header */}
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.5px] text-foreground">
            {session.candidate || "Candidate interview"}
          </h1>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            {roleTitle} · {formatModeLabel(session.mode)} · {personRoleLabel}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isCopilot && isInterviewer && (
            <div
              className="flex items-center rounded-lg border border-border bg-card p-0.5"
              role="group"
              aria-label="Interview role"
            >
              {(["interviewer", "viewee"] as const).map((option) => (
                <button
                  key={option}
                  type="button"
                  aria-pressed={role === option}
                  onClick={() => switchRole(option)}
                  className={`h-8 rounded-md px-3 text-[13px] font-medium transition-colors ${
                    role === option
                      ? "bg-ev-selected text-ev-lav"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {option === "interviewer" ? "Interviewer" : "Viewee"}
                </button>
              ))}
            </div>
          )}
          {isCopilot && isInterviewer && (
            <Button variant="outline" size="sm" onClick={() => void copyVieweeLink()}>
              <LinkSimpleIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {copiedLink ? "Link copied" : "Copy viewee link"}
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={() => navigate("/runs")}>
            <SignOutIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Leave
          </Button>
          {canFinish && (
            <Button
              variant="outline"
              size="sm"
              disabled={busy}
              onClick={ctrl.openEndConfirm}
            >
              Finish interview
            </Button>
          )}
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

      {ctrl.notice && (
        <div className="mb-5 flex items-center justify-between gap-3 rounded-lg border border-ev-warn/40 bg-ev-warn/10 px-4 py-2.5 text-[13px] text-foreground">
          <span>{ctrl.notice}</span>
          <button type="button" onClick={ctrl.dismissNotice} className="font-medium underline">
            Dismiss
          </button>
        </div>
      )}

      {needsConsent && (
        <section className="mb-6 rounded-xl border border-border bg-card p-6 space-y-3">
          <h2 className="text-[18px] font-semibold text-foreground">Before you start</h2>
          <p className="text-[13.5px] leading-relaxed text-muted-foreground">
            This page logs timing and simple signals for the interviewer. Everything stays on this
            machine. The interviewer sees: time per question, draft history, tab switches and time
            away, fullscreen exits, paste and copy events, typing speed and idle time, plus camera,
            microphone or speech-to-text data when those options are on.
          </p>
          <p className="text-[13.5px] leading-relaxed text-foreground/90">
            Type your answer in your own words. Do not paste long text. A browser cannot see other
            apps, so these signals are hints only and never fail you on their own.
          </p>
          <div className="pt-1">
            <Button
              onClick={ctrl.giveConsent}
              className="bg-ev-accent text-white hover:bg-ev-accent-hover"
            >
              I understand
            </Button>
          </div>
        </section>
      )}

      {!isInterviewer && !needsConsent && questionWarning && (
        <div className="mb-5 flex items-center justify-between gap-3 rounded-lg border border-ev-warn/40 bg-ev-warn/10 px-4 py-2.5 text-[13px] text-foreground">
          <span>{questionWarning}</span>
          <span className="tabular-nums">{formatClock(questionRemaining ?? undefined)}</span>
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
                {isInterviewer
                  ? `The interview has reached its ${maxQuestions}-question limit. Finish to compute verdicts, save the run bundle, and open the full report.`
                  : isCopilot
                    ? "The interview has reached its question limit. Wait for the interviewer to finish and save the interview."
                    : "You have answered every question in this interview. Finish to submit your answers."}
              </p>
              {canFinish && (
                <div className="pt-1">
                  <Button
                    disabled={busy}
                    onClick={() => void ctrl.finish()}
                    className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                  >
                    {isInterviewer
                      ? state.phase.kind === "finishing"
                        ? "Saving report…"
                        : "Finish & open report"
                      : state.phase.kind === "finishing"
                        ? "Saving…"
                        : "Finish interview"}
                    {isInterviewer && (
                      <ArrowRightIcon weight="fill" className="ml-1.5 h-4 w-4" aria-hidden="true" />
                    )}
                  </Button>
                </div>
              )}
            </section>
          )}

          {isInterviewer && state.phase.kind === "brief" && !limitReached && (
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
              <div className="rounded-lg border border-border bg-background px-3 py-2 text-[12.5px] text-muted-foreground">
                Interview plan: {formatDuration(settings?.question_limit_seconds)} per question limit ·
                {formatDuration(settings?.total_limit_seconds)} total · extra time {settings?.extra_time_percent ?? 0}%
                {settings?.allow_pause ? " · pause allowed" : ""}
                {settings?.practice ? " · practice run (no score)" : ""}
              </div>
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

          {!isInterviewer && isCopilot && state.phase.kind === "brief" && !limitReached && (
            <section className="rounded-xl border border-border bg-card p-6 space-y-4">
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-[18px] font-semibold text-foreground">Waiting for the interviewer</h2>
                <span className="text-[12.5px] text-muted-foreground tabular-nums">
                  {answeredCount} of {maxQuestions} answered
                </span>
              </div>
              <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                The interviewer has not asked a question yet. This page checks for the next question automatically.
              </p>
              <div className="pt-1">
                <Button variant="outline" size="sm" disabled={busy} onClick={ctrl.refresh}>
                  Refresh
                </Button>
              </div>
            </section>
          )}

          {!isInterviewer &&
            !isCopilot &&
            !limitReached &&
            (state.phase.kind === "brief" ||
              state.phase.kind === "suggesting" ||
              state.phase.kind === "question_ready" ||
              state.phase.kind === "asking" ||
              state.phase.kind === "finishing") && (
              <section className="rounded-xl border border-border bg-card p-6 space-y-4">
                {state.phase.kind === "finishing" ? (
                  <>
                    <h2 className="text-[18px] font-semibold text-foreground">Saving your interview</h2>
                    <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                      Hang tight while your answers are saved.
                    </p>
                  </>
                ) : showClosing ? (
                  <>
                    <h2 className="text-[18px] font-semibold text-foreground">
                      That&apos;s all the questions
                    </h2>
                    <p className="rounded-lg border-l-2 border-ev-violet/60 bg-ev-selected/40 px-3 py-2.5 text-[15px] leading-relaxed text-foreground/90">
                      {closing}
                    </p>
                    <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                      You can finish now. Your answers have been saved.
                    </p>
                    <div className="flex flex-wrap gap-2 pt-1">
                      {canFinish && (
                        <Button
                          disabled={busy}
                          onClick={() => void ctrl.finish()}
                          className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                        >
                          Finish interview
                        </Button>
                      )}
                      <Button variant="outline" size="sm" disabled={busy} onClick={() => void ctrl.suggest()}>
                        Try next question
                      </Button>
                    </div>
                  </>
                ) : state.errorMessage ? (
                  <>
                    <h2 className="text-[18px] font-semibold text-foreground">Interview pause</h2>
                    <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                      {state.errorMessage}
                    </p>
                    <div className="flex flex-wrap gap-2 pt-1">
                      <Button variant="outline" size="sm" disabled={busy} onClick={() => void ctrl.suggest()}>
                        Try next question
                      </Button>
                      {canFinish && (
                        <Button
                          disabled={busy}
                          onClick={() => void ctrl.finish()}
                          className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                        >
                          Finish interview
                        </Button>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    <h2 className="text-[18px] font-semibold text-foreground">
                      Preparing your next question
                    </h2>
                    <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                      Your next question will appear here automatically. You can keep this page open.
                    </p>
                  </>
                )}
              </section>
            )}

          {isInterviewer &&
            !showLimitCard &&
            (state.phase.kind === "suggesting" ||
              state.phase.kind === "question_ready" ||
              state.phase.kind === "asking") && (
            <section className="space-y-5">
              <div className="flex items-center justify-between">
                <h2 className="text-[18px] font-semibold text-foreground">Suggested question</h2>
                <span className="text-[12.5px] text-muted-foreground tabular-nums">
                  {Math.min(answeredCount + 1, maxQuestions)} of {maxQuestions}
                </span>
              </div>

              <div className="flex flex-wrap gap-2">
                {(suggestion || state.questionDraft) && (
                  <span
                    className={`rounded-md px-2.5 py-1 text-[12px] font-medium ${
                      intent === "Press deeper"
                        ? "bg-ev-selected text-ev-lav"
                        : "border border-border bg-card text-muted-foreground"
                    }`}
                  >
                    {intent}
                  </span>
                )}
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

              {bridge && (
                <div className="rounded-lg border-l-2 border-ev-violet/60 bg-ev-selected/40 px-3 py-2 text-[12.5px] leading-relaxed text-foreground/90">
                  <span className="font-medium text-ev-lav">
                    Interviewer transition (shown to the candidate):
                  </span>{" "}
                  {bridge}
                </div>
              )}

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

              <p className="text-[12px] leading-relaxed text-muted-foreground">
                Edit the question to press deeper on a specific answer. Use “Move on / different
                question” for a fresh angle.
              </p>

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

              <footer className="flex items-center justify-between gap-2 border-t border-border pt-4">
                <Button variant="ghost" disabled={busy} onClick={() => void ctrl.suggest()}>
                  <ArrowLeftIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" />
                  Move on / different question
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

          {!isInterviewer && !needsConsent && (state.phase.kind === "answering" || state.phase.kind === "recording") && (
            <section className="space-y-4">
              <div className="rounded-xl border border-border bg-card p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] font-medium text-muted-foreground">
                  <span>Current question · {answeredCount + 1} of {maxQuestions} · {questionsLeft} left</span>
                  {questionRemaining !== null && (
                    <span className="inline-flex items-center gap-1 tabular-nums">
                      <ClockIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                      {timer?.paused ? "Timer paused" : `Time left ${formatClock(questionRemaining)} / ${formatClock(timer?.question_limit_seconds ?? undefined)}`}
                    </span>
                  )}
                </div>
                {totalRemaining !== null && (
                  <div className="text-[11.5px] text-muted-foreground tabular-nums">
                    Total time left {formatClock(totalRemaining)}
                  </div>
                )}
                {bridge && (
                  <p className="rounded-lg border-l-2 border-ev-violet/60 bg-ev-selected/40 px-3 py-1.5 text-[12.5px] leading-relaxed text-foreground/85">
                    <span className="font-medium text-ev-lav">Interviewer:</span> {bridge}
                  </p>
                )}
                <p className="text-[16px] font-medium text-foreground">
                  {displayedQuestion}
                </p>
                {clarification && (
                  <div
                    role="status"
                    aria-label="Clarification"
                    className="rounded-lg border border-ev-lav/40 bg-ev-selected/50 px-3 py-2.5 text-[13px] leading-relaxed text-foreground/90"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <p className="whitespace-pre-wrap">{clarification}</p>
                      <button
                        type="button"
                        onClick={ctrl.clearClarification}
                        className="shrink-0 text-[12px] font-medium text-ev-lav underline"
                      >
                        Dismiss
                      </button>
                    </div>
                  </div>
                )}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Button variant="outline" size="sm" onClick={() => void copyQuestion()}>
                    <CopyIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                    {copiedQuestion ? "Question copied" : "Copy question"}
                  </Button>
                  {typeof window !== "undefined" && "speechSynthesis" in window && (
                    <Button variant="outline" size="sm" onClick={readQuestionAloud}>
                      <SpeakerHighIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                      {speechOn ? "Stop reading" : "Read aloud"}
                    </Button>
                  )}
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!canClarify}
                    onClick={() => void ctrl.clarify("rephrase")}
                  >
                    <LightbulbIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                    Need a hint
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!canClarify}
                    onClick={() => void ctrl.clarify("dont_know")}
                  >
                    I don&apos;t know
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => void toggleFullscreen()}>
                    {document.fullscreenElement ? "Exit fullscreen" : "Enter fullscreen"}
                  </Button>
                  {settings?.allow_break && (
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={busy || timer?.paused || !timer?.allow_break}
                      onClick={ctrl.takeBreak}
                    >
                      {timer?.breaks_used ? "Break used" : "Take a short break"}
                    </Button>
                  )}
                  {clarifying && (
                    <span className="text-[12px] text-ev-lav" role="status">
                      One moment…
                    </span>
                  )}
                </div>
                <p className="text-[11.5px] leading-relaxed text-muted-foreground">
                  Need a hint or don&apos;t know? That&apos;s okay — neither counts as a wrong answer
                  or submits your turn.
                </p>
              </div>

              <div className="rounded-xl border border-border bg-card p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <label htmlFor="answer-input" className="text-[13px] font-medium text-foreground">
                    Your answer
                  </label>
                  {state.prefetch.kind === "running" && (
                    <span className="text-[12px] text-ev-lav">Checking your draft…</span>
                  )}
                  {state.prefetch.kind === "completed" && (
                    <span className="text-[12px] text-ev-good">Draft checked</span>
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
                  onKeyDown={(e) => ctrl.answerKeyDown(e.key)}
                  onPaste={(e) => ctrl.answerPaste(e.clipboardData.getData("text"))}
                  onCopy={ctrl.answerCopy}
                  placeholder="Type your answer in your own words…"
                  className="w-full rounded-lg border border-border bg-background p-3 text-[14px] leading-relaxed text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                />
                <p className="text-[12px] text-muted-foreground">
                  Type your answer. Do not paste long text. Your draft is saved on this device.
                </p>
                {(settings?.camera || settings?.stt) && (
                  <div className="rounded-lg border border-border bg-background p-3 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      {settings?.camera && (
                        <>
                          <Button variant="outline" size="sm" disabled={busy} onClick={() => void toggleCamera()}>
                            <CameraIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                            {cameraOn ? "Camera off" : "Camera on"}
                          </Button>
                          <Button variant="outline" size="sm" disabled={busy} onClick={() => void toggleScreen()}>
                            <MonitorIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                            {screenOn ? "Stop screen share" : "Share screen"}
                          </Button>
                        </>
                      )}
                      {settings?.stt && (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busy || transcribing}
                          onClick={() => (recording ? stopSpeech() : void startSpeech())}
                        >
                          <MicrophoneIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                          {recording ? "Stop voice" : transcribing ? "Transcribing…" : "Record voice"}
                        </Button>
                      )}
                    </div>
                    {settings?.camera && (
                      <video
                        ref={videoRef}
                        muted
                        playsInline
                        className={`${cameraOn ? "block" : "hidden"} h-28 w-auto rounded-lg border border-border`}
                      />
                    )}
                    {settings?.stt && !sttStatus?.configured && (
                      <p className="text-[11.5px] text-muted-foreground">
                        {sttStatus?.hint || "Local speech-to-text is not set up. The recording saves mic level only."}
                      </p>
                    )}
                    {audioSummary && <p className="text-[11.5px] text-muted-foreground">{audioSummary}</p>}
                    {speechText && (
                      <p className="text-[12px] text-foreground/90">Speech text: {speechText}</p>
                    )}
                    {mediaError && (
                      <p className="text-[12px] text-ev-bad">
                        {mediaError}{" "}
                        <button type="button" className="underline" onClick={clearError}>
                          Dismiss
                        </button>
                      </p>
                    )}
                  </div>
                )}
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
                    disabled={busy}
                    onClick={() => {
                      const extra = buildSubmitExtra()
                      resetTurn()
                      void ctrl.record(extra)
                    }}
                    className="bg-ev-accent text-white hover:bg-ev-accent-hover"
                  >
                    {state.phase.kind === "recording" ? "Submitting…" : "Submit answer"}
                  </Button>
                </div>
              </div>
            </section>
          )}

          {!isInterviewer && session.turns.length > 0 && (
            <div className="border-t border-border pt-4">
              <VieweeTurns turns={session.turns} />
            </div>
          )}

          {isInterviewer && (state.phase.kind === "answering" || state.phase.kind === "recording") && (
            <section className="space-y-4">
              <div className="rounded-xl border border-border bg-card p-5">
                <div className="mb-1.5 text-[12px] font-medium text-muted-foreground">Asked question</div>
                <p className="text-[16px] font-medium text-foreground">
                  {displayedQuestion}
                </p>
                {bridge && (
                  <p className="mt-3 rounded-lg border-l-2 border-ev-violet/60 bg-ev-selected/40 px-3 py-1.5 text-[12.5px] leading-relaxed text-foreground/85">
                    <span className="font-medium text-ev-lav">Interviewer transition:</span> {bridge}
                  </p>
                )}
              </div>
              <div className="rounded-xl border border-dashed border-border bg-card p-5 space-y-3">
                <h2 className="text-[17px] font-semibold text-foreground">Waiting for the viewee answer</h2>
                <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                  Share the viewee link or switch role to Viewee to answer. This page checks for the answer
                  automatically.
                </p>
                {lastTurn && (
                  <div className="rounded-lg border border-border bg-background p-3 space-y-1.5">
                    <div className="text-[12px] font-medium text-muted-foreground">
                      Previous answer · Turn {lastTurn.number} (context)
                    </div>
                    <p className="line-clamp-3 whitespace-pre-wrap text-[13px] leading-relaxed text-foreground/90">
                      {lastTurn.answer?.trim() || "No answer submitted."}
                    </p>
                    {lastTurn.assessment && (
                      <p className="text-[12px] leading-relaxed text-muted-foreground">
                        {lastTurn.assessment}
                      </p>
                    )}
                    {lastTurn.level !== null && lastTurn.level !== undefined && (
                      <span className="inline-block rounded bg-ev-selected px-2 py-0.5 text-[11.5px] font-medium text-ev-lav tabular-nums">
                        L{lastTurn.level}
                      </span>
                    )}
                  </div>
                )}
                <Button variant="outline" size="sm" disabled={busy} onClick={ctrl.refresh}>
                  Refresh
                </Button>
              </div>
            </section>
          )}

          {isInterviewer && (
            <InterviewerNotes sessionId={sessionId} refreshKey={session.turns.length} />
          )}

          {/* Recorded turns summary — interviewer only (internal scoring detail) */}
          {isInterviewer && session.turns.length > 0 && (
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

          {isInterviewer && (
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
          )}

          <div className="space-y-2 border-t border-border pt-4">
            <div className="inline-flex items-center gap-1.5 text-[13px] font-medium text-foreground">
              <ClockIcon weight="fill" className="h-3.5 w-3.5 text-ev-lav" aria-hidden="true" />
              Timer
            </div>
            {isInterviewer ? (
              <>
                <div className="text-[12.5px] text-muted-foreground tabular-nums">
                  Elapsed {formatClock(timer?.elapsed)} · total left {formatClock(totalRemaining ?? undefined)}
                </div>
                {timer?.paused && <div className="text-[12px] text-ev-warn">Timer paused</div>}
                {canPause && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {timer?.paused ? (
                      <Button variant="outline" size="sm" onClick={ctrl.resumeTimer}>
                        Resume timer
                      </Button>
                    ) : (
                      <Button variant="outline" size="sm" onClick={ctrl.pauseTimer}>
                        Pause timer
                      </Button>
                    )}
                  </div>
                )}
                {canExtend && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button variant="outline" size="sm" onClick={() => ctrl.extendTimer(60)}>
                      +1 min
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => ctrl.extendTimer(300)}>
                      +5 min
                    </Button>
                  </div>
                )}
                {Boolean(timer?.extended_seconds) && (
                  <div className="text-[11.5px] text-muted-foreground">
                    Added time: {formatDuration(timer?.extended_seconds)}
                  </div>
                )}
              </>
            ) : (
              <>
                <div className="text-[12.5px] text-muted-foreground tabular-nums">
                  {timer?.paused
                    ? "Timer paused"
                    : `Question time left ${formatClock(questionRemaining ?? undefined)}`}
                </div>
                {totalRemaining !== null && (
                  <div className="text-[12.5px] text-muted-foreground tabular-nums">
                    Total time left {formatClock(totalRemaining)}
                  </div>
                )}
              </>
            )}
          </div>

          {isInterviewer && (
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
          )}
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
              {isInterviewer
                ? `Evident will finalize verdicts, save the run bundle, and generate the report from the ${answeredCount} recorded turn(s).`
                : `This submits your ${answeredCount} recorded answer(s) for review. You won't be able to change them after finishing.`}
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
                  {isInterviewer ? "Finish & save" : "Finish interview"}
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
