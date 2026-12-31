import { describe, expect, it } from "vitest"
import { createInitialCitationModalState, transitionCitationModal } from "../machines/citation-modal"
import { createInitialCommandPaletteState, transitionCommandPalette } from "../machines/command-palette"
import { createInitialCompareState, transitionCompare } from "../machines/compare"
import { createInitialInterviewState, transitionInterview } from "../machines/interview"
import { createInitialOverviewState, transitionOverview } from "../machines/overview"
import { createInitialRunsFilterState, transitionRunsFilter } from "../machines/runs-filter"
import { resolveInterviewRole, rolesForMode } from "../lib/interview-roles"
import { createInitialSetupState, transitionSetup } from "../machines/setup"
import { createInitialThemeState, transitionTheme } from "../machines/theme"
import { createInitialSettingsViewState, transitionSettingsView } from "../machines/views"
import type { JobParseResponse, ResumeParseResponse } from "../types/api"

const dummyResume: ResumeParseResponse = {
  path: "/tmp/resume.txt",
  name: "Mira Patel",
  contact: "",
  source: "text",
  confidence: 0.9,
  reviewed: true,
  warnings: [],
  needs_confirmation: [],
  skills: ["Python"],
  links: [],
  projects: [],
  experiences: [],
  items: [],
  sections: {},
  review: {},
  text_chars: 100,
  text_preview: "Mira Patel",
}

const dummyJob: JobParseResponse = {
  path: "/tmp/job.md",
  title: "Backend engineer",
  role: {},
  requirements: [],
  injection: [],
  text_chars: 50,
  text_preview: "Backend engineer",
}

describe("overview machine", () => {
  it("transitions date range cleanly", () => {
    const s0 = createInitialOverviewState()
    expect(s0.range).toBe("14d")
    const r1 = transitionOverview(s0, { type: "SET_RANGE", range: "30d" })
    expect(r1.accepted).toBe(true)
    expect(r1.state.range).toBe("30d")
  })
})

describe("theme machine", () => {
  it("toggles between dark and light", () => {
    const s0 = createInitialThemeState("dark")
    const s1 = transitionTheme(s0, { type: "TOGGLE" })
    expect(s1.state.mode).toBe("light")
    const s2 = transitionTheme(s1.state, { type: "SET", mode: "dark" })
    expect(s2.state.mode).toBe("dark")
  })
})

describe("command palette machine", () => {
  it("rejects query and close when closed", () => {
    const s0 = createInitialCommandPaletteState()
    expect(transitionCommandPalette(s0, { type: "CLOSE" }).accepted).toBe(false)
    expect(transitionCommandPalette(s0, { type: "SET_QUERY", query: "runs" }).accepted).toBe(false)
    expect(transitionCommandPalette(s0, { type: "MOVE_SELECTION", delta: 1, count: 3 }).accepted).toBe(false)
  })

  it("wraps selection when open", () => {
    const s1 = transitionCommandPalette(createInitialCommandPaletteState(), { type: "OPEN" }).state
    const s2 = transitionCommandPalette(s1, { type: "MOVE_SELECTION", delta: -1, count: 4 }).state
    expect(s2.activeIndex).toBe(3)
    const s3 = transitionCommandPalette(s2, { type: "SET_QUERY", query: "mira" }).state
    expect(s3.activeIndex).toBe(0)
  })
})

describe("citation modal machine", () => {
  it("rejects closing and toggling when closed", () => {
    const s0 = createInitialCitationModalState()
    expect(transitionCitationModal(s0, { type: "CLOSE" }).accepted).toBe(false)
    expect(transitionCitationModal(s0, { type: "TOGGLE_CONTEXT" }).accepted).toBe(false)
    expect(transitionCitationModal(s0, { type: "TOGGLE_FULL_DOCUMENT" }).accepted).toBe(false)
  })

  it("opens, toggles context/full document, resets on reopen and closes", () => {
    const s1 = transitionCitationModal(createInitialCitationModalState(), {
      type: "OPEN",
      request: { scope: "run", id: "r1", reference: { path: "a.py" }, label: "a.py", kind: "code" },
    }).state
    expect(s1.status).toBe("open")
    expect(s1.showContext).toBe(true)
    expect(s1.showFullDocument).toBe(false)
    const s2 = transitionCitationModal(s1, { type: "TOGGLE_CONTEXT" }).state
    expect(s2.showContext).toBe(false)
    const s2b = transitionCitationModal(s2, { type: "TOGGLE_FULL_DOCUMENT" }).state
    expect(s2b.showFullDocument).toBe(true)
    // Opening a new citation resets showFullDocument back to false
    const s2c = transitionCitationModal(s2b, {
      type: "OPEN",
      request: { scope: "run", id: "r1", reference: { kind: "job_description" }, label: "JD", kind: "job_description" },
    }).state
    expect(s2c.showFullDocument).toBe(false)
    const s3 = transitionCitationModal(s2c, { type: "CLOSE" }).state
    expect(s3.status).toBe("closed")
    expect(s3.showFullDocument).toBe(false)
  })
})

