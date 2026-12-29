import { request } from './client'
import type { ActionResult, AuditEvent, TaskRecord } from './shared'

export interface ScamJobSummary {
  id: number
  title: string | null
  company: string | null
  location: string | null
  source_board: string | null
  scam_score: number | null
  scam_flag: number | null
  scam_layer: string | null
  scam_reason: string | null
  override_at: string | null
  override_user_id: number | null
  override_reviewer: string | null
  prior_scam_score: number | null
  prior_scam_flag: number | null
  prior_scam_layer: string | null
}

export interface ScamStats {
  total: number
  scored: number
  flagged: number
  by_layer: { scam_layer: string; n: number }[]
}

export interface ExplainResult {
  job_id: number
  title: string | null
  company: string | null
  scam_score: number | null
  scam_flag: number | null
  scam_reason: string | null
  scam_layer: string | null
  override_at: string | null
  override_user_id: number | null
  override_reviewer: string | null
  prior_scam_score: number | null
  prior_scam_flag: number | null
  prior_scam_layer: string | null
  live: boolean
}

export interface BoardHealthItem {
  source_board: string
  total: number
  null_desc_pct: number
  last_scraped: string | null
  warnings: string[]
}

export interface BoardHealthResponse {
  boards: BoardHealthItem[]
  failed_runs: { profile_name: string; error_msg: string | null; finished_at: string | null }[]
  trends: { profile_name: string; status: string; jobs_found: number; jobs_failed: number; finished_at: string | null; error_msg: string | null }[]
}

export interface ScamBatchResult {
  total: number
  flagged: number
  clean: number
  failed: number
}

export const scamApi = {
  stats: () => request<ScamStats>('/scam/stats'),
  flagged: (limit = 50) => request<ScamJobSummary[]>(`/scam/flagged?limit=${limit}`),
  scored: (limit = 300) => request<ScamJobSummary[]>(`/scam/scored?limit=${limit}`),
  unscored: (limit = 300) => request<ScamJobSummary[]>(`/scam/unscored?limit=${limit}`),
  audit: (limit = 50) => request<AuditEvent[]>(`/scam/audit?limit=${limit}`),
  explain: (id: number) => request<ExplainResult>(`/scam/${id}/explain`),
  scoreOne: (id: number, forceLlm = false) =>
    request(`/scam/${id}/score?force_llm=${forceLlm}`, { method: 'POST' }),
  scoreSelected: (jobIds: number[], forceLlm = false, confirm?: string) =>
    request<ScamBatchResult>('/scam/score-selected', {
      method: 'POST',
      body: JSON.stringify({ job_ids: jobIds, force_llm: forceLlm, confirm }),
    }),
  override: (id: number, flag: boolean, reason: string) =>
    request<ActionResult>(`/scam/${id}/override`, {
      method: 'POST',
      body: JSON.stringify({ flag, reason }),
    }),
  queue: (id: number) => request<ActionResult>(`/scam/${id}/queue`, { method: 'POST' }),
  scoreAll: (batchSize = 100, background = false) =>
    request<ScamBatchResult | TaskRecord>(`/scam/score-all?batch_size=${batchSize}&background=${background}`, { method: 'POST' }),
}
