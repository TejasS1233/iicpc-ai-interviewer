import type { VerdictKey } from "../types/domain"

export function normalizeVerdictKey(raw: string | null | undefined): VerdictKey {
  const value = (raw ?? "").trim().toLowerCase().replace(/[\s-]+/g, "_")
  if (!value) return "unknown"
  if (value === "author" || value === "likely_author" || value === "verified_author") {
    return "author"
  }
  if (value === "not_author" || value === "unlikely_author" || value === "non_author") {
    return "not_author"
  }
  if (value === "inconclusive" || value === "unclear" || value === "mixed") {
    return "inconclusive"
  }
  return "unknown"
}

export function formatVerdictLabel(verdict: VerdictKey, rawFallback?: string): string {
  switch (verdict) {
    case "author":
      return "Author"
    case "inconclusive":
      return "Inconclusive"
    case "not_author":
      return "Not author"
    case "unknown":
      return rawFallback?.trim() || "Pending"
  }
}

export function formatModeLabel(mode: string | null | undefined): string {
  const value = (mode ?? "").trim().toLowerCase()
  if (value === "copilot") return "Copilot"
  if (value === "ai_only" || value === "auto" || value === "autonomous") return "AI only"
  return mode?.trim() || "Standard"
}
