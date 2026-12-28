import type { RankRequest, RankResponse } from "../types/api"
import { postJson, type RequestOptions } from "./client"

export function rankRuns(payload: RankRequest, options?: RequestOptions): Promise<RankResponse> {
  return postJson<RankResponse, RankRequest>("/api/rank", payload, options)
}
