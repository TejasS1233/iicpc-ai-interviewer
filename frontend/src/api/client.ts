import type { ApiErrorPayload } from "../types/api"

export class HttpApiError extends Error {
  readonly status: number
  readonly payload: ApiErrorPayload | null

  constructor(message: string, status: number, payload: ApiErrorPayload | null = null) {
    super(message)
    this.name = "HttpApiError"
    this.status = status
    this.payload = payload
  }
}

export interface RequestOptions {
  readonly signal?: AbortSignal
  readonly headers?: Record<string, string>
}

export async function requestJson<T>(
  url: string,
  init?: RequestInit,
  options?: RequestOptions,
): Promise<T> {
  const response = await fetch(url, {
    ...init,
    signal: options?.signal ?? init?.signal,
    headers: {
      Accept: "application/json",
      ...init?.headers,
      ...options?.headers,
    },
  })

  const contentType = response.headers.get("content-type") ?? ""
  const isJson = contentType.includes("application/json")
  const body = isJson ? ((await response.json()) as unknown) : null

  if (!response.ok) {
    const payload =
      body && typeof body === "object" && "error" in body ? (body as ApiErrorPayload) : null
    const message =
      payload && typeof payload.error === "string" && payload.error.trim()
        ? payload.error
        : `Request failed with status ${response.status}`
    throw new HttpApiError(message, response.status, payload)
  }

  return body as T
}

export function getJson<T>(url: string, options?: RequestOptions): Promise<T> {
  return requestJson<T>(url, { method: "GET" }, options)
}

export function postJson<TResponse, TBody>(
  url: string,
  body: TBody,
  options?: RequestOptions,
): Promise<TResponse> {
  return requestJson<TResponse>(
    url,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
    options,
  )
}
