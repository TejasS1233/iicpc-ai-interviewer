// @vitest-environment jsdom
import { createElement } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { IntegrityPanel } from "../components/IntegrityPanel"
import { filterFlags, flagCounts, groupFlags, sortFlags } from "../lib/integrity"
import type { IntegrityDto, IntegrityFlagDto, TurnDto } from "../types/api"

function flag(partial: Partial<IntegrityFlagDto> & { id: string; severity: string }): IntegrityFlagDto {
  return {
    kind: partial.id,
    title: partial.id,
    detail: `${partial.id} detail`,
    threshold: "declared threshold",
    observed: 1,
    time: "2026-01-01T10:00:50+00:00",
    ...partial,
  } as IntegrityFlagDto
}

function sampleIntegrity(flags?: readonly IntegrityFlagDto[]): IntegrityDto {
  return {
    schema: "integrity1",
    rank_policy: "Flags are facts beside the verdict.",
    summary: {
      flagged: 1,
      notices: 2,
      total_questions: 2,
      average_question_seconds: 42,
      total_answer_seconds: 85,
      total_seconds: 120,
      tab_switches: 3,
      time_away_seconds: 4,
      longest_away_seconds: 4,
      paste_events: 1,
      pasted_chars: 250,
      copy_events: 0,
      timed_out_turns: [],
      paused_seconds: 0,
      extended_seconds: 0,
      breaks_used: 0,
      fullscreen_exits: 0,
      offline_events: 0,
      device_changes: false,
    },
    flags: flags ?? [
      flag({
        id: "paste_large-1",
        kind: "paste_large",
        severity: "flag",
        title: "Large paste in answer 1",
        detail: "DETAIL_FLAG_PASTE 250 characters pasted in one answer.",
        observed: 250,
        turn: 1,
      }),
      flag({
        id: "long_idle",
        kind: "long_idle",
        severity: "notice",
        title: "Long idle time in answer 1",
        detail: "DETAIL_NOTICE_IDLE 150 s with no key press or mouse move.",
        observed: { count: 1, max_seconds: 150 },
      }),
      flag({
        id: "style_shift",
        kind: "style_shift",
        severity: "notice",
        title: "Typed and pasted text differ in style (question 1)",
        detail: "DETAIL_NOTICE_STYLE soft hint only.",
        observed: { count: 1 },
      }),
    ],
    questions: [
      {
        turn: 1,
        question: "Question one",
        duration_seconds: 42,
        limit_seconds: 180,
        word_count: 10,
        paste_count: 1,
        tab_switches: 3,
        timed_out: false,
      },
    ],
    timeline: [{ at: "2026-01-01T10:00:00+00:00", type: "question_asked", label: "Question asked" }],
    settings: {
      question_limit_seconds: 180,
      total_limit_seconds: 1800,
      extra_time_percent: 0,
      allow_pause: true,
      link_ttl_hours: 24,
    },
    notes: ["Focus signals are weak hints."],
  }
}

