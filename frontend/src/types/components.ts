import type { ReactNode } from "react"
import type { EvidenceRef, EvidenceResponse } from "./api"
import type {
  CitationRequest,
  DailyActivityBucket,
  JobDescriptionCitationContext,
  NormalizedRunEntry,
  OverviewMetrics,
  OverviewRangeKey,
  PaletteItem,
  ThemeMode,
  VerdictKey,
  VerdictMixItem,
} from "./domain"

export interface BrandMarkProps {
  readonly size?: "sm" | "md"
}

export interface AppShellProps {
  readonly children?: ReactNode
}

export interface SidebarProps {
  readonly recentRuns: readonly NormalizedRunEntry[]
  readonly activeSessionId: string | null
  readonly theme: ThemeMode
  readonly onToggleTheme: () => void
  readonly onOpenPalette: () => void
}

export interface MobileNavProps {
  readonly onOpenPalette: () => void
}

export interface VerdictBadgeProps {
  readonly verdict: VerdictKey
  readonly label?: string
  readonly variant?: "dot" | "pill"
  readonly authorColor?: "violet" | "good"
}

export interface ClaimsBarProps {
  readonly verified: number
  readonly total: number
  readonly compact?: boolean
}

export interface ActivityChartCardProps {
  readonly totalCompleted: number
  readonly dateSpanLabel: string
  readonly buckets: readonly DailyActivityBucket[]
  readonly maxBucketCount: number
}

export interface VerdictMixCardProps {
  readonly totalCompleted: number
  readonly items: readonly VerdictMixItem[]
}

export interface RecentInterviewsProps {
  readonly runs: readonly NormalizedRunEntry[]
  readonly onOpenRun: (runId: string) => void
  readonly onViewAll: () => void
}

export interface OverviewViewProps {
  readonly range: OverviewRangeKey
  readonly onChangeRange: (range: OverviewRangeKey) => void
  readonly metrics: OverviewMetrics | null
  readonly status: "loading" | "error" | "empty" | "populated"
  readonly errorMessage: string | null
  readonly onRetry: () => void
  readonly onOpenRun: (runId: string) => void
  readonly onStartNew: () => void
  readonly onViewAllRuns: () => void
}

export interface PaletteIconProps {
  readonly kind: PaletteItem["icon"]
}

export interface CommandPaletteProps {
  readonly open: boolean
  readonly query: string
  readonly items: readonly PaletteItem[]
  readonly activeIndex: number
  readonly onClose: () => void
  readonly onQueryChange: (query: string) => void
  readonly onSelectIndex: (index: number) => void
  readonly onSelectItem: (item: PaletteItem) => void
}

export interface CitationModalProps {
  readonly open: boolean
  readonly request: CitationRequest | null
  readonly showContext: boolean
  readonly showFullDocument?: boolean
  readonly jobDescriptionContext?: JobDescriptionCitationContext | null
  readonly evidence: EvidenceResponse | null
  readonly isLoading: boolean
  readonly errorMessage: string | null
  readonly onToggleContext: () => void
  readonly onToggleFullDocument?: () => void
  readonly onClose: () => void
}

export interface JobDescriptionCitationViewProps {
  readonly context: JobDescriptionCitationContext
  readonly fullText: string
  readonly showFullDocument: boolean
  readonly onToggleFullDocument: () => void
}

export interface EvidenceChipProps {
  readonly reference: EvidenceRef
  readonly label?: string
  readonly onClick: (reference: EvidenceRef) => void
}

export interface SkillGaugeProps {
  readonly label: string
  readonly level: number | null
  readonly max?: number
  readonly sourceLabel?: string
  readonly onSourceClick?: () => void
}

export interface EmptyStateProps {
  readonly title: string
  readonly description: string
  readonly actionLabel?: string
  readonly onAction?: () => void
  readonly secondaryLabel?: string
  readonly onSecondary?: () => void
}

export interface PaletteGroup {
  readonly name: string
  readonly entries: Array<{ readonly item: PaletteItem; readonly flatIndex: number }>
}

export interface VerdictArcSegment {
  readonly key: VerdictMixItem["key"]
  readonly strokeDasharray: string
  readonly strokeDashoffset: number
  readonly color: string
  readonly nextOffset: number
}

export interface LevelMeterProps {
  readonly level: number | null
  readonly size?: "sm" | "lg"
  readonly labelVariant?: "number" | "level"
}

export interface CompareRuleItem {
  readonly order: number
  readonly title: string
  readonly detail: string
}

export interface SettingsTextItem {
  readonly title: string
  readonly description: string
}

export interface SettingsDocItem {
  readonly path: string
  readonly label: string
}
