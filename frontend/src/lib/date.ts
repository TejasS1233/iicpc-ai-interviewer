import type { OverviewRangeKey } from "../types/domain"

const MS_PER_DAY = 24 * 60 * 60 * 1000

const MONTH_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const

export function parseIsoTimestamp(raw: string): number | null {
  if (!raw || typeof raw !== "string") return null
  const ms = Date.parse(raw)
  return Number.isFinite(ms) ? ms : null
}

export function localDateKey(ms: number): string {
  const d = new Date(ms)
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, "0")
  const day = String(d.getDate()).padStart(2, "0")
  return `${y}-${m}-${day}`
}

export function startOfLocalDayMs(ms: number): number {
  const d = new Date(ms)
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

export function formatShortDateSpan(startMs: number, endMs: number): string {
  const s = new Date(startMs)
  const e = new Date(endMs)
  const sMonth = MONTH_SHORT[s.getMonth()]
  const eMonth = MONTH_SHORT[e.getMonth()]
  if (s.getFullYear() === e.getFullYear() && s.getMonth() === e.getMonth()) {
    return `${sMonth} ${s.getDate()} – ${e.getDate()}`
  }
  return `${sMonth} ${s.getDate()} – ${eMonth} ${e.getDate()}`
}

export function formatRelativeCompleted(ms: number | null, nowMs: number = Date.now()): string {
  if (ms === null) return "—"
  const d = new Date(ms)
  const todayStart = startOfLocalDayMs(nowMs)
  const itemStart = startOfLocalDayMs(ms)
  const diffDays = Math.round((todayStart - itemStart) / MS_PER_DAY)
  const hh = String(d.getHours()).padStart(2, "0")
  const mm = String(d.getMinutes()).padStart(2, "0")
  if (diffDays === 0) return `Today, ${hh}:${mm}`
  if (diffDays === 1) return `Yesterday, ${hh}:${mm}`
  const month = MONTH_SHORT[d.getMonth()]
  if (d.getFullYear() === new Date(nowMs).getFullYear()) {
    return `${month} ${d.getDate()}, ${hh}:${mm}`
  }
  return `${month} ${d.getDate()}, ${d.getFullYear()}`
}

export function formatFullDate(ms: number | null): string {
  if (ms === null) return "—"
  const d = new Date(ms)
  return `${MONTH_SHORT[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`
}

export function formatDuration(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "—"
  const total = Math.floor(seconds)
  const m = Math.floor(total / 60)
  const s = total % 60
  if (m === 0) return `${s}s`
  return `${m}m ${String(s).padStart(2, "0")}s`
}

export function rangeDays(range: OverviewRangeKey): number | null {
  switch (range) {
    case "7d":
      return 7
    case "14d":
      return 14
    case "30d":
      return 30
    case "all":
      return null
  }
}

export function rangeLabel(range: OverviewRangeKey): string {
  switch (range) {
    case "7d":
      return "Last 7 days"
    case "14d":
      return "Last 14 days"
    case "30d":
      return "Last 30 days"
    case "all":
      return "All time"
  }
}

export function dayMs(): number {
  return MS_PER_DAY
}
