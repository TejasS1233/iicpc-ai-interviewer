import type { InterviewRole } from "../types/domain"

export const ROLES_BY_MODE: Record<string, readonly InterviewRole[]> = {
  copilot: ["interviewer", "viewee"],
  ai_only: ["viewee"],
}

export function rolesForMode(mode: string): readonly InterviewRole[] {
  return ROLES_BY_MODE[mode] ?? ["viewee"]
}

export function defaultRoleForMode(mode: string): InterviewRole {
  return mode === "copilot" ? "interviewer" : "viewee"
}

/** AI-only mode always uses the viewee role because the AI is the interviewer.
 * Copilot mode uses the requested role, then the saved session role, then the interviewer. */
export function resolveInterviewRole(
  mode: string,
  requested: string | null | undefined,
  saved?: string | null,
): InterviewRole {
  if (mode !== "copilot") return "viewee"
  if (requested === "interviewer" || requested === "viewee") return requested
  if (saved === "interviewer" || saved === "viewee") return saved
  return "interviewer"
}

export function roleTitle(role: InterviewRole, mode: string): string {
  if (role === "interviewer") return "Interviewer"
  return mode === "ai_only" ? "Viewee (AI asks)" : "Viewee"
}
