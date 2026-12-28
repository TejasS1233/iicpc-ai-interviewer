import type { ReportDto, SessionDetailResponse } from "../types/api"
import type { InterviewSavedSummary } from "../types/domain"

/**
 * Pure selector computing the real totals shown on the Interview saved screen.
 * Never uses sample constants; always reflects actual submitted turns and report/brief data.
 */
export function selectInterviewSavedSummary(
  session: SessionDetailResponse,
  finishedReport?: ReportDto,
): InterviewSavedSummary {
  const turns = session.turns ?? []
  const answersGraded = turns.length

  const areaSet = new Set<string>()
  const turnProjectSet = new Set<string>()
  for (const turn of turns) {
    const area = typeof turn.area === "string" ? turn.area.trim().toLowerCase() : ""
    if (area) areaSet.add(area)
    const proj = typeof turn.project === "string" ? turn.project.trim().toLowerCase() : ""
    if (proj) turnProjectSet.add(proj)
  }

  const report = finishedReport ?? session.report
  const reportProjects = Array.isArray(report?.projects) ? report.projects : []
  const briefProjects = Array.isArray(session.brief?.projects) ? session.brief.projects : []

  const projectSet = new Set<string>()
  for (const p of reportProjects) {
    if (p?.name) projectSet.add(p.name.trim().toLowerCase())
  }
  if (projectSet.size === 0) {
    for (const p of briefProjects) {
      if (p?.name) projectSet.add(p.name.trim().toLowerCase())
    }
  }
  if (projectSet.size === 0) {
    for (const name of turnProjectSet) {
      projectSet.add(name)
    }
  }

  const maxQuestions = session.max_questions || 10
  return {
    answersGraded,
    areasCovered: areaSet.size,
    projectsReviewed: projectSet.size,
    endedEarly: answersGraded < maxQuestions,
  }
}
