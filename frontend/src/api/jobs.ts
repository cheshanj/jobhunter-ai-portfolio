import { request } from './client'
import type { ActionResult } from './shared'

export interface JobSummary {
  id: number
  title: string | null
  company: string | null
  location: string | null
  city: string | null
  province: string | null
  source_board: string | null
  trust_source: string | null
  is_remote: number | null
  salary_min: number | null
  salary_max: number | null
  salary_currency: string | null
  salary_interval: string | null
  scam_score: number | null
  scam_flag: number | null
  relevance_score: number | null
  relevance_flag: number | null
  is_active: number | null
  is_bookmarked: number | null
  is_hidden: number | null
  viewed_at: string | null
  applied: number | null
  scraped_at: string | null
  posted_at: string | null
  url: string | null
}

export interface JobSource {
  source_board: string
  url: string | null
  job_id_external: string | null
  salary_min: number | null
  salary_max: number | null
  salary_currency: string | null
  salary_interval: string | null
  trust_source: string | null
  scraped_at: string | null
}

export interface TimelineEvent {
  event: string
  label: string
  at: string
}

export interface JobDetail extends JobSummary {
  description: string | null
  job_type: string | null
  country: string | null
  description_len: number | null
  scam_reason: string | null
  scam_layer: string | null
  override_at: string | null
  override_user_id: number | null
  prior_scam_score: number | null
  prior_scam_flag: number | null
  prior_scam_layer: string | null
  relevance_reason: string | null
  search_keywords: string | null
  search_location: string | null
  job_id_external: string | null
  notes: string | null
  sources: JobSource[]
}

export interface JobStats {
  total_jobs: number
  boards: { source_board: string; n: number }[]
  latest_scrape: string | null
  total_runs: number
  scam_flagged: number
  new_jobs_today: number
  saved_jobs: number
}

export interface JobPurgeResult {
  deleted: number
  skipped_tracked: number
  remaining: number
}

export interface RelevanceScoreResult {
  job_id: number
  relevance_score: number | null
  relevance_flag: number | null
  relevance_reason: string | null
  layer: string | null
}

export interface JobPage {
  items: JobSummary[]
  total: number
  limit: number
  offset: number
}

export interface ListJobsParams {
  limit?: number
  offset?: number
  sort?: 'scraped_at' | 'posted_at' | 'relevance_score' | 'scam_score' | 'company' | 'salary'
  sort_dir?: 'asc' | 'desc'
  board?: string
  province?: string
  location_query?: string
  radius_km?: number
  location_lat?: number
  location_lng?: number
  keywords?: string
  company?: string
  date_from?: string
  date_to?: string
  salary_min?: number
  salary_max?: number
  job_type?: 'fulltime' | 'parttime' | 'contract' | 'internship'
  trust_source?: 'commercial' | 'government'
  posting_age?: 'today' | 'week' | 'month'
  salary_interval?: 'hourly' | 'daily' | 'weekly' | 'monthly' | 'yearly'
  remote_state?: 'all' | 'remote' | 'hybrid' | 'onsite'
  applied_state?: 'all' | 'applied' | 'not_applied'
  review_queue?: 'new' | 'good_fit' | 'needs_scam_review' | 'ready_to_apply'
  relevant_only?: boolean
  include_flagged?: boolean
  saved_only?: boolean
  hidden_only?: boolean
  viewed_state?: 'all' | 'viewed' | 'unviewed'
}

