import type { RunDetailResponse, ReportRule } from "../types/api"
import { cleanMarkdownText, documentPriorities, priorityLabel, unwrapDocumentFence } from "./job-description"
import { splitRequirement } from "./setup-format"

export function capitalizeFirst(text: string): string {
  const trimmed = text.trim()
  if (!trimmed) return ""
  return trimmed[0].toUpperCase() + trimmed.slice(1)
}

export function ruleValue(rule: ReportRule) {
  const v = rule.raw_value ?? rule.threshold
  if (typeof v === "number" && /coverage|share/i.test(rule.name)) return Math.round(v*100)+"%"
  if (typeof v === "object") return JSON.stringify(v)
  return String(v ?? "—")
}

export function selectReport(data: RunDetailResponse) {
  const { report, brief, meta, job_description: doc } = data
  const priorities = documentPriorities(doc || "")
  const requirements = (report.job_fit ?? []).map(item => {
    const text = cleanMarkdownText(item.requirement)
    return { ...item, ...splitRequirement(text),
      priority: priorityLabel(item.category ?? item.priority ?? item.kind) ?? priorities.get(text.toLowerCase()) ?? "—" }
  })
  const projects = (brief.projects ?? []).map((p,i) => {
    const result = report.projects?.find(r => r.name === p.name)
    const claims = (p.claims ?? []).map((c,j) => ({ ...c, id: i+"-"+j, number:j+1, project:p.name }))
    const lang = p.language || p.overview?.match(/Languages:\s*([\w+#.-]+)/i)?.[1] || result?.language
    return { name:p.name, claims, verified:claims.filter(c=>c.status === "verified").length,
      verdict: result?.verdict, language:lang?.toLowerCase()==="javascript" ? "JavaScript" : lang ? lang[0].toUpperCase()+lang.slice(1) : "—",
      commits:p.metrics?.commit_shape?.commits ?? p.commits ?? result?.commits,
      tests:p.metrics?.tests?.test_functions ?? p.tests ?? result?.tests }
  })
  for (const p of report.projects ?? []) {
    if (!projects.some(row => row.name === p.name)) projects.push({name:p.name,claims:[],verified:p.verified ?? 0, verdict:p.verdict,language:p.language ?? "—",commits:p.commits,tests:p.tests})
  }
  const rules = (report.heuristics ?? []).map((rule,index) => ({
    ...rule,index,section: /commit|test functions|repository/i.test(rule.name) ? "Repositories" :
      /rubric|code identifiers|claims|probe/i.test(rule.name) ? "Scoring rules" : "Methods"
  }))
  const reader = report.methods?.grounded_reader as { enabled?: boolean; warnings?: string[] } | undefined
  const seconds = Math.round((Date.parse(String(meta?.finished))-Date.parse(String(meta?.created)))/1000)
  const title = unwrapDocumentFence(doc || "").match(/^# +(.+)/)?.[1]
  const cert = report.report_certificate_summary
  const valid = cert?.present !== false && typeof cert?.valid === "boolean" ? cert.valid : null
  const unlinkedProjects = (brief.resume_projects ?? [])
    .filter((rp) => !rp.repo && rp.name && !projects.some((p) => p.name === rp.name))
    .map((rp) => ({
      name: rp.name || "Untitled project",
      descriptor: (rp.descriptor ?? "").replace(/\(\s*\)/g, "").trim(),
      dates: rp.dates ?? "",
      claims: rp.claims ?? [],
    }))
  const unlinkedClaimsCount = unlinkedProjects.reduce((sum, rp) => sum + rp.claims.length, 0)
  const turns = data.turns ?? []
  const jobFitTurnsCount = turns.filter((t) => t.area === "job_fit").length
  const skillAttemptCounts = {
    ownership: turns.filter((t) => t.area === "ownership").length,
    understanding: turns.filter((t) => t.area === "understanding").length,
    design_reasoning: turns.filter((t) => t.area === "design_reasoning").length,
  }
  const hasAnySkillLevel = ["ownership", "understanding", "design_reasoning"].some(
    (key) => typeof report.skills?.[key]?.level === "number",
  )

  return {
    projects,
    unlinkedProjects,
    unlinkedClaimsCount,
    jobFitTurnsCount,
    skillAttemptCounts,
    hasAnySkillLevel,
    claims: projects.flatMap((p) => p.claims),
    requirements,
    assessed: requirements.filter((r) => typeof r.level === "number"),
    rules,
    reader,
    valid,
    duration: seconds > 0 ? Math.floor(seconds / 60) + "m " + (seconds % 60) + "s" : "",
    title: title ? cleanMarkdownText(title) : report.role?.title || brief.role?.title || "General engineering",
  }
}
