import { useQuery } from "@tanstack/react-query"
import type { EvidenceRef } from "../types/api"
import {
  cacheStatsQueryOptions,
  healthQueryOptions,
  metaQueryOptions,
  runDetailQueryOptions,
  runEvidenceQueryOptions,
  runsListQueryOptions,
  sessionDetailQueryOptions,
  sessionEvidenceQueryOptions,
  sessionsListQueryOptions,
} from "./options"

export function useMetaQuery() {
  return useQuery(metaQueryOptions())
}

export function useHealthQuery() {
  return useQuery(healthQueryOptions())
}

export function useCacheStatsQuery() {
  return useQuery(cacheStatsQueryOptions())
}

export function useRunsQuery() {
  return useQuery(runsListQueryOptions())
}

export function useRunDetailQuery(runId: string) {
  return useQuery(runDetailQueryOptions(runId))
}

export function useEvidenceQuery(
  scope: "run" | "session",
  id: string,
  reference: EvidenceRef | null,
) {
  const enabled = Boolean(id && reference)
  const runQuery = useQuery({
    ...runEvidenceQueryOptions(id, reference ?? {}),
    enabled: enabled && scope === "run",
  })
  const sessionQuery = useQuery({
    ...sessionEvidenceQueryOptions(id, reference ?? {}),
    enabled: enabled && scope === "session",
  })
  return scope === "run" ? runQuery : sessionQuery
}

export function useSessionsQuery() {
  return useQuery(sessionsListQueryOptions())
}

export function useSessionDetailQuery(sessionId: string) {
  return useQuery(sessionDetailQueryOptions(sessionId))
}