function jobParams(params: ListJobsParams = {}, includeReviewQueue = true) {
  const qs = new URLSearchParams()
  if (params.limit != null) qs.set('limit', String(params.limit))
  if (params.offset) qs.set('offset', String(params.offset))
  if (params.sort) qs.set('sort', params.sort)
  if (params.sort_dir && params.sort_dir !== 'desc') qs.set('sort_dir', params.sort_dir)
  if (params.board) qs.set('board', params.board)
  if (params.province) qs.set('province', params.province)
  if (params.location_query) qs.set('location_query', params.location_query)
  if (params.radius_km != null) qs.set('radius_km', String(params.radius_km))
  if (params.location_lat != null) qs.set('location_lat', String(params.location_lat))
  if (params.location_lng != null) qs.set('location_lng', String(params.location_lng))
  if (params.keywords) qs.set('keywords', params.keywords)
  if (params.company) qs.set('company', params.company)
  if (params.date_from) qs.set('date_from', params.date_from)
  if (params.date_to) qs.set('date_to', params.date_to)
  if (params.salary_min != null) qs.set('salary_min', String(params.salary_min))
  if (params.salary_max != null) qs.set('salary_max', String(params.salary_max))
  if (params.job_type) qs.set('job_type', params.job_type)
  if (params.trust_source) qs.set('trust_source', params.trust_source)
  if (params.posting_age) qs.set('posting_age', params.posting_age)
  if (params.salary_interval) qs.set('salary_interval', params.salary_interval)
  if (params.remote_state && params.remote_state !== 'all') qs.set('remote_state', params.remote_state)
  if (params.applied_state && params.applied_state !== 'all') qs.set('applied_state', params.applied_state)
  if (includeReviewQueue && params.review_queue) qs.set('review_queue', params.review_queue)
  if (params.relevant_only) qs.set('relevant_only', 'true')
  if (params.include_flagged === false) qs.set('include_flagged', 'false')
  if (params.saved_only) qs.set('saved_only', 'true')
  if (params.hidden_only) qs.set('hidden_only', 'true')
  if (params.viewed_state && params.viewed_state !== 'all') qs.set('viewed_state', params.viewed_state)
  return qs
}

export const jobsApi = {
  list: (params: ListJobsParams = {}) =>
    request<JobPage>(`/jobs/?${jobParams(params)}`),
  queueCounts: (params: ListJobsParams = {}) =>
    request<Record<'new' | 'good_fit' | 'needs_scam_review' | 'ready_to_apply', number>>(`/jobs/queue-counts?${jobParams(params, false)}`),
  get: (id: number) => request<JobDetail>(`/jobs/${id}`),
  stats: () => request<JobStats>('/jobs/stats'),
  hide: (id: number) => request<ActionResult>(`/jobs/${id}/hide`, { method: 'POST' }),
  view: (id: number) => request<ActionResult>(`/jobs/${id}/view`, { method: 'POST' }),
  save: (id: number) => request<ActionResult>(`/jobs/${id}/save`, { method: 'POST' }),
  unsave: (id: number) => request<ActionResult>(`/jobs/${id}/save`, { method: 'DELETE' }),
  bulk: (jobIds: number[], action: 'save' | 'unsave' | 'hide' | 'mark_viewed' | 'score' | 'apply') =>
    request<{ ok: boolean; updated: number; failed: number[] }>('/jobs/bulk', {
      method: 'POST',
      body: JSON.stringify({ job_ids: jobIds, action }),
    }),
  purge: (body: { older_than_days: number | null; keep_tracked?: boolean }) =>
    request<JobPurgeResult>('/jobs/purge', {
      method: 'POST',
      body: JSON.stringify({ keep_tracked: true, ...body }),
    }),
  getNotes: (id: number) =>
    request<{ job_id: number; notes: string | null }>(`/jobs/${id}/notes`),
  saveNotes: (id: number, notes: string) =>
    request<{ job_id: number; notes: string | null }>(`/jobs/${id}/notes`, {
      method: 'PATCH',
      body: JSON.stringify({ notes }),
    }),
  getCompanyNotes: (id: number) =>
    request<{ company: string | null; notes: string | null }>(`/jobs/${id}/company-notes`),
  saveCompanyNotes: (id: number, notes: string) =>
    request<{ company: string | null; notes: string | null }>(`/jobs/${id}/company-notes`, {
      method: 'PATCH',
      body: JSON.stringify({ notes }),
    }),
  timeline: (id: number) =>
    request<TimelineEvent[]>(`/jobs/${id}/timeline`),
  rescoreRelevance: (id: number) =>
    request<RelevanceScoreResult>(`/jobs/${id}/relevance-score`, { method: 'POST' }),
}
