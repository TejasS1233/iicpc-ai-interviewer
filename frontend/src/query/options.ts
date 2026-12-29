import { queryOptions } from "@tanstack/react-query"
import { fetchCacheStats, fetchHealth, fetchMeta } from "../api/meta"
import { fetchRunDetail, fetchRunEvidence, fetchRuns } from "../api/runs"
import { fetchSessionDetail, fetchSessionEvidence, fetchSessions } from "../api/sessions"
import type { EvidenceRef } from "../types/api"
import { metaKeys, runsKeys, sessionsKeys } from "./keys"

export const metaQueryOptions = () =>
  queryOptions({
    queryKey: metaKeys.detail(),
    queryFn: ({ signal }) => fetchMeta({ signal }),
    staleTime: 60_000,
  })

export const healthQueryOptions = () =>
  queryOptions({
    queryKey: metaKeys.health(),
    queryFn: ({ signal }) => fetchHealth({ signal }),
    staleTime: 30_000,
  })

export const cacheStatsQueryOptions = () =>
  queryOptions({
    queryKey: metaKeys.cache(),
    queryFn: ({ signal }) => fetchCacheStats({ signal }),
    staleTime: 10_000,
  })

export const runsListQueryOptions = () =>
  queryOptions({
    queryKey: runsKeys.lists(),
    queryFn: ({ signal }) => fetchRuns({ signal }),
    staleTime: 10_000,
  })

export const runDetailQueryOptions = (runId: string) =>
  queryOptions({
    queryKey: runsKeys.detail(runId),
    queryFn: ({ signal }) => fetchRunDetail(runId, { signal }),
    enabled: Boolean(runId),
    staleTime: 30_000,
  })

export const runEvidenceQueryOptions = (runId: string, reference: EvidenceRef) =>
  queryOptions({
    queryKey: runsKeys.evidence(runId, reference),
    queryFn: ({ signal }) => fetchRunEvidence(runId, reference, { signal }),
    enabled: Boolean(runId),
    staleTime: 60_000,
  })

export const sessionsListQueryOptions = () =>
  queryOptions({
    queryKey: sessionsKeys.lists(),
    queryFn: ({ signal }) => fetchSessions({ signal }),
    staleTime: 5_000,
  })

export const sessionDetailQueryOptions = (sessionId: string) =>
  queryOptions({
    queryKey: sessionsKeys.detail(sessionId),
    queryFn: ({ signal }) => fetchSessionDetail(sessionId, { signal }),
    enabled: Boolean(sessionId),
    staleTime: 0,
    refetchInterval: (query) => (query.state.data?.status === "finished" ? false : 1500),
  })

export const sessionEvidenceQueryOptions = (sessionId: string, reference: EvidenceRef) =>
  queryOptions({
    queryKey: sessionsKeys.evidence(sessionId, reference),
    queryFn: ({ signal }) => fetchSessionEvidence(sessionId, reference, { signal }),
    enabled: Boolean(sessionId),
    staleTime: 60_000,
  })
