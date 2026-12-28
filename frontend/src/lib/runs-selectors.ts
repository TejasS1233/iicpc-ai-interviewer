import type { RunListEntryDto } from "../types/api"
import type {
  DailyActivityBucket,
  NormalizedRunEntry,
  OverviewMetrics,
  OverviewRangeKey,
  VerdictMixItem,
} from "../types/domain"
import type { RunsFilterState } from "../types/machines"
import {
  dayMs,
  formatShortDateSpan,
  localDateKey,
  parseIsoTimestamp,
  rangeDays,
  rangeLabel,
  startOfLocalDayMs,
} from "./date"
import { formatVerdictLabel, normalizeVerdictKey } from "./verdict"

export function normalizeRunEntry(dto: RunListEntryDto): NormalizedRunEntry {
  const verdictKey = normalizeVerdictKey(dto.verdict)
  const verifiedClaims = dto.claims?.verified ?? 0
  const contradictedClaims = dto.claims?.contradicted ?? 0
  const unverifiableClaims = dto.claims?.unverifiable ?? 0
  const totalClaims = verifiedClaims + contradictedClaims + unverifiableClaims
  return {
    raw: dto,
    id: dto.id,
    origin: dto.origin,
    name: dto.name || dto.candidate || dto.id,
    candidate: dto.candidate || dto.name || dto.id,
    role: dto.role || "General engineering",
    mode: dto.mode || "",
    createdIso: dto.created,
    createdMs: parseIsoTimestamp(dto.created),
    verdictKey,
    verdictLabel: formatVerdictLabel(verdictKey, dto.verdict),
    summary: dto.summary || "",
    turns: dto.turns ?? 0,
    verifiedClaims,
    contradictedClaims,
    unverifiableClaims,
    totalClaims,
    jobFitAssessed: dto.job_fit_assessed ?? 0,
    jobFitTotal: dto.job_fit_total ?? 0,
  }
}

export function normalizeRunsList(dtos: readonly RunListEntryDto[]): NormalizedRunEntry[] {
  return dtos.map(normalizeRunEntry).sort((a, b) => {
    const am = a.createdMs ?? 0
    const bm = b.createdMs ?? 0
    if (bm !== am) return bm - am
    return a.id.localeCompare(b.id)
  })
}

export function selectOverviewMetrics(
  runs: readonly NormalizedRunEntry[],
  range: OverviewRangeKey,
  nowMs: number = Date.now(),
): OverviewMetrics {
  const days = rangeDays(range)
  const todayStart = startOfLocalDayMs(nowMs)
  const bucketCount = days ?? 14
  const startDayMs = todayStart - (bucketCount - 1) * dayMs()

  const filtered =
    days === null
      ? runs
      : runs.filter((run) => run.createdMs !== null && run.createdMs >= startDayMs)

  // Activity buckets anchored to the latest window end (today)
  const countsByDate = new Map<string, number>()
  for (const run of filtered) {
    if (run.createdMs === null) continue
    const key = localDateKey(run.createdMs)
    countsByDate.set(key, (countsByDate.get(key) ?? 0) + 1)
  }

  const dailyBuckets: DailyActivityBucket[] = []
  let maxBucketCount = 0
  for (let i = 0; i < bucketCount; i++) {
    const ms = startDayMs + i * dayMs()
    const dateKey = localDateKey(ms)
    const count = countsByDate.get(dateKey) ?? 0
    if (count > maxBucketCount) maxBucketCount = count
    const d = new Date(ms)
    dailyBuckets.push({
      dateKey,
      dayLabel: String(d.getDate()),
      count,
      isLatest: i === bucketCount - 1,
    })
  }

  let authorCount = 0
  let inconclusiveCount = 0
  let notAuthorCount = 0
  for (const run of filtered) {
    if (run.verdictKey === "author") authorCount += 1
    else if (run.verdictKey === "inconclusive") inconclusiveCount += 1
    else if (run.verdictKey === "not_author") notAuthorCount += 1
  }

  const totalCompleted = filtered.length
  const pct = (count: number) => (totalCompleted === 0 ? 0 : Math.round((count / totalCompleted) * 100))

  const verdictMix: VerdictMixItem[] = [
    { key: "author", label: "Author", count: authorCount, percentage: pct(authorCount) },
    {
      key: "inconclusive",
      label: "Inconclusive",
      count: inconclusiveCount,
      percentage: pct(inconclusiveCount),
    },
    {
      key: "not_author",
      label: "Not author",
      count: notAuthorCount,
      percentage: pct(notAuthorCount),
    },
  ]

  const dateSpanLabel =
    days === null ? "All saved runs" : formatShortDateSpan(startDayMs, todayStart)

  return {
    rangeKey: range,
    rangeLabel: rangeLabel(range),
    dateSpanLabel,
    totalCompleted,
    dailyBuckets,
    maxBucketCount,
    verdictMix,
    recentRuns: filtered.slice(0, 5),
  }
}

export function filterRuns(
  runs: readonly NormalizedRunEntry[],
  filter: RunsFilterState,
): NormalizedRunEntry[] {
  const q = filter.query.trim().toLowerCase()
  return runs.filter((run) => {
    if (filter.verdict !== "all" && run.verdictKey !== filter.verdict) return false
    if (filter.origin !== "all" && run.origin !== filter.origin) return false
    if (filter.candidate !== "all" && run.candidate !== filter.candidate) return false
    if (q) {
      const hay = `${run.name} ${run.candidate} ${run.role} ${run.id} ${run.verdictLabel}`.toLowerCase()
      if (!hay.includes(q)) return false
    }
    return true
  })
}

export function extractUniqueCandidates(runs: readonly NormalizedRunEntry[]): string[] {
  const set = new Set<string>()
  for (const run of runs) {
    if (run.candidate) set.add(run.candidate)
  }
  return Array.from(set).sort((a, b) => a.localeCompare(b))
}

export function countRunsByVerdict(runs: readonly NormalizedRunEntry[]): {
  readonly all: number
  readonly author: number
  readonly inconclusive: number
  readonly not_author: number
} {
  let author = 0
  let inconclusive = 0
  let not_author = 0
  for (const run of runs) {
    if (run.verdictKey === "author") author += 1
    else if (run.verdictKey === "inconclusive") inconclusive += 1
    else if (run.verdictKey === "not_author") not_author += 1
  }
  return { all: runs.length, author, inconclusive, not_author }
}