describe("runs filter machine", () => {
  it("updates and resets filters", () => {
    const s1 = transitionRunsFilter(createInitialRunsFilterState(), {
      type: "SET_VERDICT",
      verdict: "author",
    }).state
    expect(s1.verdict).toBe("author")
    const s2 = transitionRunsFilter(s1, { type: "RESET" }).state
    expect(s2.verdict).toBe("all")
  })
})

describe("setup machine", () => {
  it("guards step transitions and prevents stale async completions", () => {
    const s0 = createInitialSetupState()
    expect(transitionSetup(s0, { type: "GO_STEP", step: "review" }).accepted).toBe(false)

    const s1 = transitionSetup(s0, { type: "RESUME_PARSE_BEGIN", transitionId: 1 }).state
    // Double submit blocked
    expect(transitionSetup(s1, { type: "RESUME_PARSE_BEGIN", transitionId: 2 }).accepted).toBe(false)
    // Stale completion ignored
    expect(
      transitionSetup(s1, { type: "RESUME_PARSE_SUCCESS", transitionId: 99, parsed: dummyResume })
        .accepted,
    ).toBe(false)
    // Valid completion accepted
    const s2 = transitionSetup(s1, {
      type: "RESUME_PARSE_SUCCESS",
      transitionId: 1,
      parsed: dummyResume,
    }).state
    expect(s2.parsedResume?.name).toBe("Mira Patel")

    const s3 = transitionSetup(s2, { type: "JOB_PARSE_BEGIN", transitionId: 2 }).state
    const s4 = transitionSetup(s3, {
      type: "JOB_PARSE_SUCCESS",
      transitionId: 2,
      parsed: dummyJob,
    }).state
    const preview = transitionSetup(s4, { type: "GO_STEP", step: "job" }).state
    const expanded = transitionSetup(preview, { type: "TOGGLE_REQUIREMENT_VIEW" }).state
    expect(expanded.requirementView).toBe("full")
    expect(transitionSetup(expanded, { type: "TOGGLE_REQUIREMENT_VIEW" }).state.requirementView)
      .toBe("summary")
    const s5 = transitionSetup(s4, { type: "GO_STEP", step: "review" })
    expect(s5.accepted).toBe(true)

    // Replace/clear resume and job description cleanly
    const s6 = transitionSetup(s4, { type: "CLEAR_RESUME" })
    expect(s6.accepted).toBe(true)
    expect(s6.state.parsedResume).toBeNull()

    const s7 = transitionSetup(s6.state, { type: "CLEAR_JOB" })
    expect(s7.accepted).toBe(true)
    expect(s7.state.parsedJob).toBeNull()

    const s8 = transitionSetup(s7.state, { type: "TOGGLE_ADVANCED" })
    expect(s8.state.advancedOpen).toBe(true)
    const s9 = transitionSetup(s8.state, { type: "SET_RESUME_DRAG", active: true })
    expect(s9.state.resumeDragOver).toBe(true)
    const s10 = transitionSetup(s9.state, { type: "SET_JOB_DRAG", active: true })
    expect(s10.state.jobDragOver).toBe(true)

    // Repo form validation, confirm, edit, and remove
    const emptyCommit = transitionSetup(s10.state, { type: "COMMIT_REPO_FORM" })
    expect(emptyCommit.accepted).toBe(false)
    expect(emptyCommit.state.repoForm.error).not.toBeNull()

    const filled = transitionSetup(emptyCommit.state, {
      type: "UPDATE_REPO_FORM",
      patch: { method: "url", name: "EvidentRAG", target: "https://github.com/rakheOmar/EvidentRAG" },
    }).state
    const added = transitionSetup(filled, { type: "COMMIT_REPO_FORM" })
    expect(added.accepted).toBe(true)
    expect(added.state.draft.repos).toHaveLength(1)
    expect(added.state.draft.repos[0].name).toBe("EvidentRAG")
    expect(added.state.draft.fetchRemote).toBe(true)

    const editing = transitionSetup(added.state, { type: "EDIT_REPO", index: 0 }).state
    expect(editing.repoForm.editingIndex).toBe(0)
    expect(editing.repoForm.target).toBe("https://github.com/rakheOmar/EvidentRAG")

    const removed = transitionSetup(editing, { type: "REMOVE_REPO", index: 0 }).state
    expect(removed.draft.repos).toHaveLength(0)
    expect(removed.repoForm.editingIndex).toBeNull()
  })

  it("fills repositories only from resume project URLs and does not keep them when the resume is cleared", () => {
    const linkedResume: ResumeParseResponse = {
      ...dummyResume,
      projects: [
        { name: "Ledger API", url: "https://github.com/mira/ledger-api" },
        { name: "Notes", url: "" },
      ],
      links: [
        "https://github.com/mira",
        "https://github.com/mira/notes",
        "https://www.coursera.org/account/accomplishments/verify/ABC123",
        "https://github.com/awslabs/graphrag-toolkit",
        "mailto:mira@example.com",
      ],
    }
    const s0 = createInitialSetupState()
    expect(s0.draft.fetchRemote).toBe(true)
    expect(s0.draft.sttEnabled).toBe(true)
    const s1 = transitionSetup(s0, { type: "RESUME_PARSE_BEGIN", transitionId: 1 }).state
    const s2 = transitionSetup(s1, {
      type: "RESUME_PARSE_SUCCESS",
      transitionId: 1,
      parsed: linkedResume,
    }).state
    expect(s2.draft.repos.map((repo) => repo.name)).toEqual(["ledger-api"])
    expect(s2.draft.repos.every((repo) => repo.url && !repo.path)).toBe(true)
    const cleared = transitionSetup(s2, { type: "CLEAR_RESUME" }).state
    expect(cleared.draft.repos).toHaveLength(0)
  })
})

