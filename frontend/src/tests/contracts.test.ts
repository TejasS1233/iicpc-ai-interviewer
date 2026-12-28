import { describe, expect, it } from "vitest"
import { buildEvidenceQueryString } from "../api/runs"
import { createCitationRequest, resolveLocalEvidence } from "../lib/citations"
import {
  applyAskedToSession,
  applyFinishedToSession,
  applyRecordedTurnToSession,
  applySuggestionToSession,
} from "../query/session-cache"
import type { RunDetailResponse, SessionDetailResponse, TurnDto } from "../types/api"

const baseSession: SessionDetailResponse = {
  id: "s-1",
  created: "2026-12-28T10:00:00+05:30",
  status: "active",
  mode: "copilot",
  candidate: "Mira Patel",
  turns: [],
  question: null,
  suggestion: null,
  run_id: null,
  inputs: {},
  max_questions: 10,
  start_seconds: 1.2,
  brief: { candidate: "Mira Patel", summary: "Summary", projects: [] },
}

const sampleTurn: TurnDto = {
  number: 1,
  question: "How does search work?",
  answer: "It tokenizes queries.",
  assessment: "Solid explanation",
  follow_up: null,
  evidence: [],
  level: 3,
}

describe("evidence contract", () => {
  it("builds code evidence query using start and end (matching app/ui.py)", () => {
    const qs = buildEvidenceQueryString({
      kind: "code",
      repo: "selfchat",
      path: "search.py",
      lines: [12, 24],
    })
    const params = new URLSearchParams(qs)
    expect(params.get("kind")).toBe("code")
    expect(params.get("repo")).toBe("selfchat")
    expect(params.get("path")).toBe("search.py")
    expect(params.get("start")).toBe("12")
    expect(params.get("end")).toBe("24")
    expect(params.get("start_line")).toBeNull()
    expect(params.get("end_line")).toBeNull()
  })

  it("maps start_line/end_line fallback to start/end", () => {
    const qs = buildEvidenceQueryString({
      kind: "file",
      repo: "raft",
      file: "node.py",
      start_line: 3,
      end_line: 9,
    })
    const params = new URLSearchParams(qs)
    expect(params.get("kind")).toBe("code")
    expect(params.get("path")).toBe("node.py")
    expect(params.get("start")).toBe("3")
    expect(params.get("end")).toBe("9")
  })

  it("resolves local answer, resume, and job_description evidence without hitting backend", () => {
    const detail = {
      run: {
        id: "r1",
        folder: "r1",
        candidate: "Mira Patel",
        interview_mode: "copilot",
        mode: "class",
        failure: null,
        has_data: true,
      },
      origin: "ui",
      created: "2026-12-28T10:00:00+05:30",
      validation: {},
      latency: {},
      brief: {},
      notes: {},
      report: {},
      turns: [sampleTurn],
      resume: "Built distributed KV store",
      job_description: "Seeking Python systems engineer",
      model_note: "",
      meta: {},
      sources: {},
    } satisfies RunDetailResponse

    const ansReq = createCitationRequest("run", "r1", { kind: "answer", turn: 1 })
    const ansRes = resolveLocalEvidence(ansReq, detail)
    expect(ansRes && "kind" in ansRes && ansRes.kind).toBe("answer")
    expect(ansRes && "answer" in ansRes && ansRes.answer).toBe("It tokenizes queries.")

    const resReq = createCitationRequest("run", "r1", { kind: "resume", quote: "distributed KV" })
    const resRes = resolveLocalEvidence(resReq, detail)
    expect(resRes && "kind" in resRes && resRes.kind).toBe("resume")
    expect(resRes && "text" in resRes && resRes.text).toContain("distributed KV")

    const jdReq = createCitationRequest("run", "r1", { kind: "job_description", quote: "Python" })
    const jdRes = resolveLocalEvidence(jdReq, detail)
    expect(jdRes && "kind" in jdRes && jdRes.kind).toBe("job_description")
  })
})

describe("session partial mutation cache reconciliation", () => {
  it("preserves brief, id, and turns across suggest/asked/record/finish", () => {
    const afterSuggest = applySuggestionToSession(baseSession, {
      question: "How does search work?",
      area: "understanding",
    })
    expect(afterSuggest?.id).toBe("s-1")
    expect(afterSuggest?.turns).toEqual([])
    expect(afterSuggest?.brief?.summary).toBe("Summary")
    expect(afterSuggest?.suggestion?.question).toBe("How does search work?")

    const afterAsked = applyAskedToSession(afterSuggest, { question: "How does search work?" })
    expect(afterAsked?.question).toBe("How does search work?")
    expect(afterAsked?.brief?.summary).toBe("Summary")

    const afterRecord = applyRecordedTurnToSession(afterAsked, sampleTurn)
    expect(afterRecord?.turns).toHaveLength(1)
    expect(afterRecord?.turns[0].number).toBe(1)
    expect(afterRecord?.question).toBeNull()
    expect(afterRecord?.suggestion).toBeNull()
    expect(afterRecord?.brief?.summary).toBe("Summary")

    // Idempotent duplicate turn number updates instead of duplicating
    const afterDuplicate = applyRecordedTurnToSession(afterRecord, {
      ...sampleTurn,
      assessment: "Updated",
    })
    expect(afterDuplicate?.turns).toHaveLength(1)
    expect(afterDuplicate?.turns[0].assessment).toBe("Updated")

    const afterFinish = applyFinishedToSession(afterDuplicate, {
      run_id: "ui-20261228-mira",
      status: "finished",
    })
    expect(afterFinish?.status).toBe("finished")
    expect(afterFinish?.run_id).toBe("ui-20261228-mira")
    expect(afterFinish?.turns).toHaveLength(1)
  })
})
