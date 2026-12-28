import { describe, expect, it } from "vitest"
import {
  cleanProjectDescriptor,
  extractJobSubtitleFromPreview,
  extractResumeProjectMeta,
  filterSetupWarnings,
  groupJobRequirements,
  splitRequirement,
} from "../lib/setup-format"

describe("setup formatting helpers", () => {
  it("cleans empty parentheses from project descriptors", () => {
    expect(cleanProjectDescriptor("browser game ( )")).toBe("browser game")
    expect(cleanProjectDescriptor("CLI notes tool ()")).toBe("CLI notes tool")
  })

  it("extracts project subtitle and colored technology dot from real parser fields", () => {
    const meta = extractResumeProjectMeta(
      {
        name: "Tlawng Raft",
        descriptor: "browser game ( )",
        technologies: ["javascript"],
        claims: [{ text: "Built river physics" }],
      },
      0,
    )
    expect(meta.name).toBe("Tlawng Raft")
    expect(meta.subtitle).toBe("browser game")
    expect(meta.primaryTech).toBe("JavaScript")
    expect(meta.dotClass).toContain("#e6b647")
  })

  it("filters only informational non-project item count diagnostic from warnings", () => {
    const filtered = filterSetupWarnings([
      "extracted 3 non-project item(s): 0 tier 1, 1 tier 2, 2 tier 3",
      "Missing graduation date",
    ])
    expect(filtered).toEqual(["Missing graduation date"])
  })

  it("groups requirements by category (required vs preferred) and splits heading: detail", () => {
    const grouped = groupJobRequirements([
      { text: "SQL: joins and subqueries", category: "required" },
      { text: "Scheduling: cron workflows", category: "preferred" },
    ])
    expect(grouped.required).toHaveLength(1)
    expect(grouped.preferred).toHaveLength(1)

    expect(splitRequirement("SQL: joins and subqueries")).toEqual({
      heading: "SQL",
      detail: "joins and subqueries",
    })
  })

  it("extracts company/location subtitle from job description preview", () => {
    const subtitle = extractJobSubtitleFromPreview(
      "# Data Engineer Intern\nNimbuspur Data Labs · Guwahati, Assam\n\n## Required",
    )
    expect(subtitle).toBe("Nimbuspur Data Labs · Guwahati, Assam")
  })
})
