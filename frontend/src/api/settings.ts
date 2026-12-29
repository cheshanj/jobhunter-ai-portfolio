import { ApiClientError, API_BASE, request } from './client'
import type { BoardHealthResponse } from './scam'
import type { JobStats } from './jobs'
import type { ActionResult, AuditEvent, TaskRecord } from './shared'

export type { TaskRecord } from './shared'

export interface ApiStatus {
  anthropic_key_set: boolean
  haiku_model: string
  sonnet_model: string
  deployment_public_disabled: boolean
  deployment_mode: 'private_single_user' | 'public_multi_user'
  private_owner_restricted: boolean
  oauth_providers: Record<string, boolean>
  auth_base_url_set: boolean
  auth_secret_strong: boolean
  auth_cookie_secure: boolean
  cors_explicit: boolean
  ready_for_public: boolean
  ready_for_deployment: boolean
  readiness: string[]
  smtp_configured: boolean
  postgres_configured: boolean
  postgres_supported: boolean
  session_revocation_enabled: boolean
  oauth_callback_urls: Record<string, string>
}

export interface SearchProfile {
  id: number
  name: string
  keywords: string | null
  location: string | null
  radius_km: number | null
  boards: string[]
  results_per_board: number | null
  remote: number | null
  job_type: string | null
  is_active: number
  last_run_at: string | null
}

export interface SearchProfileInput {
  name: string
  keywords: string
  location: string
  boards: string[]
  radius_km: number
  results_per_board: number
  remote: boolean
  job_type: string | null
  is_active: boolean
}

export interface PrivacySettings {
  retention_days: number
  generated_retention_days: number
  allow_training_data_use: boolean
}

export interface SettingsPreferences {
  default_boards: string[]
  default_radius_km: number
  default_results_per_board: number
  default_remote: boolean
  default_job_type: string | null
  export_default_format: 'docx' | 'pdf' | 'tex' | 'ats' | 'all'
  enabled_boards: string[]
  scam_model: string
  resume_model: string
  llm_requests_per_minute: number
  llm_max_output_tokens: number
}

export interface CleanupTypeItem {
  artifact_type: string
  count: number
  bytes: number
}

export interface ModelHealth {
  available: boolean
  metadata_ok: boolean
  relevance_model?: {
    available: boolean
    artifacts_present?: boolean
    artifacts_valid?: boolean
    runtime_loadable?: boolean
    load_error?: string | null
    model_dir: string
    metadata_exists: boolean
    hashes_exists: boolean
    hashes_ok: boolean | null
  }
  artifacts: {
    name: string
    path: string
    exists: boolean
    expected_sha256: string | null
    actual_sha256: string | null
    hash_ok: boolean | null
  }[]
}

export interface OpsScrapeRun {
  id: number
  profile_name: string
  started_at: string | null
  finished_at: string | null
  jobs_found: number
  jobs_new?: number
  jobs_duplicate?: number
  jobs_cross_board?: number
  jobs_failed: number
  status: string
  error_msg: string | null
  user_id: number | null
}

export interface OpsTrend {
  source: string
  runs: number
  jobs_found: number
  jobs_new: number
  jobs_failed: number
  last_finished_at: string | null
}

export interface OpsLlmFailure {
  id: number
  title: string | null
  company: string | null
  source_board: string | null
  scam_reason: string | null
  scam_layer: string | null
  scraped_at: string | null
}

export interface OpsDashboard {
  db_stats: JobStats
  scrape_runs: OpsScrapeRun[]
  failed_runs: OpsScrapeRun[]
  result_trends: OpsTrend[]
  llm_failures: OpsLlmFailure[]
  error_events: AuditEvent[]
  source_counts: { source_board: string; total: number; last_scraped: string | null }[]
  api_status: ApiStatus
  model_health: ModelHealth
  board_health: BoardHealthResponse
  tasks: TaskRecord[]
  failed_tasks: TaskRecord[]
}

export const settingsApi = {
  status: () => request<ApiStatus>('/settings/status'),
  preferences: () => request<SettingsPreferences>('/settings/preferences'),
  updatePreferences: (body: SettingsPreferences) =>
    request<SettingsPreferences>('/settings/preferences', { method: 'PATCH', body: JSON.stringify(body) }),
  privacy: () => request<PrivacySettings>('/settings/privacy'),
  updatePrivacy: (body: PrivacySettings) =>
    request<PrivacySettings>('/settings/privacy', { method: 'PATCH', body: JSON.stringify(body) }),
  modelHealth: () => request<ModelHealth>('/settings/model-health'),
  boardHealth: () => request<BoardHealthResponse>('/settings/board-health'),
  cleanupTypes: () => request<CleanupTypeItem[]>('/settings/outputs/types'),
  clearOutputs: (confirm = 'CLEAR') =>
    request<{ ok: boolean; deleted_files: number }>('/settings/outputs/clear', {
      method: 'POST',
      body: JSON.stringify({ confirm }),
    }),
  clearOutputsByType: (artifactType: string, confirm = 'CLEAR') =>
    request<{ ok: boolean; deleted_files: number }>(`/settings/outputs/clear/${encodeURIComponent(artifactType)}`, {
      method: 'POST',
      body: JSON.stringify({ confirm }),
    }),
  backup: (confirm = 'BACKUP') =>
    request<{ ok: boolean; path: string }>('/settings/backup', {
      method: 'POST',
      body: JSON.stringify({ confirm }),
    }),
  restore: async (file: File, confirm = 'RESTORE') => {
    const res = await fetch(`${API_BASE}/settings/restore`, {
      method: 'POST',
      body: await file.arrayBuffer(),
      headers: { 'Content-Type': 'application/octet-stream', 'X-Restore-Confirm': confirm },
      credentials: 'include',
    })
    if (!res.ok) {
      const body = await res.json().catch(() => ({ detail: res.statusText }))
      throw new ApiClientError(res.status, body, res.statusText)
    }
    return res.json() as Promise<ActionResult>
  },
  auditLog: () => request<AuditEvent[]>('/settings/audit-log'),
  opsDashboard: () => request<OpsDashboard>('/settings/ops-dashboard'),
  profiles: () => request<SearchProfile[]>('/settings/profiles'),
  createProfile: (body: SearchProfileInput) =>
    request<SearchProfile>('/settings/profiles', { method: 'POST', body: JSON.stringify(body) }),
  updateProfile: (name: string, body: SearchProfileInput) =>
    request<SearchProfile>(`/settings/profiles/${encodeURIComponent(name)}`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteProfile: (name: string) =>
    request<ActionResult>(`/settings/profiles/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  scrapeProfile: (name: string) =>
    request<TaskRecord>(`/settings/profiles/${encodeURIComponent(name)}/scrape`, { method: 'POST' }),
  scrapeActiveProfiles: () =>
    request<TaskRecord>('/settings/profiles/scrape-active', { method: 'POST' }),
  tasks: () => request<TaskRecord[]>('/settings/tasks'),
  task: (taskId: string) => request<TaskRecord>(`/settings/tasks/${encodeURIComponent(taskId)}`),
  activateProfile: (name: string) =>
    request<ActionResult>(`/settings/profiles/${encodeURIComponent(name)}/activate`, { method: 'POST' }),
  deactivateProfile: (name: string) =>
    request<ActionResult>(`/settings/profiles/${encodeURIComponent(name)}/deactivate`, { method: 'POST' }),
}
