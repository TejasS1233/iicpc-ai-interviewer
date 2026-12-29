import { useCallback, useReducer } from "react"
import { useNavigate } from "react-router-dom"
import { createInitialSetupState, transitionSetup } from "../machines/setup"
import { HttpApiError } from "../api/client"
import {
  useParseJobMutation,
  useParseResumeMutation,
  useStartSessionMutation,
  useUploadFileMutation,
} from "../query/mutations"
import { useMetaQuery } from "../query/queries"
import type { RepoInputDto } from "../types/api"
import type { InputMethodKey, SetupDraft, SetupStepKey } from "../types/domain"
import type { SetupMachineEvent } from "../types/machines"

function setupReducer(state: ReturnType<typeof createInitialSetupState>, event: SetupMachineEvent) {
  return transitionSetup(state, event).state
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = typeof reader.result === "string" ? reader.result : ""
      const idx = result.indexOf(",")
      resolve(idx >= 0 ? result.slice(idx + 1) : result)
    }
    reader.onerror = () => reject(new Error("Could not read file"))
    reader.readAsDataURL(file)
  })
}

export function useSetupController() {
  const [state, dispatch] = useReducer(setupReducer, undefined, createInitialSetupState)
  const navigate = useNavigate()
  const metaQuery = useMetaQuery()

  const uploadMutation = useUploadFileMutation()
  const parseResumeMutation = useParseResumeMutation()
  const parseJobMutation = useParseJobMutation()
  const startSessionMutation = useStartSessionMutation()

  const goStep = useCallback((step: SetupStepKey) => {
    dispatch({ type: "GO_STEP", step })
  }, [])

  const updateDraft = useCallback((patch: Partial<SetupDraft>) => {
    dispatch({ type: "UPDATE_DRAFT", patch })
  }, [])

  const setResumeMethod = useCallback((method: InputMethodKey) => {
    dispatch({ type: "SET_RESUME_METHOD", method })
  }, [])

  const setJobMethod = useCallback((method: InputMethodKey) => {
    dispatch({ type: "SET_JOB_METHOD", method })
  }, [])

  const dismissError = useCallback(() => dispatch({ type: "DISMISS_ERROR" }), [])

  const toggleAdvanced = useCallback(() => dispatch({ type: "TOGGLE_ADVANCED" }), [])

  const setResumeDrag = useCallback((active: boolean) => {
    dispatch({ type: "SET_RESUME_DRAG", active })
  }, [])

  const setJobDrag = useCallback((active: boolean) => {
    dispatch({ type: "SET_JOB_DRAG", active })
  }, [])

  const clearResume = useCallback(() => dispatch({ type: "CLEAR_RESUME" }), [])

  const clearJob = useCallback(() => dispatch({ type: "CLEAR_JOB" }), [])

  const reset = useCallback(() => dispatch({ type: "RESET" }), [])

  const parseResumeFromPath = useCallback(
    async (path: string, pages?: string) => {
      const tid = state.nextTransitionId
      dispatch({ type: "RESUME_PARSE_BEGIN", transitionId: tid })
      try {
        const parsed = await parseResumeMutation.mutateAsync({
          path,
          pages: pages || undefined,
        })
        dispatch({ type: "RESUME_PARSE_SUCCESS", transitionId: tid, parsed })
        const leaf = path.split(/[\\/]/).filter(Boolean).pop() || ""
        dispatch({ type: "UPDATE_DRAFT", patch: { resumePath: path, resumeFileName: leaf } })
        return parsed
      } catch (err) {
        const apiErr = err instanceof HttpApiError ? err : null
        dispatch({
          type: "ASYNC_FAILURE",
          transitionId: tid,
          message: err instanceof Error ? err.message : "Failed to parse resume",
          needsPages: Boolean(apiErr?.payload?.needs_pages),
          pageCount: typeof apiErr?.payload?.page_count === "number" ? apiErr.payload.page_count : undefined,
        })
        return null
      }
    },
    [state.nextTransitionId, parseResumeMutation],
  )

  const handleResumeFile = useCallback(
    async (file: File) => {
      const tid = state.nextTransitionId
      dispatch({ type: "RESUME_UPLOAD_BEGIN", transitionId: tid })
      try {
        const content_base64 = await fileToBase64(file)
        const uploaded = await uploadMutation.mutateAsync({
          filename: file.name,
          content_base64,
        })
        dispatch({ type: "RESUME_UPLOAD_SUCCESS", transitionId: tid, path: uploaded.path })
        dispatch({ type: "UPDATE_DRAFT", patch: { resumeFileName: file.name } })
        const parseTid = tid + 1
        dispatch({ type: "RESUME_PARSE_BEGIN", transitionId: parseTid })
        try {
          const parsed = await parseResumeMutation.mutateAsync({
            path: uploaded.path,
            pages: state.draft.resumePages || undefined,
          })
          dispatch({ type: "RESUME_PARSE_SUCCESS", transitionId: parseTid, parsed })
        } catch (err) {
          const apiErr = err instanceof HttpApiError ? err : null
          dispatch({
            type: "ASYNC_FAILURE",
            transitionId: parseTid,
            message: err instanceof Error ? err.message : "Failed to parse resume",
            needsPages: Boolean(apiErr?.payload?.needs_pages),
            pageCount: typeof apiErr?.payload?.page_count === "number" ? apiErr.payload.page_count : undefined,
          })
        }
      } catch (err) {
        dispatch({
          type: "ASYNC_FAILURE",
          transitionId: tid,
          message: err instanceof Error ? err.message : "Failed to upload resume",
        })
      }
    },
    [state.nextTransitionId, state.draft.resumePages, uploadMutation, parseResumeMutation],
  )

  const handleResumeTextParse = useCallback(async () => {
    const tid = state.nextTransitionId
    dispatch({ type: "RESUME_PARSE_BEGIN", transitionId: tid })
    try {
      const parsed = await parseResumeMutation.mutateAsync({
        text: state.draft.resumeText,
        pages: state.draft.resumePages || undefined,
      })
      dispatch({ type: "RESUME_PARSE_SUCCESS", transitionId: tid, parsed })
    } catch (err) {
      dispatch({
        type: "ASYNC_FAILURE",
        transitionId: tid,
        message: err instanceof Error ? err.message : "Failed to parse resume text",
      })
    }
  }, [state.nextTransitionId, state.draft.resumeText, state.draft.resumePages, parseResumeMutation])

  const parseJobFromPath = useCallback(
    async (path: string) => {
      const tid = state.nextTransitionId
      dispatch({ type: "JOB_PARSE_BEGIN", transitionId: tid })
      try {
        const parsed = await parseJobMutation.mutateAsync({ path })
        dispatch({ type: "JOB_PARSE_SUCCESS", transitionId: tid, parsed })
        const leaf = path.split(/[\\/]/).filter(Boolean).pop() || ""
        dispatch({ type: "UPDATE_DRAFT", patch: { jobFileName: leaf } })
        return parsed
      } catch (err) {
        dispatch({
          type: "ASYNC_FAILURE",
          transitionId: tid,
          message: err instanceof Error ? err.message : "Failed to parse job description",
        })
        return null
      }
    },
    [state.nextTransitionId, parseJobMutation],
  )

  const handleJobFile = useCallback(
    async (file: File) => {
      const tid = state.nextTransitionId
      dispatch({ type: "JOB_UPLOAD_BEGIN", transitionId: tid })
      try {
        const content_base64 = await fileToBase64(file)
        const uploaded = await uploadMutation.mutateAsync({
          filename: file.name,
          content_base64,
        })
        dispatch({ type: "JOB_UPLOAD_SUCCESS", transitionId: tid, path: uploaded.path })
        dispatch({ type: "UPDATE_DRAFT", patch: { jobFileName: file.name } })
        const parseTid = tid + 1
        dispatch({ type: "JOB_PARSE_BEGIN", transitionId: parseTid })
        try {
          const parsed = await parseJobMutation.mutateAsync({ path: uploaded.path })
          dispatch({ type: "JOB_PARSE_SUCCESS", transitionId: parseTid, parsed })
        } catch (err) {
          dispatch({
            type: "ASYNC_FAILURE",
            transitionId: parseTid,
            message: err instanceof Error ? err.message : "Failed to parse job description",
          })
        }
      } catch (err) {
        dispatch({
          type: "ASYNC_FAILURE",
          transitionId: tid,
          message: err instanceof Error ? err.message : "Failed to upload job description",
        })
      }
    },
    [state.nextTransitionId, uploadMutation, parseJobMutation],
  )

  const handleJobTextParse = useCallback(async () => {
    const tid = state.nextTransitionId
    dispatch({ type: "JOB_PARSE_BEGIN", transitionId: tid })
    try {
      const parsed = await parseJobMutation.mutateAsync({ text: state.draft.jobText })
      dispatch({ type: "JOB_PARSE_SUCCESS", transitionId: tid, parsed })
    } catch (err) {
      dispatch({
        type: "ASYNC_FAILURE",
        transitionId: tid,
        message: err instanceof Error ? err.message : "Failed to parse job description",
      })
    }
  }, [state.nextTransitionId, state.draft.jobText, parseJobMutation])

  const useDemoInputs = useCallback(async () => {
    const sample = metaQuery.data?.sample
    if (!sample?.resume || !sample?.job) return
    const resume = await parseResumeFromPath(sample.resume)
    if (!resume) return
    const tid = state.nextTransitionId + 1
    dispatch({ type: "JOB_PARSE_BEGIN", transitionId: tid })
    try {
      const parsedJob = await parseJobMutation.mutateAsync({ path: sample.job })
      dispatch({ type: "JOB_PARSE_SUCCESS", transitionId: tid, parsed: parsedJob })
      const leaf = sample.job.split(/[\\/]/).filter(Boolean).pop() || ""
      dispatch({ type: "UPDATE_DRAFT", patch: { jobFileName: leaf } })
      dispatch({ type: "GO_STEP", step: "review" })
    } catch (err) {
      dispatch({
        type: "ASYNC_FAILURE",
        transitionId: tid,
        message: err instanceof Error ? err.message : "Failed to load demo inputs",
      })
    }
  }, [metaQuery.data?.sample, parseResumeFromPath, parseJobMutation, state.nextTransitionId])

  const updateRepoForm = useCallback((patch: Partial<ReturnType<typeof createInitialSetupState>["repoForm"]>) => {
    dispatch({ type: "UPDATE_REPO_FORM", patch })
  }, [])

  const commitRepoForm = useCallback(() => {
    dispatch({ type: "COMMIT_REPO_FORM" })
  }, [])

  const editRepo = useCallback((index: number) => {
    dispatch({ type: "EDIT_REPO", index })
  }, [])

  const cancelRepoEdit = useCallback(() => {
    dispatch({ type: "CANCEL_REPO_EDIT" })
  }, [])

  const addRepo = useCallback(() => {
    const next: RepoInputDto = { name: "", url: "", path: "", ref: "auto", scope: null }
    dispatch({ type: "UPDATE_DRAFT", patch: { repos: [...state.draft.repos, next] } })
  }, [state.draft.repos])

  const updateRepo = useCallback(
    (index: number, patch: Partial<RepoInputDto>) => {
      const repos = state.draft.repos.map((r, i) => (i === index ? { ...r, ...patch } : r))
      dispatch({ type: "UPDATE_DRAFT", patch: { repos } })
    },
    [state.draft.repos],
  )

  const removeRepo = useCallback((index: number) => {
    dispatch({ type: "REMOVE_REPO", index })
  }, [])

  const startInterview = useCallback(async () => {
    const tid = state.nextTransitionId
    const outcome = transitionSetup(state, { type: "START_BEGIN", transitionId: tid })
    if (!outcome.accepted) return
    dispatch({ type: "START_BEGIN", transitionId: tid })
    try {
      const res = await startSessionMutation.mutateAsync({
        resume: {
          path: state.draft.resumePath,
          pages: state.draft.resumePages || undefined,
          review_path: state.draft.resumeReviewPath || undefined,
        },
        job: {
          path: state.draft.jobPath,
        },
        mode: state.draft.mode,
        role: state.draft.mode === "ai_only" ? "viewee" : state.draft.role,
        repos: state.draft.repos.filter((r) => r.name || r.url || r.path),
        fetch: state.draft.fetchRemote,
        practice: state.draft.practice,
        settings: {
          question_limit_seconds: state.draft.questionLimitSeconds,
          total_limit_seconds: state.draft.totalLimitMinutes * 60,
          extra_time_percent: state.draft.extraTimePercent,
          link_ttl_hours: state.draft.linkTtlHours,
          camera: state.draft.cameraEnabled,
          stt: state.draft.sttEnabled,
          practice: state.draft.practice,
        },
      })
      const session = "session" in res ? res.session : res
      dispatch({ type: "START_SUCCESS", transitionId: tid, sessionId: session.id })
      const role = state.draft.mode === "ai_only" ? "viewee" : state.draft.role
      navigate(`/interview/${encodeURIComponent(session.id)}?role=${role}`)
    } catch (err) {
      dispatch({
        type: "ASYNC_FAILURE",
        transitionId: tid,
        message: err instanceof Error ? err.message : "Failed to start interview session",
      })
    }
  }, [state, startSessionMutation, navigate])

  return {
    state,
    meta: metaQuery.data ?? null,
    hasDemoSample: Boolean(metaQuery.data?.sample?.resume && metaQuery.data?.sample?.job),
    goStep,
    updateDraft,
    setResumeMethod,
    setJobMethod,
    dismissError,
    toggleAdvanced,
    toggleRequirements: () => dispatch({ type: "TOGGLE_REQUIREMENT_VIEW" }),
    setResumeDrag,
    setJobDrag,
    clearResume,
    clearJob,
    reset,
    handleResumeFile,
    handleResumeTextParse,
    parseResumeFromPath,
    handleJobFile,
    handleJobTextParse,
    parseJobFromPath,
    useDemoInputs,
    updateRepoForm,
    commitRepoForm,
    editRepo,
    cancelRepoEdit,
    addRepo,
    updateRepo,
    removeRepo,
    startInterview,
  }
}
