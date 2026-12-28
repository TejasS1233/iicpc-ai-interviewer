import type { EvidenceRef } from "../types/api"

export const metaKeys = {
  all: ["meta"] as const,
  detail: () => [...metaKeys.all, "detail"] as const,
  health: () => [...metaKeys.all, "health"] as const,
  cache: () => [...metaKeys.all, "cache"] as const,
}

export const runsKeys = {
  all: ["runs"] as const,
  lists: () => [...runsKeys.all, "list"] as const,
  detail: (runId: string) => [...runsKeys.all, "detail", runId] as const,
  evidence: (runId: string, reference: EvidenceRef) =>
    [...runsKeys.all, "evidence", runId, reference] as const,
}

export const sessionsKeys = {
  all: ["sessions"] as const,
  lists: () => [...sessionsKeys.all, "list"] as const,
  detail: (sessionId: string) => [...sessionsKeys.all, "detail", sessionId] as const,
  evidence: (sessionId: string, reference: EvidenceRef) =>
    [...sessionsKeys.all, "evidence", sessionId, reference] as const,
}