describe("interview machine", () => {
  it("cancels prefetch and ignores stale completion when answer is edited during prefetch", () => {
    let s = createInitialInterviewState("sess-1")
    s = transitionInterview(s, { type: "SET_QUESTION_DRAFT", value: "How does search work?" }).state
    s = transitionInterview(s, { type: "ASK_BEGIN", transitionId: 1 }).state
    s = transitionInterview(s, { type: "ASK_SUCCESS", transitionId: 1, sessionId: "sess-1" }).state
    s = transitionInterview(s, { type: "SET_ANSWER_DRAFT", value: "First draft" }).state
    s = transitionInterview(s, {
      type: "PREFETCH_BEGIN",
      transitionId: 2,
      answerSnapshot: "First draft",
    }).state
    expect(s.prefetch.kind).toBe("running")

    // Edit while prefetch is running -> cancels prefetch
    s = transitionInterview(s, { type: "SET_ANSWER_DRAFT", value: "Edited draft" }).state
    expect(s.prefetch.kind).toBe("cancelled")

    // Old prefetch completion arrives -> MUST be ignored
    const stale = transitionInterview(s, {
      type: "PREFETCH_SUCCESS",
      transitionId: 2,
      sessionId: "sess-1",
      answerSnapshot: "First draft",
    })
    expect(stale.accepted).toBe(false)
    expect(stale.state.prefetch.kind).toBe("cancelled")
  })

  it("ignores stale async completion after navigating away", () => {
    let s = createInitialInterviewState("sess-1")
    s = transitionInterview(s, { type: "SUGGEST_BEGIN", transitionId: 1 }).state
    s = transitionInterview(s, { type: "NAVIGATE_AWAY" }).state
    const stale = transitionInterview(s, {
      type: "SUGGEST_SUCCESS",
      transitionId: 1,
      sessionId: "sess-1",
      question: "Late question",
    })
    expect(stale.accepted).toBe(false)
    expect(stale.state.questionDraft).toBe("")
  })

  it("blocks double submit of answers", () => {
    let s = createInitialInterviewState("sess-1")
    s = transitionInterview(s, { type: "SET_QUESTION_DRAFT", value: "Q1" }).state
    s = transitionInterview(s, { type: "ASK_BEGIN", transitionId: 1 }).state
    s = transitionInterview(s, { type: "ASK_SUCCESS", transitionId: 1, sessionId: "sess-1" }).state
    s = transitionInterview(s, { type: "SET_ANSWER_DRAFT", value: "My answer" }).state

    const first = transitionInterview(s, { type: "RECORD_BEGIN", transitionId: 2 })
    expect(first.accepted).toBe(true)

    const second = transitionInterview(first.state, { type: "RECORD_BEGIN", transitionId: 3 })
    expect(second.accepted).toBe(false)
  })

  it("restores finished view on SYNC_SESSION when reloading a finished session", () => {
    const s0 = createInitialInterviewState("sess-done")
    const synced = transitionInterview(s0, {
      type: "SYNC_SESSION",
      session: {
        id: "sess-done",
        created: "2026-12-28T14:00:00+05:30",
        status: "finished",
        mode: "copilot",
        candidate: "Mira Patel",
        turns: [],
        question: null,
        suggestion: null,
        run_id: "ui-20261228-mira",
        inputs: {},
        max_questions: 10,
        start_seconds: 1,
      },
    })
    expect(synced.accepted).toBe(true)
    expect(synced.state.phase.kind).toBe("finished")
    if (synced.state.phase.kind === "finished") {
      expect(synced.state.phase.result.run_id).toBe("ui-20261228-mira")
    }
  })

  it("returns to brief instead of getting stuck when suggest returns empty at question limit", () => {
    let s = createInitialInterviewState("sess-cap")
    s = transitionInterview(s, { type: "SUGGEST_BEGIN", transitionId: 1 }).state
    s = transitionInterview(s, {
      type: "SUGGEST_SUCCESS",
      transitionId: 1,
      sessionId: "sess-cap",
      question: "",
      reason: "The interview reached its 10-question limit. Finish to see the report.",
    }).state
    expect(s.phase.kind).toBe("brief")
    expect(s.questionDraft).toBe("")
    expect(s.errorMessage).toContain("10-question limit")
  })

  it("recovers from empty question_ready to brief on SYNC_SESSION once limit is reached", () => {
    let s = createInitialInterviewState("sess-cap")
    s = transitionInterview(s, { type: "SUGGEST_BEGIN", transitionId: 1 }).state
    s = transitionInterview(s, {
      type: "SUGGEST_SUCCESS",
      transitionId: 1,
      sessionId: "sess-cap",
      question: "Q",
    }).state
    const synced = transitionInterview(s, {
      type: "SYNC_SESSION",
      session: {
        id: "sess-cap",
        created: "2026-12-28T14:00:00+05:30",
        status: "active",
        mode: "copilot",
        candidate: "Lalrinpuii Chhangte",
        turns: Array.from({ length: 10 }, (_, idx) => ({
          number: idx + 1,
          question: `Q${idx + 1}`,
          answer: `A${idx + 1}`,
          assessment: "",
          evidence: [],
          level: 2,
        })),
        question: null,
        suggestion: null,
        run_id: null,
        inputs: {},
        max_questions: 10,
        start_seconds: 1,
      },
    })
    expect(synced.state.phase.kind).toBe("brief")
    expect(synced.state.questionDraft).toBe("")
  })

  it("leaves the answering phase when a poll sees that another role recorded the answer", () => {
    let s = createInitialInterviewState("sess-role")
    s = transitionInterview(s, { type: "SET_QUESTION_DRAFT", value: "Q1" }).state
    s = transitionInterview(s, { type: "ASK_BEGIN", transitionId: 1 }).state
    s = transitionInterview(s, { type: "ASK_SUCCESS", transitionId: 1, sessionId: "sess-role" }).state
    expect(s.phase.kind).toBe("answering")
    const synced = transitionInterview(s, {
      type: "SYNC_SESSION",
      session: {
        id: "sess-role",
        created: "2026-12-29T10:00:00+05:30",
        status: "active",
        mode: "copilot",
        role: "interviewer",
        roles: ["interviewer", "viewee"],
        candidate: "Mira Patel",
        turns: [
          {
            number: 1,
            question: "Q1",
            answer: "A1",
            assessment: "ok",
            evidence: [],
            level: 2,
          },
        ],
        question: null,
        suggestion: null,
        run_id: null,
        inputs: {},
        max_questions: 10,
        start_seconds: 1,
      },
    })
    expect(synced.state.phase.kind).toBe("brief")
    expect(synced.state.questionDraft).toBe("")
  })
})

