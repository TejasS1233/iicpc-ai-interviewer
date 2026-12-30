// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { InterviewPage } from "../pages/InterviewPage"
import type { useInterviewController } from "../controllers/useInterviewController"
import type {
  FinishSessionResponse,
  IntegrityDto,
  InterviewSettingsDto,
  SessionDetailResponse,
  TimerStateDto,
  TurnDto,
} from "../types/api"
import type { InterviewMachineState, InterviewPhase } from "../types/machines"

type Controller = ReturnType<typeof useInterviewController>

type NotesFixture = {
  readonly text: string
  readonly evidenceCount: number
}

type NotesHarness = {
  notes: {
    verified: NotesFixture[]
    contradicted: NotesFixture[]
    unclear: NotesFixture[]
  } | null
  loading: boolean
  failed: boolean
}

interface Harness {
  controller: Controller
  notes: NotesHarness
}

const harness = vi.hoisted<Harness>(() => ({
  controller: null as unknown as Controller,
  notes: { notes: null, loading: false, failed: false },
}))

vi.mock("../controllers/useInterviewController", () => ({
  useInterviewController: () => harness.controller,
}))

vi.mock("../controllers/useInterviewMedia", () => ({
  useInterviewMedia: () => ({
    videoRef: { current: null },
    cameraOn: false,
    screenOn: false,
    recording: false,
    transcribing: false,
    mediaError: null,
    speechText: "",
    audioSummary: "",
    toggleCamera: vi.fn(),
    toggleScreen: vi.fn(),
    startSpeech: vi.fn(),
    stopSpeech: vi.fn(),
    buildSubmitExtra: () => ({}),
    resetTurn: vi.fn(),
    clearError: vi.fn(),
  }),
}))

vi.mock("../controllers/useCitationModalController", () => ({
  useCitationModalController: () => ({
    open: false,
    request: null,
    showContext: true,
    showFullDocument: false,
    jobDescriptionContext: null,
    evidence: null,
    isLoading: false,
    errorMessage: null,
    openCitation: vi.fn(),
    closeCitation: vi.fn(),
    toggleContext: vi.fn(),
    toggleFullDocument: vi.fn(),
  }),
}))

vi.mock("../controllers/useInterviewerNotesController", () => ({
  useInterviewerNotesController: () => harness.notes,
}))

const SECRET_ASSESSMENT = "SECRET_ASSESSMENT_INTERNAL"
const SECRET_BRIEF = "SECRET_BRIEF_SUMMARY"
const SECRET_REASON = "SECRET_REASON_INTERNAL"
const SECRET_EVIDENCE = "SECRET_EVIDENCE_QUOTE"
const SECRET_HINT = "SECRET_HINT_INTERNAL"
const SECRET_FOLLOW_UP = "SECRET_FOLLOW_UP_INTERNAL"
const SECRET_FLAG = "SECRET_FLAG_TITLE"
const SECRET_TIMELINE = "SECRET_TIMELINE_LABEL"

const baseSettings: InterviewSettingsDto = {
  question_limit_seconds: 300,
  total_limit_seconds: 900,
  warn_seconds: [60, 10],
  allow_pause: true,
  allow_extend: true,
  allow_break: false,
  camera: false,
  stt: false,
  extra_time_percent: 10,
  practice: false,
}

const baseTimerState: TimerStateDto = {
  now: "2026-12-29T10:00:00+05:30",
  paused: false,
  breaks_used: 0,
  allow_break: false,
  paused_seconds: 0,
  extended_seconds: 0,
  elapsed_seconds: 45,
  total_limit_seconds: 900,
  total_remaining_seconds: 855,
  question_limit_seconds: 300,
  question_remaining_seconds: 240,
  question_elapsed_seconds: 45,
  warn_seconds: [60, 10],
}

const baseTimerView: Controller["timerView"] = {
  ...baseTimerState,
  questionRemaining: 240,
  totalRemaining: 855,
  elapsed: 45,
}

