import type { CacheStats, MetaResponse } from "../types/api"
import { getJson, type RequestOptions } from "./client"

export function fetchMeta(options?: RequestOptions): Promise<MetaResponse> {
  return getJson<MetaResponse>("/api/meta", options)
}

export function fetchHealth(options?: RequestOptions): Promise<{ readonly ok: boolean }> {
  return getJson<{ readonly ok: boolean }>("/api/health", options)
}

export function fetchCacheStats(options?: RequestOptions): Promise<CacheStats> {
  return getJson<CacheStats>("/api/cache", options)
}