describe("interview roles", () => {
  it("keeps copilot on two roles and AI-only on the viewee only", () => {
    expect(rolesForMode("copilot")).toEqual(["interviewer", "viewee"])
    expect(rolesForMode("ai_only")).toEqual(["viewee"])
    expect(resolveInterviewRole("copilot", null, "interviewer")).toBe("interviewer")
    expect(resolveInterviewRole("copilot", "viewee", "interviewer")).toBe("viewee")
    expect(resolveInterviewRole("ai_only", "interviewer", "interviewer")).toBe("viewee")
  })

  it("forces viewee in AI-only mode and restores interviewer when switching back to copilot", () => {
    const s0 = createInitialSetupState()
    expect(s0.draft.role).toBe("interviewer")
    const ai = transitionSetup(s0, { type: "UPDATE_DRAFT", patch: { mode: "ai_only" } }).state
    expect(ai.draft.role).toBe("viewee")
    const back = transitionSetup(ai, { type: "UPDATE_DRAFT", patch: { mode: "copilot" } }).state
    expect(back.draft.role).toBe("interviewer")
    const selected = transitionSetup(back, {
      type: "UPDATE_DRAFT",
      patch: { role: "viewee" },
    }).state
    expect(selected.draft.role).toBe("viewee")
  })
})

