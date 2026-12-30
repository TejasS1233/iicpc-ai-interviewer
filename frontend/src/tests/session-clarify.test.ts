// @vitest-environment jsdom
import { createElement, type ReactNode } from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { renderHook, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { clarifyQuestion } from "../api/sessions"
import { useClarifyMutation } from "../query/mutations"
import { sessionsKeys } from "../query/keys"
import type {
  ClarifyRequest,
  ClarifyResponseDto,
  QuestionSuggestionDto,
  TimerStateDto,
} from "../types/api"

vi.mock("../api/sessions", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/sessions")>()
  return {
    ...actual,
    clarifyQuestion: vi.fn(),
  }
})

const mockClarify = vi.mocked(clarifyQuestion)

const timerState: TimerStateDto = {
  now: "2026-12-29T10:00:00+05:30",
  paused: false,
  breaks_used: 0,
  allow_break: true,
  paused_seconds: 0,
  extended_seconds: 0,
  elapsed_seconds: 12,
  total_limit_seconds: 1800,
  total_remaining_seconds: 1788,
  question_limit_seconds: 180,
  question_remaining_seconds: 168,
  question_elapsed_seconds: 12,
  warn_seconds: [30, 10],
}

const clarifyReply: ClarifyResponseDto = {
  kind: "rephrase",
  text: "Can you restate the question in simpler terms?",
  question: "Explain how the write path works.",
  timer_state: timerState,
}

function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })
}

function makeWrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return createElement(QueryClientProvider, { client }, children)
  }
}

beforeEach(() => {
  mockClarify.mockReset()
  mockClarify.mockResolvedValue(clarifyReply)
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe("clarify DTO contracts", () => {
  it("accepts additive bridge/hint/closing fields and a null question on suggestions", () => {
    const closing: QuestionSuggestionDto = {
      question: null,
      bridge: "Nice work on the write path.",
      hint: "Try asking about compaction.",
      closing: "That wraps up the interview.",
    }
    const minimal: QuestionSuggestionDto = {
      question: "",
      bridge: null,
      hint: null,
      closing: null,
    }
    expect(closing.bridge).toContain("write path")
    expect(closing.hint).toBe("Try asking about compaction.")
    expect(closing.closing).toContain("wraps up")
    expect(closing.question).toBeNull()
    expect(minimal.question).toBe("")
    expect(minimal.bridge).toBeNull()
    expect(minimal.hint).toBeNull()
    expect(minimal.closing).toBeNull()
  })

  it("models ClarifyRequest kinds and the ClarifyResponseDto payload", () => {
    const kinds: ClarifyRequest["kind"][] = ["rephrase", "dont_know"]
    expect(kinds).toEqual(["rephrase", "dont_know"])
    const reply: ClarifyResponseDto = { ...clarifyReply }
    expect(reply.kind).toBe("rephrase")
    expect(reply.text.length).toBeGreaterThan(0)
    expect(reply.question.length).toBeGreaterThan(0)
    expect(reply.timer_state?.question_remaining_seconds).toBe(168)
  })
})

describe("useClarifyMutation", () => {
  it("sends the clarify payload for the session and invalidates the session detail cache", async () => {
    const client = makeQueryClient()
    client.setQueryData(sessionsKeys.detail("sess-1"), { id: "sess-1", question: "Q1" })
    const invalidateSpy = vi.spyOn(client, "invalidateQueries")

    const { result } = renderHook(() => useClarifyMutation("sess-1"), {
      wrapper: makeWrapper(client),
    })

    const reply = await result.current.mutateAsync({ kind: "dont_know" })

    expect(reply).toEqual(clarifyReply)
    expect(mockClarify).toHaveBeenCalledTimes(1)
    expect(mockClarify).toHaveBeenCalledWith("sess-1", { kind: "dont_know" })
    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: sessionsKeys.detail("sess-1") })
    })
  })

  it("does not retry a failed clarification and surfaces the error", async () => {
    const client = makeQueryClient()
    const invalidateSpy = vi.spyOn(client, "invalidateQueries")
    mockClarify.mockRejectedValueOnce(new Error("Invalid or expired session token"))

    const { result } = renderHook(() => useClarifyMutation("sess-1"), {
      wrapper: makeWrapper(client),
    })

    await expect(result.current.mutateAsync({ kind: "rephrase" })).rejects.toThrow(
      "Invalid or expired session token",
    )
    expect(mockClarify).toHaveBeenCalledTimes(1)
    expect(invalidateSpy).not.toHaveBeenCalled()
  })
})
