import { describe, expect, it } from "vitest"
import {
  buildJobDescriptionCitationContext,
  cleanMarkdownText,
  parseSafeMarkdown,
  unwrapDocumentFence,
} from "../lib/job-description"
import type { RunDetailResponse } from "../types/api"

const baseDetail: RunDetailResponse = {
  run: {
    id: "r-jd",
    folder: "r-jd",
    candidate: "Mira Patel",
    interview_mode: "copilot",
    mode: "class",
    failure: null,
    has_data: true,
  },
  origin: "ui",
  created: "2026-12-28T14:00:00+05:30",
  validation: {},
  latency: {},
  brief: { role: { title: "Data Engineer Intern" } },
  notes: {},
  report: {
    role: { title: "Data Engineer Intern" },
    job_fit: [
      { requirement: "- **SQL**: joins, grouping and subqueries", level: null },
      { requirement: "- **Python**: tested scripts for CSV and JSON", level: 3 },
      { requirement: "- **ETL pipelines**: recovery after failed runs", level: null },
    ],
  },
  turns: [],
  resume: "",
  job_description: "```markdown\n# Data Engineer Intern\nNimbuspur Data Labs · Guwahati, Assam\n\n## Required\n- **SQL**: joins, grouping\n- `Python`: scripts\n```",
  model_note: "",
  meta: { inputs: { job: { path: "C:/demo/job_description.md" } } },
  sources: {},
}

describe("job description citation selector", () => {
  it("keeps preferred skills together and uses the document's job title", () => {
    const context = buildJobDescriptionCitationContext(
      { kind: "job_description", quote: "* SQL reporting" },
      {
        ...baseDetail,
        job_description: [
          "markdown",
          "# AI Engineer",
          "**Company:** Example",
          "**Location:** Hybrid",
          "Must have:",
          "* SQL",
          "Nice to have:",
          "* SQL reporting",
          "* Python",
        ].join("\r\r\n"),
        report: {
          job_fit: ["SQL", "SQL reporting", "Python"].map((requirement) => ({
            requirement,
            level: null,
          })),
        },
      },
    )
    expect(context.meta.title).toBe("AI Engineer")
    expect(context.meta.subtitle).toBe("Example · Hybrid")
    expect(context.priority).toBe("Preferred")
    expect(context.positionLabel).toBe("Requirement 2 of 3")
    expect(context.relatedRequirements).toEqual(["Python"])
  })

  it("joins soft line breaks without combining separate paragraphs", () => {
    expect(unwrapDocumentFence("First line\n\ncontinued.\n\n\n\nSecond paragraph.")).toBe(
      "First line\ncontinued.\n\nSecond paragraph.",
    )
    expect(parseSafeMarkdown("First line\ncontinued.\n\nSecond paragraph.")).toEqual([
      { kind: "paragraph", inlines: [{ kind: "text", value: "First line continued." }] },
      { kind: "paragraph", inlines: [{ kind: "text", value: "Second paragraph." }] },
    ])
  })

  it("cleans markdown syntax from quoted requirements", () => {
    expect(cleanMarkdownText("- **SQL**: write `SELECT` queries")).toBe("SQL: write SELECT queries")
    expect(cleanMarkdownText("## Heading")).toBe("Heading")
  })

  it("unwraps code fences and bare markdown labels", () => {
    expect(unwrapDocumentFence("```markdown\n# Title\nBody\n```")).toBe("# Title\nBody")
    expect(unwrapDocumentFence("markdown\n# Title\nBody")).toBe("# Title\nBody")
  })

  it("parses safe structured markdown blocks without raw HTML", () => {
    const blocks = parseSafeMarkdown(baseDetail.job_description)
    expect(blocks.some((b) => b.kind === "heading" && b.level === 1)).toBe(true)
    expect(blocks.some((b) => b.kind === "list" && b.items.length === 2)).toBe(true)
  })

  it("builds context with real basename, matched requirement, related items, and assessment", () => {
    const ctx = buildJobDescriptionCitationContext(
      { kind: "job_description", quote: "- **SQL**: joins, grouping and subqueries" },
      baseDetail,
    )
    expect(ctx.meta.title).toBe("Data Engineer Intern")
    expect(ctx.meta.basename).toBe("job_description.md")
    expect(ctx.meta.subtitle).toContain("Nimbuspur Data Labs")
    expect(ctx.selectedRequirement).toBe("SQL: joins, grouping and subqueries")
    expect(ctx.assessmentLabel).toBe("Not assessed")
    expect(ctx.positionLabel).toBe("Requirement 1 of 3")
    expect(ctx.relatedRequirements).toHaveLength(2)
  })

  it("omits basename when unknown (no duplicate Job description / Job description)", () => {
    const withoutPath = { ...baseDetail, meta: {} }
    const ctx = buildJobDescriptionCitationContext({ kind: "job_description", quote: "Python" }, withoutPath)
    expect(ctx.meta.basename).toBeNull()
    expect(ctx.assessmentLabel).toBe("Level 3 of 4")
    expect(ctx.positionLabel).toBe("Requirement 2 of 3")
  })
})