describe("compare machine", () => {
  it("guards empty rank and ignores stale ranking completion", () => {
    const s0 = createInitialCompareState([])
    expect(transitionCompare(s0, { type: "RANK_BEGIN", transitionId: 1 }).accepted).toBe(false)

    const s1 = transitionCompare(s0, { type: "TOGGLE_RUN", runId: "r1" }).state
    const s2 = transitionCompare(s1, { type: "RANK_BEGIN", transitionId: 1 }).state
    expect(transitionCompare(s2, { type: "TOGGLE_RUN", runId: "r2" }).accepted).toBe(false)
    expect(
      transitionCompare(s2, { type: "RANK_SUCCESS", transitionId: 99, result: { ranking: [] } })
        .accepted,
    ).toBe(false)
    const ranked = transitionCompare(s2, {
      type: "RANK_SUCCESS",
      transitionId: 1,
      result: { ranking: [] },
    })
    expect(ranked.accepted).toBe(true)

    const opened = transitionCompare(ranked.state, { type: "SET_DETAIL_RUN", runId: "r1" }).state
    expect(opened.activeDetailRunId).toBe("r1")

    const reset = transitionCompare(opened, { type: "RESET_RESULT" }).state
    expect(reset.phase.kind).toBe("selecting")
    expect(reset.activeDetailRunId).toBeNull()

    const reopened = transitionCompare(reset, { type: "SET_DETAIL_RUN", runId: "r1" }).state
    const toggled = transitionCompare(reopened, { type: "TOGGLE_RUN", runId: "r1" }).state
    expect(toggled.activeDetailRunId).toBeNull()
  })
})

describe("settings view machine", () => {
  it("switches between all help and settings sections", () => {
    const s0 = createInitialSettingsViewState()
    expect(s0.section).toBe("workspace")
    const s1 = transitionSettingsView(s0, { type: "SELECT_SECTION", section: "appearance" })
    expect(s1.accepted).toBe(true)
    expect(s1.state.section).toBe("appearance")
    const s2 = transitionSettingsView(s1.state, { type: "SELECT_SECTION", section: "documentation" })
    expect(s2.state.section).toBe("documentation")
  })
})
