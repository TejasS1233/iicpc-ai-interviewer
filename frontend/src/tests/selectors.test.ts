import { describe, expect, it } from "vitest"
import { classifyCitationKind, formatEvidenceChipLabel } from "../lib/citations"
import {
  computeJobFitLevel,
  formatJobFitCoverage,
  jobFitCoverage,
} from "../lib/compare-selectors"
import { selectInterviewSavedSummary } from "../lib/interview-summary"
import { normalizeRunsList, selectOverviewMetrics, filterRuns, countRunsByVerdict } from "../lib/runs-selectors"
import type { RunListEntryDto, SessionDetailResponse } from "../types/api"

const SAMPLE_DTOS: RunListEntryDto[] = [
  {
    id: "run-1",
    origin: "ui",
    name: "Mira Patel",
    candidate: "Mira Patel",
    mode: "copilot",
    created: "2026-12-28T14:32:00+05:30",
    verdict: "author",
    summary: "Strong ownership",
    role: "Backend engineer",
    turns: 10,
    claims: { verified: 9, contradicted: 0, unverifiable: 1 },
    job_fit_assessed: 4,
    job_fit_total: 6,
  },
  {
    id: "run-2",
    origin: "harness",
    name: "Aarav Shah",
    candidate: "Aarav Shah",
    mode: "auto",
    created: "2026-12-27T11:06:00+05:30",
    verdict: "inconclusive",
    summary: "Mixed signals",
    role: "Full-stack engineer",
    turns: 8,
    claims: { verified: 5, contradicted: 1, unverifiable: 2 },
    job_fit_assessed: 2,
    job_fit_total: 6,
  },
  {
    id: "run-3",
    origin: "ui",
    name: "Leon Park",
    candidate: "Leon Park",
    mode: "copilot",
    created: "2026-12-10T09:15:00+05:30",
    verdict: "not_author",
    summary: "Contradictions found",
    role: "Frontend engineer",
    turns: 7,
    claims: { verified: 2, contradicted: 4, unverifiable: 2 },
    job_fit_assessed: 1,
    job_fit_total: 6,
  },
]

describe("runs selectors and adapters", () => {
  it("preserves raw wire values and normalizes timestamps", () => {
    const normalized = normalizeRunsList(SAMPLE_DTOS)
    expect(normalized).toHaveLength(3)
    expect(normalized[0].id).toBe("run-1")
    expect(normalized[0].raw.created).toBe("2026-12-28T14:32:00+05:30")
    expect(normalized[0].createdMs).not.toBeNull()
    expect(normalized[0].totalClaims).toBe(10)
    expect(normalized[0].verdictKey).toBe("author")
  })

  it("computes overview metrics for date ranges", () => {
    const normalized = normalizeRunsList(SAMPLE_DTOS)
    const nowMs = Date.parse("2026-12-28T15:00:00+05:30")
    const m14 = selectOverviewMetrics(normalized, "14d", nowMs)
    expect(m14.totalCompleted).toBe(2)
    expect(m14.dailyBuckets).toHaveLength(14)
    expect(m14.verdictMix.find((v) => v.key === "author")?.count).toBe(1)
    expect(m14.verdictMix.find((v) => v.key === "inconclusive")?.count).toBe(1)

    const mAll = selectOverviewMetrics(normalized, "all", nowMs)
    expect(mAll.totalCompleted).toBe(3)
  })

  it("filters runs and counts verdicts", () => {
    const normalized = normalizeRunsList(SAMPLE_DTOS)
    const counts = countRunsByVerdict(normalized)
    expect(counts).toEqual({ all: 3, author: 1, inconclusive: 1, not_author: 1 })

    const uiOnly = filterRuns(normalized, { verdict: "all", origin: "ui", candidate: "all", query: "" })
    expect(uiOnly.map((r) => r.id)).toEqual(["run-1", "run-3"])
  })

  it("classifies citation kinds and labels", () => {
    expect(classifyCitationKind({ path: "src/search.py", lines: [1, 3] })).toBe("code")
    expect(formatEvidenceChipLabel({ path: "src/search.py", lines: [1, 3] })).toBe("search.py · Lines 1–3")
    expect(classifyCitationKind({ commit: "de4755f0abc", repo: "selfchat" })).toBe("commit")
    expect(formatEvidenceChipLabel({ turn: 4 })).toBe("Question 4")
  })

  it("computes real interview saved summary totals without sample constants", () => {
    const session: SessionDetailResponse = {
      id: "s-saved",
      created: "2026-12-28T14:00:00+05:30",
      status: "finished",
      mode: "copilot",
      candidate: "Lalrinpuii Chhangte",
      turns: [
        { number: 1, question: "Q1", answer: "A1", assessment: "", evidence: [], level: 2, area: "Understanding", project: "selfchat" },
        { number: 2, question: "Q2", answer: "A2", assessment: "", evidence: [], level: 3, area: "understanding", project: "selfchat" },
        { number: 3, question: "Q3", answer: "A3", assessment: "", evidence: [], level: 2, area: "Ownership", project: "Tlawng Raft" },
      ],
      question: null,
      suggestion: null,
      run_id: "ui-20261228-lalrinpuii",
      inputs: {},
      max_questions: 10,
      start_seconds: 1,
      brief: { projects: [{ name: "selfchat" }, { name: "Tlawng Raft" }] },
    }
    const summary = selectInterviewSavedSummary(session)
    expect(summary).toEqual({
      answersGraded: 3,
      areasCovered: 2,
      projectsReviewed: 2,
      endedEarly: true,
    })
  })

  it("computes rounded job-fit levels and returns null when unassessed", () => {
    expect(computeJobFitLevel(undefined)).toBeNull()
    expect(computeJobFitLevel([])).toBeNull()
    expect(computeJobFitLevel([{ requirement: "SQL", level: null }])).toBeNull()
    expect(
      computeJobFitLevel([
        { requirement: "Python", level: 3 },
        { requirement: "SQL", level: null },
        { requirement: "Pipelines", level: 2 },
      ]),
    ).toBe(3)
    expect(
      computeJobFitLevel([
        { requirement: "Python", level: 1 },
        { requirement: "SQL", level: 2 },
      ]),
    ).toBe(2)
  })

  it("reports job-fit coverage separately from the averaged level", () => {
    const entries = [
      { requirement: "Python", level: 3 },
      { requirement: "SQL", level: null },
      { requirement: "Pipelines", level: null },
    ]
    expect(jobFitCoverage(entries)).toEqual({ assessed: 1, total: 3 })
    expect(formatJobFitCoverage(entries)).toBe("1 of 3 assessed")
    expect(formatJobFitCoverage([])).toBe("no requirements")
    expect(jobFitCoverage(undefined)).toEqual({ assessed: 0, total: 0 })
  })
})
