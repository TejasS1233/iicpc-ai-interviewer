import type { EvidenceRef, RunDetailResponse, SessionDetailResponse } from "../types/api"
import type {
  JobDescriptionCitationContext,
  SafeMarkdownBlock,
  SafeMarkdownInline,
} from "../types/domain"
import { formatFullDate, parseIsoTimestamp } from "./date"

/**
 * Strips leading markdown headings, bullets, numbering, and simple emphasis wrappers
 * so quoted requirements read cleanly without raw syntax.
 */
export function cleanMarkdownText(raw: string): string {
  return raw
    .replace(/^\s*#{1,6}\s+/, "")
    .replace(/^\s*[-*+]\s+/, "")
    .replace(/^\s*\d+[.)]\s+/, "")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/__(.+?)__/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s+/g, " ")
    .trim()
}

/**
 * Unwraps an accidental bare code fence around a saved markdown document
 * (e.g. ```markdown ... ``` or ``` ... ```).
 */
export function unwrapDocumentFence(raw: string): string {
  // Some Windows snapshots double every line break, including paragraph boundaries.
  const normalized = raw.replace(/\r\r?\n/g, "\n").trim()
  const doubled = normalized.includes("\n\n\n\n") && !/[^\n]\n[^\n]/.test(normalized)
  const trimmed = doubled ? normalized.replace(/\n\n/g, "\n") : normalized
  const match = trimmed.match(/^```(?:markdown|md|txt|text)?\s*\r?\n([\s\S]*?)\r?\n```$/i)
  if (match) return match[1].trim()
  const bareLabel = trimmed.match(/^(?:markdown|md)\s*\r?\n([\s\S]+)$/i)
  if (bareLabel) return bareLabel[1].trim()
  return trimmed
}

function parseInlineMarkdown(line: string): SafeMarkdownInline[] {
  const tokens: SafeMarkdownInline[] = []
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g
  let lastIndex = 0
  let match: RegExpExecArray | null = pattern.exec(line)
  while (match !== null) {
    if (match.index > lastIndex) {
      tokens.push({ kind: "text", value: line.slice(lastIndex, match.index) })
    }
    const raw = match[0]
    if (raw.startsWith("**") && raw.endsWith("**")) {
      tokens.push({ kind: "bold", value: raw.slice(2, -2) })
    } else if (raw.startsWith("`") && raw.endsWith("`")) {
      tokens.push({ kind: "code", value: raw.slice(1, -1) })
    } else {
      tokens.push({ kind: "text", value: raw })
    }
    lastIndex = match.index + raw.length
    match = pattern.exec(line)
  }
  if (lastIndex < line.length) {
    tokens.push({ kind: "text", value: line.slice(lastIndex) })
  }
  return tokens
}

/**
 * Safely parses a plain markdown document into structured React-renderable blocks.
 * Never produces HTML strings and never performs external fetches.
 */
