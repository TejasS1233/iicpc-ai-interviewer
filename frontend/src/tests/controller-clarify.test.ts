// @vitest-environment jsdom
import { createElement, type ReactNode } from "react"
import { act, renderHook } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { useInterviewController } from "../controllers/useInterviewController"
import type { ClarifyResponseDto, SessionDetailResponse } from "../types/api"

const mocks = vi.hoisted(() => {
  const state: { session: SessionDetailResponse | null; pending: boolean } = {
    session: null,
    pending: false,
  }
  const idleMutation = { isPending: false, mutateAsync: vi.fn(async () => ({})) }
  return {
    state,
    idleMutation,
    clarifyMutate: vi.fn(),
    refetch: vi.fn(),
  }
})

vi.mock("../query/queries", () => ({
  useMetaQuery: () => ({ data: null }),
  useSessionDetailQuery: () => ({
    data: mocks.state.session,
    dataUpdatedAt: 0,
    isPending: mocks.state.session === null,
    isError: false,
    error: null,
    refetch: mocks.refetch,
  }),
}))

vi.mock("../query/mutations", () => ({
  useAskedQuestionMutation: () => mocks.idleMutation,
  useCancelPrefetchMutation: () => mocks.idleMutation,
  useClarifyMutation: () => ({ isPending: mocks.state.pending, mutateAsync: mocks.clarifyMutate }),
  useDiscardSessionMutation: () => mocks.idleMutation,
  useFinishSessionMutation: () => mocks.idleMutation,
  usePrefetchAnswerMutation: () => mocks.idleMutation,
  useRecordAnswerMutation: () => mocks.idleMutation,
  useSuggestQuestionMutation: () => mocks.idleMutation,
  useTimerControlMutation: () => mocks.idleMutation,
  useTranscribeMutation: () => mocks.idleMutation,
}))

vi.mock("../lib/telemetry", () => ({
  InterviewTelemetry: class {
    attach() {}
    dispose() {}
    setRole() {}
    joined() {}
    startQuestion() {}
    endQuestion() {}
    consent() {}
    notify() {}
    event() {}
    noteInput() {}
    noteKey() {}
    notePaste() {}
    noteCopy() {}
    snapshotForSubmit() {
      return {}
    }
    takeSpeechText() {
      return ""
    }
  },
}))

function makeSession(overrides: Partial<SessionDetailResponse> = {}): SessionDetailResponse {
  return {
    id: "sess-1",
    created: "2026-12-29T10:00:00+05:30",
    status: "active",
    mode: "copilot",
    candidate: "Mira Patel",
    turns: [],
    question: "Explain the write path.",
    suggestion: null,
    run_id: null,
    inputs: {},
    max_questions: 10,
    start_seconds: 1,
    token: "tok",
    ...overrides,
  }
}

function Wrapper({ children }: { children: ReactNode }) {
  return createElement(MemoryRouter, { initialEntries: ["/interview/sess-1"] }, children)
}

function renderController() {
  return renderHook(() => useInterviewController("sess-1"), { wrapper: Wrapper })
}

function reply(kind: string, text: string, question: string): ClarifyResponseDto {
  return { kind, text, question }
}

beforeEach(() => {
  window.localStorage.clear()
  window.location.hash = ""
  vi.clearAllMocks()
  mocks.state.session = makeSession()
  mocks.state.pending = false
  mocks.refetch.mockImplementation(async () => ({ data: mocks.state.session }))
})

describe("useInterviewController clarify contract", () => {
  it("keeps the answer draft and exposes the returned clarification for the current question", async () => {
    mocks.clarifyMutate.mockResolvedValue(
      reply("rephrase", "In simpler terms: how is a write saved?", "Explain the write path."),
    )
    const { result } = renderController()

    expect(result.current.clarificationText).toBeNull()
    expect(result.current.clarifying).toBe(false)

    act(() => {
      result.current.setAnswerDraft("The write goes into a log first.")
    })

    await act(async () => {
      await result.current.clarify("rephrase")
    })

    expect(mocks.clarifyMutate).toHaveBeenCalledTimes(1)
    expect(mocks.clarifyMutate).toHaveBeenCalledWith({ kind: "rephrase" })
    expect(result.current.clarificationText).toBe("In simpler terms: how is a write saved?")
    expect(result.current.state.answerDraft).toBe("The write goes into a log first.")
    expect(mocks.refetch).toHaveBeenCalledTimes(1)
  })

  it("exposes clarifying while the mutation is pending and clears on clearClarification", async () => {
    mocks.state.pending = true
    const { result, rerender } = renderController()
    expect(result.current.clarifying).toBe(true)

    mocks.state.pending = false
    mocks.clarifyMutate.mockResolvedValue(reply("rephrase", "Simpler wording.", "Explain the write path."))
    rerender()
    expect(result.current.clarifying).toBe(false)

    await act(async () => {
      await result.current.clarify("rephrase")
    })
    expect(result.current.clarificationText).toBe("Simpler wording.")

    act(() => {
      result.current.clearClarification()
    })
    expect(result.current.clarificationText).toBeNull()
  })

  it("clears the clarification when a dont_know step-down changes the question", async () => {
    mocks.clarifyMutate.mockResolvedValue(
      reply("dont_know", "Let's start smaller: what is a log?", "What is a write-ahead log?"),
    )
    const { result, rerender } = renderController()

    await act(async () => {
      await result.current.clarify("dont_know")
    })
    expect(result.current.clarificationText).toBe("Let's start smaller: what is a log?")

    // The refetched session carries the stepped-down question.
    mocks.state.session = makeSession({ question: "What is a write-ahead log?" })
    rerender()
    expect(result.current.clarificationText).toBeNull()
  })

  it("sets notice from the error message and does not refetch when clarify fails", async () => {
    mocks.clarifyMutate.mockRejectedValueOnce(new Error("Invalid or expired session token"))
    const { result } = renderController()

    await act(async () => {
      await result.current.clarify("rephrase")
    })

    expect(result.current.notice).toBe("Invalid or expired session token")
    expect(result.current.clarificationText).toBeNull()
    expect(mocks.refetch).not.toHaveBeenCalled()
  })

  it("does not call the API when the session is missing or finished", async () => {
    mocks.state.session = makeSession({ status: "finished" })
    const finished = renderController()
    await act(async () => {
      await finished.result.current.clarify("rephrase")
    })
    expect(mocks.clarifyMutate).not.toHaveBeenCalled()
    finished.unmount()

    mocks.state.session = null
    const missing = renderController()
    await act(async () => {
      await missing.result.current.clarify("dont_know")
    })
    expect(mocks.clarifyMutate).not.toHaveBeenCalled()
    expect(mocks.refetch).not.toHaveBeenCalled()
  })
})
