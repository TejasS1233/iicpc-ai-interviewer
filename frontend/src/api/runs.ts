import type {
  DeleteRunResponse,
  EvidenceRef,
  EvidenceResponse,
  FlagReviewRequest,
  FlagReviewResponse,
  RunDetailResponse,
  RunsListResponse,
  SessionDetailResponse,
} from "../types/api"
import { getJson, postJson, type RequestOptions } from "./client"

export function fetchRuns(options?: RequestOptions): Promise<RunsListResponse> {
  return getJson<RunsListResponse>("/api/runs", options)
}

export function fetchRunDetail(runId: string, options?: RequestOptions): Promise<RunDetailResponse> {
  return getJson<RunDetailResponse>(`/api/runs/${encodeURIComponent(runId)}`, options)
}

function resolveLineRange(reference: EvidenceRef): { start?: number; end?: number } {
  if (typeof reference.start === "number" || typeof reference.end === "number") {
    const start = reference.start ?? reference.end
    const end = reference.end ?? reference.start
    return { start, end }
  }
  if (Array.isArray(reference.lines) && reference.lines.length >= 2) {
    return { start: reference.lines[0], end: reference.lines[1] }
  }
  if (typeof reference.lines === "string" && reference.lines.trim()) {
    const match = reference.lines.trim().match(/^(\d+)\s*[-–:]\s*(\d+)$/)
    if (match) return { start: Number(match[1]), end: Number(match[2]) }
    const single = Number(reference.lines.trim())
    if (Number.isFinite(single)) return { start: single, end: single }
  }
  if (typeof reference.start_line === "number" || typeof reference.end_line === "number") {
    const start = reference.start_line ?? reference.end_line
    const end = reference.end_line ?? reference.start_line
    return { start, end }
  }
  if (typeof reference.line === "number") {
    return { start: reference.line, end: reference.line }
  }
  return {}
}

/**
 * Builds the exact query string accepted by app/ui.py:_evidence_payload:
 * - code:   kind=code&repo=<r>&path=<p>&start=<n>&end=<n>
 * - commit: kind=commit&repo=<r>&commit=<sha>
 * - build:  kind=build&repo=<r>
 */
export function buildEvidenceQueryString(reference: EvidenceRef): string {
  const params = new URLSearchParams()
  const rawKind = String(reference.kind ?? reference.type ?? "").trim().toLowerCase()
  const kind =
    rawKind === "file" || rawKind === "source"
      ? "code"
      : rawKind === "git_commit"
        ? "commit"
        : rawKind === "log"
          ? "build"
          : rawKind || (reference.commit || reference.sha ? "commit" : reference.path || reference.file ? "code" : "")

  if (kind) params.set("kind", kind)
  if (reference.repo) params.set("repo", String(reference.repo))

  if (kind === "code") {
    const filePath = reference.path ?? reference.file
    if (filePath) params.set("path", String(filePath))
    const { start, end } = resolveLineRange(reference)
    if (start !== undefined) params.set("start", String(start))
    if (end !== undefined) params.set("end", String(end))
  } else if (kind === "commit") {
    const sha = reference.commit ?? reference.sha
    if (sha) params.set("commit", String(sha))
  }

  return params.toString()
}

export function fetchRunEvidence(
  runId: string,
  reference: EvidenceRef,
  options?: RequestOptions,
): Promise<EvidenceResponse> {
  const qs = buildEvidenceQueryString(reference)
  return getJson<EvidenceResponse>(
    `/api/runs/${encodeURIComponent(runId)}/evidence${qs ? `?${qs}` : ""}`,
    options,
  )
}

export function runFileDownloadUrl(runId: string, name: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/file?name=${encodeURIComponent(name)}`
}

export function runBundleDownloadUrl(runId: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/bundle`
}

export function runSnapshotUrl(runId: string, name: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/snapshot?name=${encodeURIComponent(name)}`
}

export function reviewRunFlag(
  runId: string,
  payload: FlagReviewRequest,
  options?: RequestOptions,
): Promise<FlagReviewResponse> {
  return postJson<FlagReviewResponse, FlagReviewRequest>(
    `/api/runs/${encodeURIComponent(runId)}/flag`,
    payload,
    options,
  )
}

export function deleteRun(
  runId: string,
  options?: RequestOptions,
): Promise<DeleteRunResponse> {
  return postJson<DeleteRunResponse, Record<string, never>>(
    `/api/runs/${encodeURIComponent(runId)}/delete`,
    {},
    options,
  )
}

export type EvidenceSourceRecord = RunDetailResponse | SessionDetailResponse | null