export function parseSafeMarkdown(raw: string): SafeMarkdownBlock[] {
  const cleaned = unwrapDocumentFence(raw)
  if (!cleaned) return []

  const lines = cleaned.split(/\r?\n/)
  const blocks: SafeMarkdownBlock[] = []
  let listItems: SafeMarkdownInline[][] = []

  const flushList = () => {
    if (listItems.length > 0) {
      blocks.push({ kind: "list", items: listItems })
      listItems = []
    }
  }

  let paragraph: string[] = []
  const flushParagraph = () => {
    if (paragraph.length) {
      blocks.push({ kind: "paragraph", inlines: parseInlineMarkdown(paragraph.join(" ")) })
      paragraph = []
    }
  }

  for (const rawLine of lines) {
    const line = rawLine.trim()
    if (!line) {
      flushParagraph()
      flushList()
      continue
    }
    const headingMatch = line.match(/^(#{1,3})\s+(.+)$/)
    if (headingMatch) {
      flushParagraph()
      flushList()
      const level = headingMatch[1].length as 1 | 2 | 3
      blocks.push({ kind: "heading", level, inlines: parseInlineMarkdown(headingMatch[2].trim()) })
      continue
    }
    const bulletMatch = line.match(/^[-*+]\s+(.+)$/) ?? line.match(/^\d+[.)]\s+(.+)$/)
    if (bulletMatch) {
      flushParagraph()
      listItems.push(parseInlineMarkdown(bulletMatch[1].trim()))
      continue
    }
    flushList()
    // Metadata labels are separate rows even when Markdown has no blank lines.
    const metadata = /^\*\*[^*]+:\*\*/.test(line)
    if (metadata) flushParagraph()
    paragraph.push(line)
    if (metadata) flushParagraph()
  }
  flushParagraph()
  flushList()
  return blocks
}

function extractBasename(pathValue: unknown): string | null {
  if (typeof pathValue !== "string") return null
  const trimmed = pathValue.trim()
  if (!trimmed) return null
  const leaf = trimmed.split(/[\\/]/).filter(Boolean).pop() ?? ""
  return leaf || null
}

export function extractRoleSubtitle(rawDoc: string): string {
  const lines = unwrapDocumentFence(rawDoc).split("\n").filter(Boolean).slice(0, 8)
  const fields = lines.map(cleanMarkdownText)
    .filter((line) => /^(company|location|employment type|duration):\s*\S/i.test(line))
    .map((line) => line.slice(line.indexOf(":") + 1).trim())
  if (fields.length) return fields.join(" · ")
  return lines.find((line) => !/^[#*-]/.test(line) && line.length <= 120 && /[·|—]/.test(line)) ?? ""
}

export function priorityLabel(value: unknown) {
  const raw = String(value ?? "").trim()
  if (/^(preferred|nice[- ]to[- ]have|bonus|optional)\b/i.test(raw)) return "Preferred"
  if (/^(required|must[- ]have|mandatory|essential)\b/i.test(raw)) return "Required"
  return null
}

// Saved reports may omit the parser's category. Recover it only under explicit section labels.
export function documentPriorities(rawDoc: string) {
  const result = new Map<string, string>()
  let priority: string | null = null
  for (const line of unwrapDocumentFence(rawDoc).split("\n")) {
    const clean = cleanMarkdownText(line).toLowerCase()
    if (/^\s*#/.test(line)) priority = null
    if (!clean) continue
    if (/^(required|preferred|nice[- ]to[- ]have|must[- ]have|mandatory|essential|optional|bonus)(?: (?:skills|qualifications|requirements))?:?$/.test(clean)) {
      priority = priorityLabel(clean)
    } else if (priority) {
      result.set(clean, priority)
    }
  }
  return result
}

/**
 * Builds structured, sample-free context for the Frame 34 job description citation dialog.
 */
export function buildJobDescriptionCitationContext(
  reference: EvidenceRef,
  source: RunDetailResponse | SessionDetailResponse | null,
): JobDescriptionCitationContext {
  const isRun = source !== null && "report" in source && "run" in source
  const rawDoc = isRun ? source.job_description : ""
  const report = isRun ? source.report : source?.report
  const brief = source?.brief
  const jobFit = Array.isArray(report?.job_fit) ? report.job_fit : []

  const rawQuote = typeof reference.quote === "string" ? reference.quote : ""
  const cleanedQuote = cleanMarkdownText(rawQuote)

  const quoteKey = cleanedQuote.toLowerCase()
  const priorities = documentPriorities(rawDoc)
  const entries = jobFit.map((entry) => {
    const text = cleanMarkdownText(entry.requirement)
    const key = text.toLowerCase()
    const priority = priorityLabel(entry.category ?? entry.priority ?? entry.kind) ?? priorities.get(key) ?? null
    return { key, text, priority, level: entry.level }
  })
  let matchedIndex = entries.findIndex(({ key }) => key && key === quoteKey)
  if (matchedIndex < 0 && quoteKey) {
    const matches = entries.filter(({ key }) => key && (key.includes(quoteKey) || quoteKey.includes(key)))
    if (matches.length === 1) matchedIndex = entries.indexOf(matches[0])
  }
  const matched = entries[matchedIndex] ?? null
  const selectedRequirement = cleanedQuote
  const priority = matched?.priority ?? null
  const assessmentLabel =
    matched === null
      ? null
      : matched.level === null || matched.level === undefined
        ? "Not assessed"
        : `Level ${matched.level} of 4`
  const positionLabel =
    matchedIndex >= 0 && jobFit.length > 0
      ? `Requirement ${matchedIndex + 1} of ${jobFit.length}`
      : jobFit.length > 0
        ? `${jobFit.length} requirement${jobFit.length === 1 ? "" : "s"}`
        : null

  const related = entries
    .filter((entry, idx) => idx !== matchedIndex && (!priority || entry.priority === priority))
    .map((entry) => entry.text)
    .filter(Boolean)
    .slice(0, 3)

  const relatedHeading =
    priority === "Preferred"
      ? "Other preferred skills"
      : priority === "Required"
        ? "Other required skills"
        : "Other requirements"

  const documentTitle = unwrapDocumentFence(rawDoc).match(/^# +(.+)/)?.[1]
  const title =
    (documentTitle && cleanMarkdownText(documentTitle)) ||
    (typeof report?.role?.title === "string" && report.role.title.trim()) ||
    (typeof brief?.role?.title === "string" && brief.role.title.trim()) ||
    "Role requirements"

  const subtitle = extractRoleSubtitle(rawDoc)

  const basenameFromRef = extractBasename(reference.path ?? reference.file)
  const inputsJob =
    source && "meta" in source && source.meta && typeof source.meta === "object"
      ? (source.meta.inputs as Record<string, unknown> | undefined)?.job
      : source && "inputs" in source
        ? (source.inputs as Record<string, unknown> | undefined)?.job
        : undefined
  const basenameFromInputs =
    inputsJob && typeof inputsJob === "object"
      ? extractBasename((inputsJob as Record<string, unknown>).path)
      : null
  const basename = basenameFromRef ?? basenameFromInputs

  const createdRaw = isRun ? source.created : source?.created ?? ""
  const createdMs = parseIsoTimestamp(createdRaw)
  const savedDateLabel = createdMs !== null ? formatFullDate(createdMs) : null

  return {
    selectedRequirement,
    priority,
    assessmentLabel,
    positionLabel,
    relatedHeading,
    relatedRequirements: related,
    meta: {
      title,
      subtitle,
      basename,
      savedDateLabel,
    },
  }
}