const sampleTurn: TurnDto = {
  number: 1,
  question: "Explain the cache write path.",
  answer: "I used a write-through cache with a small LRU.",
  assessment: SECRET_ASSESSMENT,
  follow_up: SECRET_FOLLOW_UP,
  evidence: [{ kind: "resume", quote: SECRET_EVIDENCE }],
  level: 2,
  area: "ownership",
  project: "ledger-api",
  seconds: 42,
}

const finishedIntegrity: IntegrityDto = {
  summary: { flagged: 1, notices: 2, tab_switches: 3, paste_events: 4 },
  flags: [
    {
      id: "flag-1",
      kind: "tab_switch",
      severity: "flag",
      title: SECRET_FLAG,
      detail: "detail",
      threshold: 1,
      observed: 2,
      time: "2026-12-29T10:00:00+05:30",
    },
  ],
  timeline: [
    {
      at: "2026-12-29T10:00:00+05:30",
      type: "event",
      label: SECRET_TIMELINE,
      detail: "detail",
    },
  ],
}

const finishedResult: FinishSessionResponse = {
  run_id: "run-1",
  status: "finished",
  report: {},
  notes: {},
  integrity: finishedIntegrity,
}

function makeSession(overrides: Partial<SessionDetailResponse> = {}): SessionDetailResponse {
  return {
    id: "sess-1",
    created: "2026-12-29T10:00:00+05:30",
    status: "active",
    mode: "copilot",
    candidate: "Mira Patel",
    turns: [],
    question: null,
    suggestion: null,
    run_id: null,
    inputs: {},
    max_questions: 10,
    start_seconds: 1,
    consent: true,
    brief: {
      candidate: "Mira Patel",
      summary: SECRET_BRIEF,
      role: { title: "Backend Engineer" },
      projects: [
        { name: "ledger-api", commit: "abc1234", claims: [{ claim: "Built a cache" }] },
      ],
    },
    settings: baseSettings,
    ...overrides,
  }
}

interface ControllerOptions {
  readonly role?: "interviewer" | "viewee"
  readonly phase?: InterviewPhase
  readonly questionDraft?: string
  readonly answerDraft?: string
  readonly session?: SessionDetailResponse
  readonly timerView?: Controller["timerView"]
  readonly settings?: InterviewSettingsDto | null
  readonly clarificationText?: string | null
  readonly clarifying?: boolean
  readonly errorMessage?: string | null
  readonly endConfirmOpen?: boolean
}

function makeController(options: ControllerOptions = {}): Controller {
  const session = options.session ?? makeSession()
  const phase = options.phase ?? { kind: "brief" }
  const state: InterviewMachineState = {
    sessionId: session.id,
    activeSessionId: session.id,
    phase,
    questionDraft: options.questionDraft ?? "",
    answerDraft: options.answerDraft ?? "",
    answerRevision: 0,
    prefetch: { kind: "idle" },
    endConfirmOpen: options.endConfirmOpen ?? false,
    errorMessage: options.errorMessage ?? null,
    nextTransitionId: 3,
  }
  return {
    state,
    session,
    role: options.role ?? (session.mode === "ai_only" ? "viewee" : "interviewer"),
    token: "tok-1",
    sttStatus: null,
    settings: options.settings !== undefined ? options.settings : (session.settings ?? null),
    practice: false,
    timerView: options.timerView !== undefined ? options.timerView : baseTimerView,
    notice: null,
    dismissNotice: vi.fn(),
    consentAck: true,
    giveConsent: vi.fn(),
    isLoading: false,
    loadError: null,
    retryLoad: vi.fn(),
    refresh: vi.fn(),
    suggest: vi.fn(() => Promise.resolve()),
    ask: vi.fn(() => Promise.resolve()),
    clarify: vi.fn(() => Promise.resolve()),
    clarifying: options.clarifying ?? false,
    clarificationText: options.clarificationText ?? null,
    clearClarification: vi.fn(),
    record: vi.fn(() => Promise.resolve()),
    runPrefetch: vi.fn(() => Promise.resolve()),
    cancelActivePrefetch: vi.fn(() => Promise.resolve()),
    finish: vi.fn(() => Promise.resolve()),
    discard: vi.fn(() => Promise.resolve()),
    setQuestionDraft: vi.fn(),
    setAnswerDraft: vi.fn(),
    answerKeyDown: vi.fn(),
    answerPaste: vi.fn(),
    answerCopy: vi.fn(),
    noteEvent: vi.fn(),
    pauseTimer: vi.fn(),
    resumeTimer: vi.fn(),
    extendTimer: vi.fn(),
    takeBreak: vi.fn(),
    transcribe: vi.fn(() =>
      Promise.resolve({ available: false, configured: false, text: "", error: "", method: "" }),
    ),
    openEndConfirm: vi.fn(),
    closeEndConfirm: vi.fn(),
    dismissError: vi.fn(),
  }
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/interview/sess-1"]}>
      <Routes>
        <Route path="/interview/:sessionId" element={<InterviewPage />} />
      </Routes>
    </MemoryRouter>,
  )
}

