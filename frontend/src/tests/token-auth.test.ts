// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { clarifyQuestion, rememberSessionToken, sessionToken } from "../api/sessions"

const TOKEN_KEY = "evident.session.tokens"

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get: (name: string) => (name.toLowerCase() === "content-type" ? "application/json" : null),
    },
    json: async () => body,
  } as unknown as Response
}

function storedTokens(): Record<string, string> {
  const raw = window.localStorage.getItem(TOKEN_KEY)
  return raw ? (JSON.parse(raw) as Record<string, string>) : {}
}

beforeEach(() => {
  window.localStorage.clear()
  window.location.hash = ""
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe("session token helpers", () => {
  it("remembers the hash link token in localStorage keyed by session id", () => {
    window.location.hash = "#/interview/sess-1?role=viewee&token=hash-token"
    expect(sessionToken("sess-1")).toBe("hash-token")
    expect(storedTokens()).toEqual({ "sess-1": "hash-token" })
  })

  it("returns the stored token when the hash has no token", () => {
    rememberSessionToken("sess-2", "stored-token")
    window.location.hash = "#/interview/sess-2?role=viewee"
    expect(sessionToken("sess-2")).toBe("stored-token")
  })

  it("prefers a fresh hash token and refreshes storage", () => {
    rememberSessionToken("sess-3", "old-token")
    window.location.hash = "#/interview/sess-3?role=viewee&token=new-token"
    expect(sessionToken("sess-3")).toBe("new-token")
    expect(storedTokens()["sess-3"]).toBe("new-token")
  })

  it("returns an empty string when no token is available", () => {
    expect(sessionToken("missing")).toBe("")
  })

  it("does not lend a hash token for another session to this session", () => {
    rememberSessionToken("sess-b", "token-b")
    window.location.hash = "#/interview/sess-a?role=viewee&token=token-a"
    expect(sessionToken("sess-b")).toBe("token-b")
    expect(storedTokens()["sess-b"]).toBe("token-b")
    expect(sessionToken("sess-c")).toBe("")
  })

  it("decodes an encoded session id from the hash path", () => {
    window.location.hash = `#/interview/${encodeURIComponent("sess 4")}?token=encoded-id-token`
    expect(sessionToken("sess 4")).toBe("encoded-id-token")
  })
})

describe("clarifyQuestion", () => {
  it("POSTs {kind} to /api/session/<sid>/clarify with the X-Session-Token header", async () => {
    window.location.hash = "#/interview/sess-1?role=viewee&token=hash-token"
    const responseBody = {
      kind: "rephrase",
      text: "Can you rephrase that without jargon?",
      question: "Explain the write path.",
    }
    let seenUrl = ""
    let seenInit: RequestInit | undefined
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      seenUrl = url
      seenInit = init
      return jsonResponse(responseBody)
    })
    vi.stubGlobal("fetch", fetchMock)

    const result = await clarifyQuestion("sess-1", { kind: "rephrase" })

    expect(result).toEqual(responseBody)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(seenUrl).toBe("/api/session/sess-1/clarify")
    expect(seenInit?.method).toBe("POST")
    expect(seenInit?.body).toBe(JSON.stringify({ kind: "rephrase" }))
    const headers = seenInit?.headers as Record<string, string>
    expect(headers["Content-Type"]).toBe("application/json")
    expect(headers["Accept"]).toBe("application/json")
    expect(headers["X-Session-Token"]).toBe("hash-token")
    // The hash token is remembered for reloads and later calls.
    expect(storedTokens()["sess-1"]).toBe("hash-token")
  })

  it("uses the stored token and keeps caller-supplied headers", async () => {
    rememberSessionToken("sess-2", "stored-token")
    const responseBody = {
      kind: "dont_know",
      text: "Let's step down to the basics of the write path.",
      question: "What does the write-ahead log store?",
    }
    let seenUrl = ""
    let seenInit: RequestInit | undefined
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      seenUrl = url
      seenInit = init
      return jsonResponse(responseBody)
    })
    vi.stubGlobal("fetch", fetchMock)

    const result = await clarifyQuestion(
      "sess-2",
      { kind: "dont_know" },
      { headers: { "X-Trace": "trace-1" } },
    )

    expect(result).toEqual(responseBody)
    expect(seenUrl).toBe("/api/session/sess-2/clarify")
    expect(seenInit?.body).toBe(JSON.stringify({ kind: "dont_know" }))
    const headers = seenInit?.headers as Record<string, string>
    expect(headers["X-Session-Token"]).toBe("stored-token")
    expect(headers["X-Trace"]).toBe("trace-1")
  })

  it("encodes the session id in the request path", async () => {
    rememberSessionToken("sess/with space", "tok")
    let seenUrl = ""
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        seenUrl = url
        return jsonResponse({ kind: "rephrase", text: "t", question: "q" })
      }),
    )
    await clarifyQuestion("sess/with space", { kind: "rephrase" })
    expect(seenUrl).toBe("/api/session/sess%2Fwith%20space/clarify")
  })

  it("rejects with the server's 401 error message when the token is missing or expired", async () => {
    let seenInit: RequestInit | undefined
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      seenInit = init
      return jsonResponse({ error: "Invalid or expired session token" }, 401)
    })
    vi.stubGlobal("fetch", fetchMock)

    await expect(clarifyQuestion("sess-expired", { kind: "rephrase" })).rejects.toMatchObject({
      name: "HttpApiError",
      status: 401,
      message: "Invalid or expired session token",
    })
    const headers = seenInit?.headers as Record<string, string>
    expect(headers["X-Session-Token"]).toBeUndefined()
  })

  it("falls back to a usable status message when the error body is not JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: false,
        status: 401,
        headers: { get: () => "text/plain" },
        json: async () => {
          throw new Error("not json")
        },
      })),
    )
    await expect(clarifyQuestion("sess-x", { kind: "rephrase" })).rejects.toMatchObject({
      name: "HttpApiError",
      status: 401,
      message: "Request failed with status 401",
    })
  })
})