function renderPanel(overrides: Record<string, unknown> = {}, integrity: IntegrityDto = sampleIntegrity()) {
  const onReview = vi.fn(async () => null)
  const props = {
    integrity,
    turns: [] as readonly TurnDto[],
    origin: "ui",
    practice: false,
    busyFlag: null as string | null,
    deleting: false,
    fileUrl: (name: string) => `/files/${name}`,
    snapshotUrl: (name: string) => `/snapshots/${name}`,
    onReview,
    onDelete: vi.fn(async () => true),
    ...overrides,
  }
  render(createElement(IntegrityPanel, props))
  return { onReview, props }
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("integrity flag grouping helpers", () => {
  it("groups flags by severity and filters all/flags/notices", () => {
    const flags = [
      flag({ id: "notice", severity: "notice", time: "2026-01-01T00:00:01+00:00" }),
      flag({ id: "info", severity: "info" }),
      flag({ id: "flag-late", severity: "flag", time: "2026-01-01T00:00:09+00:00" }),
      flag({ id: "flag-early", severity: "flag", time: "2026-01-01T00:00:02+00:00" }),
    ]
    const grouped = groupFlags(flags)
    expect(grouped.flags.map((item) => item.id)).toEqual(["flag-early", "flag-late"])
    expect(grouped.notices.map((item) => item.id)).toEqual(["notice"])
    expect(grouped.info.map((item) => item.id)).toEqual(["info"])
    expect(filterFlags(flags, "all").map((item) => item.id)).toEqual(["flag-early", "flag-late", "notice", "info"])
    expect(filterFlags(flags, "flags").map((item) => item.id)).toEqual(["flag-early", "flag-late"])
    expect(filterFlags(flags, "notices").map((item) => item.id)).toEqual(["notice", "info"])
    expect(sortFlags(flags).map((item) => item.id)).toEqual(["flag-early", "flag-late", "notice", "info"])
    expect(flagCounts({ flags })).toEqual({ flagged: 2, notices: 1, open: 4, reviewed: 0 })
  })
})

describe("IntegrityPanel fair presentation", () => {
  it("shows the compact summary first and keeps details collapsed by default", () => {
    renderPanel()

    const toggle = screen.getByRole("button", { name: /show integrity details/i })
    expect(toggle.getAttribute("aria-expanded")).toBe("false")
    expect(toggle.getAttribute("aria-controls")).toBeTruthy()

    const summary = screen.getByRole("group", { name: "Integrity summary" })
    expect(summary.textContent).toContain("Flags")
    expect(summary.textContent).toContain("1")
    expect(summary.textContent).toContain("Notices")
    expect(summary.textContent).toContain("2")
    expect(summary.textContent).toContain("Questions")
    expect(summary.textContent).toContain("0:42")

    expect(screen.queryByText(/DETAIL_FLAG_PASTE/)).toBeNull()
    expect(screen.queryByText("Per-question timing")).toBeNull()
    expect(screen.queryByText("Large paste in answer 1")).toBeNull()
  })

  it("expands details, keeps notices collapsed under Notices (N), and filters severities", () => {
    renderPanel()

    fireEvent.click(screen.getByRole("button", { name: /show integrity details/i }))
    const hide = screen.getByRole("button", { name: /hide integrity details/i })
    expect(hide.getAttribute("aria-expanded")).toBe("true")
    expect(hide.getAttribute("aria-controls")).toBeTruthy()

    // Primary flag card is visible; notice-level details stay collapsed.
    expect(screen.getByText(/DETAIL_FLAG_PASTE/)).toBeTruthy()
    expect(screen.queryByText(/DETAIL_NOTICE_IDLE/)).toBeNull()
    expect(screen.queryByText(/DETAIL_NOTICE_STYLE/)).toBeNull()
    expect(screen.getByText("Per-question timing")).toBeTruthy()
    expect(screen.getByText("Timeline")).toBeTruthy()

    const noticesToggle = screen.getByRole("button", { name: /Notices \(2\)/ })
    expect(noticesToggle.getAttribute("aria-expanded")).toBe("false")
    fireEvent.click(noticesToggle)
    expect(noticesToggle.getAttribute("aria-expanded")).toBe("true")
    expect(screen.getByText(/DETAIL_NOTICE_IDLE/)).toBeTruthy()
    expect(screen.getByText(/DETAIL_NOTICE_STYLE/)).toBeTruthy()

    // Severity filter: Flags only hides the notices group; Notices only hides flags.
    const filterGroup = screen.getByRole("group", { name: "Filter integrity signals" })
    fireEvent.click(within(filterGroup).getByRole("button", { name: "Flags" }))
    expect(screen.getByText(/DETAIL_FLAG_PASTE/)).toBeTruthy()
    expect(screen.queryByText(/DETAIL_NOTICE_IDLE/)).toBeNull()
    expect(screen.queryByRole("button", { name: /Notices \(/ })).toBeNull()

    fireEvent.click(within(filterGroup).getByRole("button", { name: "Notices" }))
    expect(screen.queryByText(/DETAIL_FLAG_PASTE/)).toBeNull()
    expect(screen.getByText(/DETAIL_NOTICE_IDLE/)).toBeTruthy()

    fireEvent.click(within(filterGroup).getByRole("button", { name: "All" }))
    expect(screen.getByText(/DETAIL_FLAG_PASTE/)).toBeTruthy()
  })

  it("saves the reviewer note with Acknowledge and exposes helper text", async () => {
    const { onReview } = renderPanel()
    fireEvent.click(screen.getByRole("button", { name: /show integrity details/i }))

    const input = screen.getByRole("textbox", { name: /Reviewer note for Large paste in answer 1/ })
    const describedBy = input.getAttribute("aria-describedby")
    expect(describedBy).toBeTruthy()
    expect(document.getElementById(describedBy as string)?.textContent).toMatch(/saves the note/i)

    fireEvent.change(input, { target: { value: "Checked with candidate" } })
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge" }))

    await waitFor(() =>
      expect(onReview).toHaveBeenCalledWith("paste_large-1", {
        status: "acknowledged",
        note: "Checked with candidate",
      }),
    )
  })

  it("shows the saved note/status and lets a reviewed flag update its note without reopening", async () => {
    const reviewed = sampleIntegrity([
      flag({
        id: "blur_events-1",
        kind: "blur_events",
        severity: "flag",
        title: "Many window focus losses",
        detail: "DETAIL_REVIEWED_FLAG",
        review: { status: "dismissed", note: "Old saved note", at: "2026-01-01T10:01:00+00:00" },
      }),
    ])
    const { onReview } = renderPanel({}, reviewed)
    fireEvent.click(screen.getByRole("button", { name: /show integrity details/i }))

    expect(screen.getByText(/Old saved note/)).toBeTruthy()
    expect(screen.getByText("Dismissed")).toBeTruthy()

    const input = screen.getByRole("textbox", { name: /Reviewer note for Many window focus losses/ })
    expect((input as HTMLInputElement).value).toBe("Old saved note")
    fireEvent.change(input, { target: { value: "New saved note" } })
    // The note stays in the field while changing status buttons; save acts on the same draft.
    expect((input as HTMLInputElement).value).toBe("New saved note")

    fireEvent.click(screen.getByRole("button", { name: "Update note" }))
    await waitFor(() =>
      expect(onReview).toHaveBeenCalledWith("blur_events-1", {
        status: "dismissed",
        note: "New saved note",
      }),
    )
  })

  it("disables review actions while a flag is busy", () => {
    renderPanel({ busyFlag: "paste_large-1" })
    fireEvent.click(screen.getByRole("button", { name: /show integrity details/i }))
    expect((screen.getByRole("button", { name: "Acknowledge" }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole("button", { name: "Dismiss" }) as HTMLButtonElement).disabled).toBe(true)
  })

  it("shows a quiet line when no signals were recorded", () => {
    renderPanel({}, sampleIntegrity([]))
    fireEvent.click(screen.getByRole("button", { name: /show integrity details/i }))
    expect(screen.getByText("No integrity signals recorded.")).toBeTruthy()
    expect(screen.queryByRole("group", { name: "Filter integrity signals" })).toBeNull()
  })
})