function pageText(): string {
  return document.body.textContent ?? ""
}

function expectNoSecrets(secrets: readonly string[]) {
  const text = pageText()
  for (const secret of secrets) {
    expect(text, `page should not contain ${secret}`).not.toContain(secret)
  }
}

beforeEach(() => {
  harness.controller = makeController()
  harness.notes = {
    notes: {
      verified: [{ text: "ledger-api: Verified the write-through cache claim.", evidenceCount: 2 }],
      contradicted: [],
      unclear: [
        { text: "Turn 2 did not reach the cache invalidation detail.", evidenceCount: 1 },
      ],
    },
    loading: false,
    failed: false,
  }
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe("InterviewPage role split", () => {
  it("shows the copilot viewee only candidate-facing content (no scoring, plan or brief internals)", () => {
    harness.controller = makeController({
      role: "viewee",
      phase: { kind: "answering" },
      questionDraft: "stale draft question",
      session: makeSession({
        question: "How does the search index handle deletes?",
        turns: [sampleTurn],
        suggestion: {
          question: null,
          bridge: "Nice work on the cache. Let's look at deletions next.",
          hint: SECRET_HINT,
          evidence: [{ kind: "resume", quote: SECRET_EVIDENCE }],
          reason: `Follow-up: ${SECRET_REASON}`,
          area: "ownership",
          project: "ledger-api",
        },
      }),
    })

    renderPage()

    // Candidate-facing content is present.
    expect(screen.getByText("How does the search index handle deletes?")).toBeTruthy()
    expect(screen.getByLabelText("Your answer")).toBeTruthy()
    expect(screen.getByRole("button", { name: /Submit answer/i })).toBeTruthy()
    expect(screen.getByText("Interview progress")).toBeTruthy()
    expect(screen.getAllByText(/of 10 answered/).length).toBeGreaterThan(0)
    expect(screen.getByText("Your answers")).toBeTruthy()
    expect(screen.getByText(/Explain the cache write path\./)).toBeTruthy()
    expect(screen.getByText("I used a write-through cache with a small LRU.")).toBeTruthy()
    expect(screen.getByText(/Nice work on the cache/)).toBeTruthy()
    expect(screen.getByRole("button", { name: "Need a hint" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "I don't know" })).toBeTruthy()
    // session.question wins over the stale questionDraft.
    expect(pageText()).not.toContain("stale draft question")

    // Internal scoring, planning and evidence text is absent.
    expectNoSecrets([
      SECRET_ASSESSMENT,
      "L2",
      "Question plan",
      "Why this question?",
      SECRET_BRIEF,
      SECRET_REASON,
      SECRET_HINT,
      SECRET_EVIDENCE,
      SECRET_FOLLOW_UP,
      "Recorded turns",
      "Interviewer notes",
      "Press deeper",
      "Resume quote",
      "ledger-api",
    ])
    expect(screen.queryByText("Question plan")).toBeNull()
    expect(screen.queryByRole("group", { name: "Interview role" })).toBeNull()
  })

  it("calls clarify for hint and I don't know, and dismisses clarifications", () => {
    const controller = makeController({
      role: "viewee",
      phase: { kind: "answering" },
      session: makeSession({ question: "Explain the write path." }),
      clarificationText: "Hint: think about how writes are ordered.",
    })
    harness.controller = controller

    renderPage()

    const callout = screen.getByRole("status", { name: "Clarification" })
    expect(within(callout).getByText("Hint: think about how writes are ordered.")).toBeTruthy()
    fireEvent.click(within(callout).getByRole("button", { name: "Dismiss" }))
    expect(controller.clearClarification).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole("button", { name: "Need a hint" }))
    expect(controller.clarify).toHaveBeenCalledWith("rephrase")
    fireEvent.click(screen.getByRole("button", { name: "I don't know" }))
    expect(controller.clarify).toHaveBeenCalledWith("dont_know")
    expect(controller.clarify).toHaveBeenCalledTimes(2)
  })

  it("disables hint and I don't know while a clarification is in flight", () => {
    harness.controller = makeController({
      role: "viewee",
      phase: { kind: "answering" },
      session: makeSession({ question: "Explain the write path." }),
      clarifying: true,
    })

    renderPage()

    expect(screen.getByRole("button", { name: "Need a hint" }).hasAttribute("disabled")).toBe(true)
    expect(screen.getByRole("button", { name: "I don't know" }).hasAttribute("disabled")).toBe(true)
  })

  it("shows no answer submitted for an empty turn without exposing scoring", () => {
    harness.controller = makeController({
      role: "viewee",
      phase: { kind: "answering" },
      session: makeSession({
        question: "Next question?",
        turns: [{ ...sampleTurn, answer: "", timed_out: true, empty_answer: true, level: null }],
      }),
    })

    renderPage()

    expect(screen.getByText("No answer submitted.")).toBeTruthy()
    expectNoSecrets([SECRET_ASSESSMENT, "L2", "Question plan", "Recorded turns"])
  })
})

describe("InterviewPage interviewer view", () => {
  it("keeps planning/scoring details, live notes and suggestion actions", () => {
    const controller = makeController({
      role: "interviewer",
      phase: { kind: "question_ready" },
      questionDraft: "Follow up on cache invalidation.",
      session: makeSession({
        turns: [sampleTurn],
        suggestion: {
          question: "Follow up on cache invalidation.",
          area: "ownership",
          project: "ledger-api",
          reason: "Follow-up: probe how invalidation is handled.",
          evidence: [{ kind: "resume", quote: SECRET_EVIDENCE }],
          bridge: "You mentioned a write-through cache; let's go deeper.",
        },
      }),
    })
    harness.controller = controller

    renderPage()

    expect(screen.getByText("Question plan")).toBeTruthy()
    expect(screen.getByText("Recorded turns")).toBeTruthy()
    expect(screen.getByText(SECRET_ASSESSMENT)).toBeTruthy()
    expect(screen.getByText("L2")).toBeTruthy()
    expect(screen.getByRole("heading", { name: /Interviewer notes/i })).toBeTruthy()
    expect(screen.getByText("Verified")).toBeTruthy()
    expect(screen.getByText("Contradicted")).toBeTruthy()
    expect(screen.getByText("Unclear")).toBeTruthy()
    expect(
      screen.getByText("ledger-api: Verified the write-through cache claim."),
    ).toBeTruthy()
    expect(screen.getByText("Press deeper")).toBeTruthy()
    expect(
      screen.getByText(/Edit the question to press deeper on a specific answer/),
    ).toBeTruthy()
    expect(screen.getByText("Why this question?")).toBeTruthy()
    expect(screen.getByText(/Interviewer transition/)).toBeTruthy()
    expect(screen.getByText("Resume quote")).toBeTruthy()
    expect(screen.getByText("Repositories")).toBeTruthy()

    fireEvent.click(screen.getByRole("button", { name: /Move on \/ different question/i }))
    expect(controller.suggest).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole("button", { name: /Ask question/i }))
    expect(controller.ask).toHaveBeenCalledTimes(1)
  })

  it("shows the asked question and previous-answer context while waiting for the viewee", () => {
    harness.controller = makeController({
      role: "interviewer",
      phase: { kind: "answering" },
      session: makeSession({
        question: "How does the index handle deletes?",
        turns: [sampleTurn],
        suggestion: {
          question: "How does the index handle deletes?",
          reason: "New area: storage engine internals.",
        },
      }),
    })

    renderPage()

    expect(screen.getByText("Waiting for the viewee answer")).toBeTruthy()
    expect(screen.getByText("How does the index handle deletes?")).toBeTruthy()
    expect(screen.getByText(/Previous answer · Turn 1/)).toBeTruthy()
    expect(screen.getByText("I used a write-through cache with a small LRU.")).toBeTruthy()
    expect(screen.getAllByText(SECRET_ASSESSMENT).length).toBeGreaterThan(0)
    expect(screen.getAllByText("L2").length).toBeGreaterThan(0)
    expect(screen.getByText("Question plan")).toBeTruthy()
  })

  it("labels a non-follow-up suggestion as Move on", () => {
    harness.controller = makeController({
      role: "interviewer",
      phase: { kind: "question_ready" },
      questionDraft: "How does the index handle deletes?",
      session: makeSession({
        suggestion: {
          question: "How does the index handle deletes?",
          reason: "New area: storage engine internals.",
        },
      }),
    })

    renderPage()

    expect(screen.getByText("Move on")).toBeTruthy()
    expect(screen.queryByText("Press deeper")).toBeNull()
  })

  it("shows notes unavailable softly when the notes request fails", () => {
    harness.notes = { notes: null, loading: false, failed: true }
    harness.controller = makeController({ role: "interviewer", phase: { kind: "brief" } })

    renderPage()

    expect(screen.getByText("Notes unavailable")).toBeTruthy()
    expect(screen.getByText("Interview brief")).toBeTruthy()
  })

  it("wires the interviewer timer controls (pause, resume, extend)", () => {
    const controller = makeController({
      role: "interviewer",
      phase: { kind: "question_ready" },
      session: makeSession({ question: "Explain the write path." }),
    })
    harness.controller = controller

    const { unmount } = renderPage()
    fireEvent.click(screen.getByRole("button", { name: "Pause timer" }))
    expect(controller.pauseTimer).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole("button", { name: "+1 min" }))
    fireEvent.click(screen.getByRole("button", { name: "+5 min" }))
    expect(controller.extendTimer).toHaveBeenNthCalledWith(1, 60)
    expect(controller.extendTimer).toHaveBeenNthCalledWith(2, 300)
    expect(screen.queryByRole("button", { name: "Take a short break" })).toBeNull()
    unmount()

    harness.controller = makeController({
      role: "interviewer",
      phase: { kind: "question_ready" },
      session: makeSession({ question: "Explain the write path." }),
      timerView: { ...baseTimerView, paused: true },
    })
    renderPage()
    expect(screen.queryByRole("button", { name: "Pause timer" })).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Resume timer" }))
    expect(harness.controller.resumeTimer).toHaveBeenCalledTimes(1)
  })

  it("lets the viewee take a single break only when breaks are allowed and the timer is running", () => {
    const controller = makeController({
      role: "viewee",
      phase: { kind: "answering" },
      session: makeSession({ question: "Explain the write path." }),
      settings: { ...baseSettings, allow_break: true },
      timerView: { ...baseTimerView, allow_break: true },
    })
    harness.controller = controller

    renderPage()
    fireEvent.click(screen.getByRole("button", { name: "Take a short break" }))
    expect(controller.takeBreak).toHaveBeenCalledTimes(1)
    cleanup()

    harness.controller = makeController({
      role: "viewee",
      phase: { kind: "answering" },
      session: makeSession({ question: "Explain the write path." }),
      settings: { ...baseSettings, allow_break: true },
      timerView: { ...baseTimerView, allow_break: true, paused: true },
    })
    renderPage()
    expect(screen.getByRole("button", { name: "Take a short break" }).hasAttribute("disabled")).toBe(true)
  })
})

