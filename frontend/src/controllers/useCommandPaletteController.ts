import { useCallback, useEffect, useMemo, useReducer } from "react"
import { useNavigate } from "react-router-dom"
import { normalizeRunsList } from "../lib/runs-selectors"
import {
  createInitialCommandPaletteState,
  transitionCommandPalette,
} from "../machines/command-palette"
import { useRunsQuery, useSessionsQuery } from "../query/queries"
import type { PaletteItem } from "../types/domain"
import type { CommandPaletteEvent } from "../types/machines"

function paletteReducer(
  state: ReturnType<typeof createInitialCommandPaletteState>,
  event: CommandPaletteEvent,
) {
  return transitionCommandPalette(state, event).state
}

export function useCommandPaletteController(onToggleTheme: () => void) {
  const [state, dispatch] = useReducer(
    paletteReducer,
    undefined,
    createInitialCommandPaletteState,
  )
  const navigate = useNavigate()
  const runsQuery = useRunsQuery()
  const sessionsQuery = useSessionsQuery()

  const allItems = useMemo<PaletteItem[]>(() => {
    const base: PaletteItem[] = [
      {
        id: "page-overview",
        group: "Pages",
        label: "Overview",
        subtitle: "Workspace activity and recent interviews",
        hash: "/",
        icon: "overview",
      },
      {
        id: "page-new",
        group: "Pages",
        label: "New interview",
        subtitle: "Upload resume, job description, and repositories",
        hash: "/new",
        icon: "new",
      },
      {
        id: "page-runs",
        group: "Pages",
        label: "Runs",
        subtitle: "Browse saved interview reports",
        hash: "/runs",
        icon: "runs",
      },
      {
        id: "page-compare",
        group: "Pages",
        label: "Compare",
        subtitle: "Rank candidates side by side",
        hash: "/compare",
        icon: "compare",
      },
      {
        id: "page-settings",
        group: "Pages",
        label: "Help & settings",
        subtitle: "Workspace info, scoring rules, and limits",
        hash: "/help",
        icon: "settings",
      },
      {
        id: "action-theme",
        group: "Actions",
        label: "Toggle appearance",
        subtitle: "Switch between dark and light theme",
        hash: "",
        icon: "theme",
        action: onToggleTheme,
      },
    ]

    const sessions = (sessionsQuery.data?.sessions ?? []).filter((s) => s.status !== "finished")
    for (const s of sessions.slice(0, 3)) {
      base.push({
        id: `session-${s.id}`,
        group: "Active",
        label: s.candidate || "Open interview",
        subtitle: `Resume interview · ${s.turns} turns`,
        hash: `/interview/${encodeURIComponent(s.id)}`,
        icon: "session",
      })
    }

    const runs = normalizeRunsList(runsQuery.data?.runs ?? [])
    for (const run of runs.slice(0, 8)) {
      base.push({
        id: `run-${run.id}`,
        group: "Recent runs",
        label: run.name,
        subtitle: `${run.verdictLabel} · ${run.role}`,
        hash: `/report/${encodeURIComponent(run.id)}`,
        icon: "run",
      })
    }

    return base
  }, [runsQuery.data, sessionsQuery.data, onToggleTheme])

  const filteredItems = useMemo(() => {
    const q = state.query.trim().toLowerCase()
    if (!q) return allItems
    return allItems.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.subtitle.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    )
  }, [allItems, state.query])

  const openPalette = useCallback(() => dispatch({ type: "OPEN" }), [])
  const closePalette = useCallback(() => dispatch({ type: "CLOSE" }), [])
  const togglePalette = useCallback(() => dispatch({ type: "TOGGLE" }), [])
  const setQuery = useCallback((query: string) => dispatch({ type: "SET_QUERY", query }), [])
  const setIndex = useCallback(
    (index: number) => dispatch({ type: "SET_INDEX", index, count: filteredItems.length }),
    [filteredItems.length],
  )
  const selectItem = useCallback(
    (item: PaletteItem) => {
      dispatch({ type: "CLOSE" })
      if (item.action) {
        item.action()
      } else if (item.hash) {
        navigate(item.hash)
      }
    },
    [navigate],
  )

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault()
        dispatch({ type: "TOGGLE" })
        return
      }
      if (state.status !== "open") return
      if (event.key === "Escape") {
        event.preventDefault()
        dispatch({ type: "CLOSE" })
      } else if (event.key === "ArrowDown") {
        event.preventDefault()
        dispatch({ type: "MOVE_SELECTION", delta: 1, count: filteredItems.length })
      } else if (event.key === "ArrowUp") {
        event.preventDefault()
        dispatch({ type: "MOVE_SELECTION", delta: -1, count: filteredItems.length })
      } else if (event.key === "Enter" && filteredItems[state.activeIndex]) {
        event.preventDefault()
        selectItem(filteredItems[state.activeIndex])
      }
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [state.status, state.activeIndex, filteredItems, selectItem])

  return {
    open: state.status === "open",
    query: state.query,
    activeIndex: state.activeIndex,
    items: filteredItems,
    openPalette,
    closePalette,
    togglePalette,
    setQuery,
    setIndex,
    selectItem,
  }
}
