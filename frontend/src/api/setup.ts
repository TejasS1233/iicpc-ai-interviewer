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

export function startSession(
  payload: StartSessionRequest,
  options?: RequestOptions,
): Promise<{ readonly session: SessionDetailResponse } | SessionDetailResponse> {
  return postJson("/api/session/start", payload, options)
}
