import { useCallback, useEffect, useReducer } from "react"
import { createInitialThemeState, transitionTheme } from "../machines/theme"
import type { ThemeMode } from "../types/domain"
import type { ThemeMachineEvent } from "../types/machines"

const STORAGE_KEY = "evident-theme"
const THEME_EVENT = "evident-theme-change"

function readStoredTheme(): ThemeMode {
  try {
    const val = window.localStorage.getItem(STORAGE_KEY)
    return val === "light" ? "light" : "dark"
  } catch {
    return "dark"
  }
}

function themeReducer(state: ReturnType<typeof createInitialThemeState>, event: ThemeMachineEvent) {
  return transitionTheme(state, event).state
}

export function useThemeController() {
  const [state, dispatch] = useReducer(themeReducer, undefined, () =>
    createInitialThemeState(readStoredTheme()),
  )

  useEffect(() => {
    const root = document.documentElement
    root.classList.toggle("dark", state.mode === "dark")
    root.dataset.theme = state.mode
    try {
      window.localStorage.setItem(STORAGE_KEY, state.mode)
    } catch {
      // ignore storage quota errors in private browsing
    }
  }, [state.mode])

  useEffect(() => {
    const handleSync = (event: Event) => {
      const next = (event as CustomEvent<ThemeMode>).detail
      if (next === "dark" || next === "light") {
        dispatch({ type: "SET", mode: next })
      }
    }
    window.addEventListener(THEME_EVENT, handleSync)
    return () => window.removeEventListener(THEME_EVENT, handleSync)
  }, [])

  const setTheme = useCallback((mode: ThemeMode) => {
    dispatch({ type: "SET", mode })
    window.dispatchEvent(new CustomEvent<ThemeMode>(THEME_EVENT, { detail: mode }))
  }, [])

  const toggleTheme = useCallback(() => {
    const next: ThemeMode = state.mode === "dark" ? "light" : "dark"
    setTheme(next)
  }, [setTheme, state.mode])

  return {
    theme: state.mode,
    toggleTheme,
    setTheme,
  }
}
