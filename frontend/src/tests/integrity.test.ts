// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import {
  avgSeconds,
  averageQuestionSeconds,
  flagCounts,
  formatClock,
  formatDuration,
  integritySummaryLine,
  remainingQuestions,
  sortFlags,
} from "../lib/integrity"
import { InterviewTelemetry } from "../lib/telemetry"
import { createInitialInterviewState, transitionInterview } from "../machines/interview"
import type { IntegrityDto, IntegrityFlagDto, SessionDetailResponse } from "../types/api"

function flag(partial: Partial<IntegrityFlagDto> & { id: string; severity: string }): IntegrityFlagDto {
  return {
    kind: "test",
    title: partial.id,
    detail: "",
    threshold: 1,
    observed: 1,
    ...partial,
  } as IntegrityFlagDto
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe("integrity formatting helpers", () => {
  it("formats clocks and durations and avoids NaN", () => {
    expect(formatClock(0)).toBe("0:00")
    expect(formatClock(65)).toBe("1:05")
    expect(formatClock(null)).toBe("—")
    expect(formatClock(Number.NaN)).toBe("—")
    expect(formatDuration(45)).toBe("45 s")
    expect(formatDuration(60)).toBe("1 m")
    expect(formatDuration(125)).toBe("2 m 5 s")
    expect(formatDuration(undefined)).toBe("—")
  })

  it("averages only real numbers", () => {
    expect(avgSeconds([10, null, 20, undefined, 30])).toBe(20)
    expect(avgSeconds([null, undefined])).toBeNull()
    expect(averageQuestionSeconds([{ turn: 1, question: "a", duration_seconds: 12 }, { turn: 2, question: "b", duration_seconds: 18 }])).toBe(15)
    expect(remainingQuestions(10, 3)).toBe(7)
    expect(remainingQuestions(10, 12)).toBe(0)
  })

  it("sorts flags by severity then time and counts reviews", () => {
    const flags = [
      flag({ id: "notice", severity: "notice", time: "2026-01-01T00:00:01+00:00" }),
      flag({ id: "info", severity: "info" }),
      flag({ id: "flag-late", severity: "flag", time: "2026-01-01T00:00:09+00:00" }),
      flag({ id: "flag-early", severity: "flag", time: "2026-01-01T00:00:02+00:00", review: { status: "dismissed", note: "ok" } }),
    ]
    expect(sortFlags(flags).map((item) => item.id)).toEqual(["flag-early", "flag-late", "notice", "info"])
    const integrity: IntegrityDto = { flags }
    expect(flagCounts(integrity)).toEqual({ flagged: 2, notices: 1, open: 3, reviewed: 1 })
    expect(flagCounts(null)).toEqual({ flagged: 0, notices: 0, open: 0, reviewed: 0 })
    expect(integritySummaryLine({ summary: { flagged: 1, average_question_seconds: 42 } })).toBe("1 flag · 0:42 average per question")
    expect(integritySummaryLine({ summary: { flagged: 0, average_question_seconds: null } })).toBe("0 flags · no timing")
    expect(integritySummaryLine(null)).toContain("No integrity data")
  })
})

describe("interview machine timeout support", () => {
  it("allows an empty answer only when a timeout asks for it", () => {
    const base = {
      ...createInitialInterviewState("s-1"),
      phase: { kind: "answering" } as const,
    }
    const rejected = transitionInterview(base, { type: "RECORD_BEGIN", transitionId: 2 })
    expect(rejected.accepted).toBe(false)
    const accepted = transitionInterview(base, { type: "RECORD_BEGIN", transitionId: 2, allowEmpty: true })
    expect(accepted.accepted).toBe(true)
    expect(accepted.state.phase.kind).toBe("recording")
  })

  it("clears the answering phase when the question disappears after a remote record", () => {
    const session = {
      id: "s-1",
      created: "",
      status: "active",
      mode: "copilot",
      candidate: "c",
      turns: [],
      question: null,
      suggestion: null,
      run_id: null,
      inputs: {},
      max_questions: 10,
      start_seconds: null,
    } as SessionDetailResponse
    const answered: SessionDetailResponse = {
      ...session,
      turns: [{ number: 1, question: "q", answer: "a", assessment: "", evidence: [], level: 1 }],
      max_questions: 10,
    }
    const askedSession: SessionDetailResponse = { ...session, question: "What does it do?" }
    const askedState = transitionInterview(createInitialInterviewState("s-1"), { type: "SYNC_SESSION", session: askedSession }).state
    expect(askedState.phase.kind).toBe("answering")
    // A remote record clears the question on the next sync.
    const cleared = transitionInterview(askedState, { type: "SYNC_SESSION", session: answered }).state
    expect(cleared.phase.kind).toBe("brief")
  })
})

describe("interview telemetry", () => {
  it("collects per-question metrics and sends events", async () => {
    vi.useFakeTimers()
    const sent: unknown[] = []
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => {
      sent.push(init?.body ? JSON.parse(String(init.body)) : null)
      return new Response(JSON.stringify({ ok: true, accepted: 1, warning: null }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    })
    const telemetry = new InterviewTelemetry({ sessionId: "s-1", role: "viewee" })
    telemetry.startQuestion(1, "What does the project do?")
    telemetry.noteKey("a")
    telemetry.noteInput("", "I built a notes tool.")
    telemetry.notePaste("a pasted sentence that is long enough to record in the samples list")
    telemetry.noteKey("Backspace")
    telemetry.noteCopy()
    telemetry.noteSpeech("I built a notes tool")
    const metrics = telemetry.snapshotForSubmit()
    expect(metrics.paste_count).toBe(1)
    expect(metrics.max_paste_chars).toBeGreaterThan(40)
    expect(metrics.pasted_samples.length).toBe(1)
    expect(metrics.copy_count).toBe(1)
    expect(metrics.delete_count).toBe(1)
    expect(metrics.edit_count).toBe(1)
    expect(metrics.draft_history.length).toBeGreaterThanOrEqual(1)
    expect(metrics.idle_seconds).toBe(0)
    expect(telemetry.takeSpeechText()).toBe("I built a notes tool")
    expect(telemetry.takeSpeechText()).toBe("")

    await vi.runAllTimersAsync()
    expect(sent.length).toBeGreaterThanOrEqual(1)
    const first = sent[0] as { role: string; events: { type: string }[] }
    expect(first.role).toBe("viewee")
    expect(first.events.some((event) => event.type === "paste")).toBe(true)
    telemetry.dispose()
  })

  it("remembers the role and reports a role change", () => {
    const telemetry = new InterviewTelemetry({ sessionId: "s-2", role: "interviewer" })
    telemetry.joined("default")
    telemetry.setRole("viewee")
    telemetry.setRole("viewee")
    const metrics = telemetry.snapshotForSubmit()
    expect(metrics.paste_count).toBe(0)
    telemetry.dispose()
  })
})
