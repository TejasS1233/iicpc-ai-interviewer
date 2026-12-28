import type { JobRequirementDto } from "../types/api"

/**
 * Removes empty parentheses artifacts such as "browser game ( )" returned by the parser.
 */
export function cleanProjectDescriptor(raw: unknown): string {
  if (typeof raw !== "string") return ""
  return raw
    .replace(/\(\s*[,;/|·-]*\s*\)/g, "")
    .replace(/\s+/g, " ")
    .trim()
}

export function extractResumeProjectMeta(proj: Record<string, unknown>, index: number): {
  readonly name: string
  readonly subtitle: string
  readonly primaryTech: string
  readonly dotClass: string
} {
  const name = String(proj.name ?? proj.title ?? `Project ${index + 1}`)
  const descriptor = cleanProjectDescriptor(proj.descriptor)
  const summary = cleanProjectDescriptor(proj.summary ?? proj.description)
  const claims = Array.isArray(proj.claims) ? proj.claims : []
  const firstClaim =
    claims.length > 0 && claims[0] && typeof claims[0] === "object"
      ? cleanProjectDescriptor((claims[0] as Record<string, unknown>).text)
      : ""
  const subtitle = descriptor || summary || firstClaim

  const techs = Array.isArray(proj.technologies) ? proj.technologies : []
  const rawTech =
    typeof techs[0] === "string"
      ? techs[0].trim()
      : String(proj.language ?? proj.stack ?? "").trim()
  const lower = rawTech.toLowerCase()
  const primaryTech =
    lower === "javascript"
      ? "JavaScript"
      : lower === "typescript"
        ? "TypeScript"
        : lower === "python"
          ? "Python"
          : rawTech
            ? rawTech.charAt(0).toUpperCase() + rawTech.slice(1)
            : ""

  const dotClass =
    lower === "javascript" || lower === "js"
      ? "bg-[#e6b647]"
      : lower === "python" || lower === "py"
        ? "bg-[#5694e0]"
        : lower === "typescript" || lower === "ts"
          ? "bg-[#4f8ad4]"
          : "bg-ev-violet"

  return { name, subtitle, primaryTech, dotClass }
}

/**
 * Filters out only the informational "extracted N non-project item(s)" diagnostic
 * while preserving all real parser warnings.
 */
export function filterSetupWarnings(warnings: readonly string[]): string[] {
  return warnings.filter(
    (w) => !/^extracted\s+\d+\s+non-project\s+item\(s\)/i.test(w.trim()),
  )
}

export function splitRequirement(text: string): {
  readonly heading: string | null
  readonly detail: string
} {
  const cleaned = text.replace(/^\s*[-*+]\s+/, "").trim()
  const colonIdx = cleaned.indexOf(":")
  if (colonIdx > 0 && colonIdx <= 42) {
    const heading = cleaned.slice(0, colonIdx).trim()
    const detail = cleaned.slice(colonIdx + 1).trim()
    if (heading && detail) return { heading, detail }
  }
  return { heading: null, detail: cleaned }
}

export function groupJobRequirements(requirements: readonly JobRequirementDto[]): {
  readonly required: readonly JobRequirementDto[]
  readonly preferred: readonly JobRequirementDto[]
} {
  const required: JobRequirementDto[] = []
  const preferred: JobRequirementDto[] = []
  for (const req of requirements) {
    const cat = String(req.category ?? req.kind ?? "").trim().toLowerCase()
    if (cat === "preferred" || cat.includes("prefer") || cat.includes("nice") || cat.includes("bonus")) {
      preferred.push(req)
    } else {
      required.push(req)
    }
  }
  return { required, preferred }
}

export { extractRoleSubtitle as extractJobSubtitleFromPreview } from "./job-description"
