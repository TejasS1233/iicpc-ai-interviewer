import { useMemo } from "react"
import { normalizeRunsList } from "../lib/runs-selectors"
import { useHealthQuery, useRunsQuery, useSessionsQuery } from "../query/queries"

export function useAppShellController() {
  const runsQuery = useRunsQuery()
  const sessionsQuery = useSessionsQuery()
  const healthQuery = useHealthQuery()

  const recentRuns = useMemo(
    () => normalizeRunsList(runsQuery.data?.runs ?? []).slice(0, 3),
    [runsQuery.data],
  )

  const activeSession = useMemo(
    () => (sessionsQuery.data?.sessions ?? []).find((s) => s.status !== "finished") ?? null,
    [sessionsQuery.data],
  )

  const workspaceOnline = healthQuery.data?.ok ?? !healthQuery.isError

  return {
    recentRuns,
    activeSession,
    workspaceOnline,
  }
}
