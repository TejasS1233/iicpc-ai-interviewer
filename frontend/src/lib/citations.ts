import type { EvidenceRef, EvidenceResponse, RunDetailResponse, SessionDetailResponse } from "../types/api"
import type { CitationRequest } from "../types/domain"

export function classifyCitationKind(
  reference: EvidenceRef,
): CitationRequest["kind"] {
  const raw = String(reference.kind ?? reference.type ?? "").trim().toLowerCase()
  if (raw === "answer" || raw === "turn" || raw === "transcript") return "answer"
  if (raw === "commit" || raw === "git_commit") return "commit"
  if (raw === "code" || raw === "file" || raw === "source") return "code"
  if (raw === "resume") return "resume"
  if (raw === "job_description" || raw === "job" || raw === "jd") return "job_description"
  if (raw === "build" || raw === "log") return "build"
  if (reference.commit || reference.sha) return "commit"
  if (reference.turn !== undefined || reference.question !== undefined) return "answer"
  if (reference.path || reference.file) return "code"
  return "unknown"
}

export function isRemoteEvidenceKind(kind: CitationRequest["kind"]): boolean {
  return kind === "code" || kind === "commit" || kind === "build"
}

export function formatEvidenceChipLabel(reference: EvidenceRef): string {
  if (reference.label && typeof reference.label === "string") return reference.label
  const kind = classifyCitationKind(reference)
  if (kind === "answer") {
    const turn = reference.turn ?? reference.question
    return turn !== undefined ? `Question ${turn}` : "Candidate answer"
  }
  if (kind === "commit") {
    const sha = String(reference.commit ?? reference.sha ?? "").slice(0, 7)
    const repo = reference.repo ? `${reference.repo} · ` : ""
    return sha ? `${repo}${sha}` : `${repo}Commit`
  }
  if (kind === "resume") return "Resume quote"
  if (kind === "job_description") return "Job description"
  if (kind === "build") return reference.repo ? `Build · ${reference.repo}` : "Build log"
  const file = String(reference.path ?? reference.file ?? reference.title ?? "Evidence")
  const base = file.split(/[\\/]/).pop() || file
  if (typeof reference.start_line === "number") {
    return base + (reference.end_line && reference.end_line !== reference.start_line
      ? " · Lines "+reference.start_line+"–"+reference.end_line : " · Line "+reference.start_line)
  }
  if (typeof reference.start === "number" && typeof reference.end === "number") {
    return `${base} · Lines ${reference.start}–${reference.end}`
  }
  if (Array.isArray(reference.lines) && reference.lines.length >= 2) {
    return `${base} · Lines ${reference.lines[0]}–${reference.lines[1]}`
  }
  if (reference.start_line !== undefined && reference.end_line !== undefined) {
    return `${base} · Lines ${reference.start_line}–${reference.end_line}`
  }
  if (reference.line !== undefined) {
    return `${base}:${reference.line}`
  }
  return base
}

export function createCitationRequest(
  scope: "run" | "session",
  id: string,
  reference: EvidenceRef,
): CitationRequest {
  return {
    scope,
    id,
    reference,
    label: formatEvidenceChipLabel(reference),
    kind: classifyCitationKind(reference),
  }
}

export function citationKindTitle(kind: CitationRequest["kind"]): string {
  switch (kind) {
    case "answer":
      return "Candidate answer"
    case "commit":
      return "Commit"
    case "code":
      return "Source code"
    case "resume":
      return "Resume quote"
    case "job_description":
      return "Job description"
    case "build":
      return "Build output"
    case "unknown":
      return "Evidence"
  }
}

/**
 * Resolves local-only evidence kinds (answer, resume, job_description) directly
 * from the already loaded RunDetailResponse or SessionDetailResponse instead of
 * sending them to the backend (which only accepts code, commit, and build).
 */
export function resolveLocalEvidence(
  request: CitationRequest,
  source: RunDetailResponse | SessionDetailResponse | null,
): EvidenceResponse | null {
  if (isRemoteEvidenceKind(request.kind)) return null

  if (request.kind === "answer") {
    const turnNumber =
      typeof request.reference.turn === "number"
        ? request.reference.turn
        : typeof request.reference.question === "number"
          ? request.reference.question
          : null
    const turns = source?.turns ?? []
    const matched =
      turnNumber !== null ? turns.find((t) => t.number === turnNumber) ?? turns[turnNumber - 1] : undefined
    if (matched) {
      return {
        kind: "answer",
        title: `Question ${matched.number}`,
        turn: matched.number,
        question: matched.question,
        answer: matched.answer,
        assessment: matched.assessment,
      }
    }
    if (request.reference.quote) {
      return {
        kind: "answer",
        title: request.label,
        turn: turnNumber ?? 0,
        question: "",
        answer: String(request.reference.quote),
      }
    }
    return { error: "That answer turn is not available in this record." }
  }

  if (request.kind === "resume") {
    const text = source && "resume" in source ? source.resume : ""
    const quote = typeof request.reference.quote === "string" ? request.reference.quote : ""
    if (text || quote) {
      return {
        kind: "resume",
        title: "Resume",
        text: text || quote,
        highlight_quote: quote || undefined,
      }
    }
    return { error: "No saved resume text is available for this run." }
  }

  if (request.kind === "job_description") {
    const text = source && "job_description" in source ? source.job_description : ""
    const quote = typeof request.reference.quote === "string" ? request.reference.quote : ""
    if (text || quote) {
      return {
        kind: "job_description",
        title: "Job description",
        text,
        highlight_quote: quote || undefined,
      }
    }
    return { error: "No saved job description is available for this run." }
  }

  return null
}
