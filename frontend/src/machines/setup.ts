import type { RepoInputDto, ResumeParseResponse } from "../types/api"
import type { SetupDraft } from "../types/domain"
import type { RepoDraftForm, SetupMachineEvent, SetupMachineState, TransitionOutcome } from "../types/machines"

const NON_REPO_LINK = /(?:mailto:|linkedin\.com|twitter\.com|x\.com|facebook\.com|instagram\.com|wa\.me|t\.me)/i

function repoNameFromUrl(url: string): string {
  const leaf = url.trim().replace(/[?#].*$/, "").replace(/[\\/]+$/, "").split("/").pop() ?? ""
  return leaf.endsWith(".git") ? leaf.slice(0, -4) : leaf
}

function normalizeLink(url: string): string {
  return url.trim().replace(/[?#].*$/, "").replace(/\.git$/i, "").replace(/\/+$/, "").toLowerCase()
}

function looksLikeRepoLink(url: string): boolean {
  if (!/^(https?:\/\/|ssh:\/\/|git:\/\/|git@)/i.test(url.trim())) return false
  if (NON_REPO_LINK.test(url)) return false
  // owner/repo or a bare repo name on a git host. A profile link has one segment.
  const cleaned = url.trim()
  if (/^git@/i.test(cleaned)) {
    const after = cleaned.split(":").slice(1).join(":")
    return after.split("/").filter(Boolean).length >= 2
  }
  try {
    const parsedUrl = new URL(cleaned)
    return parsedUrl.pathname.split("/").filter(Boolean).length >= 2
  } catch {
    return false
  }
}

const CODE_HOST = /(?:^|\.)(?:github\.com|gitlab\.com|bitbucket\.org|codeberg\.org|sr\.ht|git\.sr\.ht)$/i

function looksLikeProjectRepo(url: string): boolean {
  if (!looksLikeRepoLink(url)) return false
  try {
    const host = new URL(url.trim()).hostname.toLowerCase()
    if (CODE_HOST.test(host)) return true
  } catch {
    return false
  }
  // Non-code hosts are only treated as repositories when both path segments
  // are plain names (no account/verify/certificate routes).
  const path = new URL(url.trim()).pathname.split("/").filter(Boolean)
  return path.length >= 2 && path.length <= 3 && !/(?:account|accomplishments|verify|certificate|certificates|certification|specialization|learn|course|courses)/i.test(url)
}

/** Repository links attached to resume projects. Header, certificate and
 * upstream contribution links are deliberately left out: they are not the
 * candidate's own repositories and must not be probed as if they were. */
export function reposFromResume(parsed: ResumeParseResponse | null): RepoInputDto[] {
  if (!parsed) return []
  const seen = new Set<string>()
  const found: RepoInputDto[] = []
  const add = (url: string, nameHint?: string) => {
    const cleaned = url.trim()
    const key = normalizeLink(cleaned)
    if (!looksLikeProjectRepo(cleaned) || seen.has(key)) return
    seen.add(key)
    found.push({
      name: (nameHint || repoNameFromUrl(cleaned) || "Repository").trim(),
      url: cleaned,
      path: "",
      ref: "auto",
      scope: null,
    })
  }
  for (const project of parsed.projects) {
    const url = typeof project.url === "string" ? project.url : ""
    const name = typeof project.name === "string" ? project.name : ""
    if (url) add(url, repoNameFromUrl(url) || name)
  }
  return found
}

function mergeResumeRepos(existing: readonly RepoInputDto[], parsed: ResumeParseResponse | null): RepoInputDto[] {
  const incoming = reposFromResume(parsed)
  if (!incoming.length) return [...existing]
  const keys = new Set(existing.flatMap((repo) => [repo.url ? normalizeLink(repo.url) : "", repo.name.toLowerCase()]).filter(Boolean))
  const merged = [...existing]
  for (const repo of incoming) {
    const key = normalizeLink(repo.url)
    if (keys.has(key) || keys.has(repo.name.toLowerCase())) continue
    keys.add(key)
    keys.add(repo.name.toLowerCase())
    merged.push(repo)
  }
  return merged
}

function removeResumeRepos(existing: readonly RepoInputDto[], parsed: ResumeParseResponse | null): RepoInputDto[] {
  const auto = new Set(reposFromResume(parsed).map((repo) => normalizeLink(repo.url)))
  if (!auto.size) return [...existing]
  return existing.filter((repo) => !(repo.url && !repo.path && auto.has(normalizeLink(repo.url))))
}

function createEmptyRepoForm(open = false): RepoDraftForm {
  return {
    open,
    method: "path",
    name: "",
    target: "",
    ref: "",
    scope: "",
    editingIndex: null,
    error: null,
  }
}

function inferRepoName(target: string): string {
  const leaf = target.trim().replace(/[\\/]+$/, "").replace(/\\/g, "/").split("/").pop() ?? ""
  return leaf.endsWith(".git") ? leaf.slice(0, -4) : leaf
}

function isRemoteRepoTarget(target: string): boolean {
  return /^(https?:\/\/|ssh:\/\/|git:\/\/|git@)/i.test(target.trim())
}

export function createEmptySetupDraft(patch?: Partial<SetupDraft>): SetupDraft {
  return {
    resumePath: "",
    resumeFileName: "",
    resumeText: "",
    resumePages: "",
    resumeReviewPath: "",
    resumeMethod: "upload",
    jobPath: "",
    jobFileName: "",
    jobText: "",
    jobMethod: "upload",
    mode: "copilot",
    role: "interviewer",
    repos: [],
    fetchRemote: true,
    questionLimitSeconds: 180,
    totalLimitMinutes: 30,
    extraTimePercent: 0,
    linkTtlHours: 24,
    cameraEnabled: false,
    sttEnabled: true,
    practice: false,
    ...patch,
  }
}

export function createInitialSetupState(initialDraft?: Partial<SetupDraft>): SetupMachineState {
  return {
    step: "resume",
    draft: createEmptySetupDraft(initialDraft),
    repoForm: createEmptyRepoForm(),
    parsedResume: null,
    parsedJob: null,
    phase: { kind: "idle" },
    requirementView: "summary",
    advancedOpen: false,
    resumeDragOver: false,
    jobDragOver: false,
    nextTransitionId: 1,
    startedSessionId: null,
  }
}

function isBusy(state: SetupMachineState): boolean {
  return (
    state.phase.kind === "uploading_resume" ||
    state.phase.kind === "parsing_resume" ||
    state.phase.kind === "uploading_job" ||
    state.phase.kind === "parsing_job" ||
    state.phase.kind === "starting_session"
  )
}

export function transitionSetup(
  state: SetupMachineState,
  event: SetupMachineEvent,
): TransitionOutcome<SetupMachineState, SetupMachineEvent> {
  switch (event.type) {
    case "GO_STEP": {
      if (isBusy(state)) {
        return { state, accepted: false, reason: "Cannot change step while request is in flight", event }
      }
      if (event.step === "job" && !state.parsedResume && !state.draft.resumePath && !state.draft.resumeText.trim()) {
        return { state, accepted: false, reason: "Resume is required before job description", event }
      }
      if (event.step === "review" && (!state.parsedResume || !state.parsedJob)) {
        return { state, accepted: false, reason: "Parse both resume and job description before review", event }
      }
      return {
        state: { ...state, step: event.step, phase: { kind: "idle" } },
        accepted: true,
      }
    }

    case "UPDATE_DRAFT": {
      const mode = event.patch.mode ?? state.draft.mode
      let role = event.patch.role ?? state.draft.role
      if (mode === "ai_only") role = "viewee"
      else if (event.patch.role === undefined && state.draft.mode === "ai_only") role = "interviewer"
      return {
        state: {
          ...state,
          draft: { ...state.draft, ...event.patch, mode, role },
        },
        accepted: true,
      }
    }

    case "SET_RESUME_METHOD":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "Cannot switch input method while busy", event }
      }
      return {
        state: { ...state, draft: { ...state.draft, resumeMethod: event.method } },
        accepted: true,
      }

    case "SET_JOB_METHOD":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "Cannot switch input method while busy", event }
      }
      return {
        state: { ...state, draft: { ...state.draft, jobMethod: event.method } },
        accepted: true,
      }

    case "RESUME_UPLOAD_BEGIN":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "A setup operation is already in flight", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "uploading_resume", transitionId: event.transitionId },
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "RESUME_UPLOAD_SUCCESS":
      if (state.phase.kind !== "uploading_resume" || state.phase.transitionId !== event.transitionId) {
        return { state, accepted: false, reason: "Stale resume upload completion ignored", event }
      }
      return {
        state: {
          ...state,
          draft: { ...state.draft, resumePath: event.path },
          phase: { kind: "idle" },
        },
        accepted: true,
      }

    case "RESUME_PARSE_BEGIN":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "A setup operation is already in flight", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "parsing_resume", transitionId: event.transitionId },
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "RESUME_PARSE_SUCCESS":
      if (state.phase.kind !== "parsing_resume" || state.phase.transitionId !== event.transitionId) {
        return { state, accepted: false, reason: "Stale resume parse completion ignored", event }
      }
      // Repository links already printed in the resume become repository inputs
      // automatically, so the setup does not ask for them again.
      return {
        state: {
          ...state,
          parsedResume: event.parsed,
          draft: {
            ...state.draft,
            ...(event.parsed.path ? { resumePath: event.parsed.path } : {}),
            repos: mergeResumeRepos(state.draft.repos, event.parsed),
          },
          phase: { kind: "idle" },
        },
        accepted: true,
      }

    case "JOB_UPLOAD_BEGIN":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "A setup operation is already in flight", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "uploading_job", transitionId: event.transitionId },
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "JOB_UPLOAD_SUCCESS":
      if (state.phase.kind !== "uploading_job" || state.phase.transitionId !== event.transitionId) {
        return { state, accepted: false, reason: "Stale job upload completion ignored", event }
      }
      return {
        state: {
          ...state,
          draft: { ...state.draft, jobPath: event.path },
          phase: { kind: "idle" },
        },
        accepted: true,
      }

    case "JOB_PARSE_BEGIN":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "A setup operation is already in flight", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "parsing_job", transitionId: event.transitionId },
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "JOB_PARSE_SUCCESS":
      if (state.phase.kind !== "parsing_job" || state.phase.transitionId !== event.transitionId) {
        return { state, accepted: false, reason: "Stale job parse completion ignored", event }
      }
      return {
        state: {
          ...state,
          parsedJob: event.parsed,
          requirementView: "summary",
          draft: { ...state.draft, jobPath: event.parsed.path || state.draft.jobPath },
          phase: { kind: "idle" },
        },
        accepted: true,
      }

    case "START_BEGIN":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "Session start already in flight", event }
      }
      if (!state.draft.resumePath || !state.draft.jobPath) {
        return { state, accepted: false, reason: "Resume and job description must be parsed first", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "starting_session", transitionId: event.transitionId },
          nextTransitionId: Math.max(state.nextTransitionId, event.transitionId + 1),
        },
        accepted: true,
      }

    case "START_SUCCESS":
      if (state.phase.kind !== "starting_session" || state.phase.transitionId !== event.transitionId) {
        return { state, accepted: false, reason: "Stale session start completion ignored", event }
      }
      return {
        state: {
          ...state,
          phase: { kind: "idle" },
          startedSessionId: event.sessionId,
        },
        accepted: true,
      }

    case "ASYNC_FAILURE":
      if (!isBusy(state) || !("transitionId" in state.phase) || state.phase.transitionId !== event.transitionId) {
        return { state, accepted: false, reason: "Stale setup failure ignored", event }
      }
      return {
        state: {
          ...state,
          phase: {
            kind: "error",
            message: event.message,
            needsPages: event.needsPages,
            pageCount: event.pageCount,
          },
        },
        accepted: true,
      }

    case "DISMISS_ERROR":
      if (state.phase.kind !== "error") {
        return { state, accepted: false, reason: "No error to dismiss", event }
      }
      return {
        state: { ...state, phase: { kind: "idle" } },
        accepted: true,
      }

    case "TOGGLE_REQUIREMENT_VIEW":
      if (!state.parsedJob || state.step !== "job") {
        return { state, accepted: false, reason: "No job preview is open", event }
      }
      return {
        state: { ...state, requirementView: state.requirementView === "full" ? "summary" : "full" },
        accepted: true,
      }

    case "TOGGLE_ADVANCED":
      return {
        state: { ...state, advancedOpen: !state.advancedOpen },
        accepted: true,
      }

    case "SET_RESUME_DRAG":
      return {
        state: { ...state, resumeDragOver: event.active },
        accepted: true,
      }

    case "SET_JOB_DRAG":
      return {
        state: { ...state, jobDragOver: event.active },
        accepted: true,
      }

    case "UPDATE_REPO_FORM":
      return {
        state: {
          ...state,
          repoForm: { ...state.repoForm, ...event.patch, error: null },
        },
        accepted: true,
      }

    case "COMMIT_REPO_FORM": {
      const target = state.repoForm.target.trim()
      if (!target) {
        return {
          state: {
            ...state,
            repoForm: {
              ...state.repoForm,
              error:
                state.repoForm.method === "url"
                  ? "Enter a repository URL before adding."
                  : "Enter a local repository folder path before adding.",
            },
          },
          accepted: false,
          reason: "Repository target is required",
          event,
        }
      }
      const remote = state.repoForm.method === "url" || isRemoteRepoTarget(target)
      const name = state.repoForm.name.trim() || inferRepoName(target) || "Repository"
      const entry = {
        name,
        url: remote ? target : "",
        path: remote ? "" : target,
        ref: state.repoForm.ref.trim() || "auto",
        scope: state.repoForm.scope.trim() || null,
      }
      const repos =
        state.repoForm.editingIndex !== null && state.repoForm.editingIndex >= 0 && state.repoForm.editingIndex < state.draft.repos.length
          ? state.draft.repos.map((r, i) => (i === state.repoForm.editingIndex ? entry : r))
          : [...state.draft.repos, entry]
      return {
        state: {
          ...state,
          draft: { ...state.draft, repos, fetchRemote: state.draft.fetchRemote || remote },
          repoForm: createEmptyRepoForm(),
        },
        accepted: true,
      }
    }

    case "EDIT_REPO": {
      const existing = state.draft.repos[event.index]
      if (!existing) {
        return { state, accepted: false, reason: "Repository index out of range", event }
      }
      const isRemote = Boolean(existing.url)
      return {
        state: {
          ...state,
          repoForm: {
            open: true,
            method: isRemote ? "url" : "path",
            name: existing.name,
            target: isRemote ? existing.url : existing.path,
            ref: existing.ref === "auto" ? "" : existing.ref,
            scope: existing.scope ?? "",
            editingIndex: event.index,
            error: null,
          },
        },
        accepted: true,
      }
    }

    case "CANCEL_REPO_EDIT":
      return {
        state: { ...state, repoForm: createEmptyRepoForm() },
        accepted: true,
      }

    case "REMOVE_REPO": {
      const repos = state.draft.repos.filter((_, i) => i !== event.index)
      const repoForm =
        state.repoForm.editingIndex === event.index ? createEmptyRepoForm() : state.repoForm
      return {
        state: { ...state, draft: { ...state.draft, repos }, repoForm },
        accepted: true,
      }
    }

    case "CLEAR_RESUME":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "Cannot replace resume while busy", event }
      }
      return {
        state: {
          ...state,
          parsedResume: null,
          draft: { ...state.draft, repos: removeResumeRepos(state.draft.repos, state.parsedResume) },
          phase: { kind: "idle" },
        },
        accepted: true,
      }

    case "CLEAR_JOB":
      if (isBusy(state)) {
        return { state, accepted: false, reason: "Cannot replace job description while busy", event }
      }
      return {
        state: {
          ...state,
          parsedJob: null,
          phase: { kind: "idle" },
        },
        accepted: true,
      }

    case "RESET":
      return {
        state: createInitialSetupState(event.initialDraft),
        accepted: true,
      }
  }
}