describe("InterviewPage AI-only closing", () => {
  it("shows the suggestion closing to the candidate and keeps Finish available", () => {
    const controller = makeController({
      role: "viewee",
      phase: { kind: "brief" },
      errorMessage: "No more questions.",
      session: makeSession({
        mode: "ai_only",
        question: null,
        suggestion: {
          question: null,
          closing: "That's all the questions I had. Thanks for walking me through your work.",
        },
      }),
    })
    harness.controller = controller

    renderPage()

    expect(
      screen.getByText("That's all the questions I had. Thanks for walking me through your work."),
    ).toBeTruthy()
    const card = screen.getByText("That's all the questions").closest("section")
    expect(card).toBeTruthy()
    fireEvent.click(within(card as HTMLElement).getByRole("button", { name: "Finish interview" }))
    expect(controller.finish).toHaveBeenCalledTimes(1)
    expectNoSecrets(["Question plan", "Why this question?", SECRET_BRIEF, "Recorded turns"])
  })
})

describe("InterviewPage finished screen", () => {
  it("keeps scoring and logging details away from the finished candidate", () => {
    harness.controller = makeController({
      role: "viewee",
      phase: { kind: "finished", result: finishedResult },
      session: makeSession({
        status: "finished",
        run_id: "run-1",
        turns: [sampleTurn],
        integrity: finishedIntegrity,
      }),
    })

    renderPage()

    expect(screen.getByText("Interview complete")).toBeTruthy()
    expect(screen.getByText("Your answers")).toBeTruthy()
    expect(screen.getByText("I used a write-through cache with a small LRU.")).toBeTruthy()
    expect(pageText()).toContain("logged for the interviewer")
    expectNoSecrets([
      SECRET_ASSESSMENT,
      SECRET_FLAG,
      SECRET_TIMELINE,
      "What was logged",
      "Answers graded",
      "Areas covered",
      "Projects reviewed",
      "Open report",
      "L2",
      "Question plan",
    ])
    expect(screen.queryByRole("button", { name: /Open report/i })).toBeNull()
    expect(document.querySelector("details")).toBeNull()
  })

  it("shows collapsed logging details and the report action to the interviewer", () => {
    harness.controller = makeController({
      role: "interviewer",
      phase: { kind: "finished", result: finishedResult },
      session: makeSession({
        status: "finished",
        run_id: "run-1",
        turns: [sampleTurn],
        integrity: finishedIntegrity,
      }),
    })

    const { container } = renderPage()

    expect(screen.getByText("Interview saved")).toBeTruthy()
    expect(screen.getByText("What was logged")).toBeTruthy()
    const details = container.querySelector("details")
    expect(details).toBeTruthy()
    expect(details?.open).toBe(false)
    expect(screen.getByRole("button", { name: /Open report/i })).toBeTruthy()
    expect(screen.getByText("Answers graded")).toBeTruthy()
    expect(screen.getByText(SECRET_FLAG)).toBeTruthy()
    expect(screen.getByText(SECRET_TIMELINE)).toBeTruthy()
  })
})
