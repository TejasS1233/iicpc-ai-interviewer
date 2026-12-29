import type {
  JobParseRequest,
  JobParseResponse,
  ResumeParseRequest,
  ResumeParseResponse,
  StartSessionRequest,
  SessionDetailResponse,
  UploadRequest,
  UploadResponse,
} from "../types/api"
import { postJson, type RequestOptions } from "./client"
import { rememberSessionToken } from "./sessions"

export function uploadFile(payload: UploadRequest, options?: RequestOptions): Promise<UploadResponse> {
  return postJson<UploadResponse, UploadRequest>("/api/upload", payload, options)
}

export function parseResume(
  payload: ResumeParseRequest,
  options?: RequestOptions,
): Promise<ResumeParseResponse> {
  return postJson<ResumeParseResponse, ResumeParseRequest>("/api/resume/parse", payload, options)
}

export function parseJob(
  payload: JobParseRequest,
  options?: RequestOptions,
): Promise<JobParseResponse> {
  return postJson<JobParseResponse, JobParseRequest>("/api/job/parse", payload, options)
}

export async function startSession(
  payload: StartSessionRequest,
  options?: RequestOptions,
): Promise<{ readonly session: SessionDetailResponse } | SessionDetailResponse> {
  const result = await postJson<
    { readonly session: SessionDetailResponse } | SessionDetailResponse,
    StartSessionRequest
  >("/api/session/start", payload, options)
  const session = "session" in result ? result.session : result
  if (session?.id && session.token) rememberSessionToken(session.id, session.token)
  return result
}
