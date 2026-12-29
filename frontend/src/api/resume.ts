import { ApiClientError, API_BASE, request } from './client'
import type { ActionResult } from './shared'

/** Canonical skill record — mirrors candidate_profile/fields.py. */
export interface ProfileSkill {
  skill: string
  years?: number | null
  level?: string | null
}

/** Canonical certification record — mirrors candidate_profile/fields.py. */
export interface ProfileCertification {
  name: string
  issuer?: string | null
  year?: string | null
  credential_id?: string | null
}

export interface UserProfile {
  user_id: number
  full_name: string | null
  email: string | null
  phone: string | null
  phone_country_code: string | null
  city: string | null
  province: string | null
  country: string | null
  postal_code: string | null
  linkedin_url: string | null
  current_title: string | null
  years_experience: number | string | null
  summary: string | null
  skills: ProfileSkill[]
  work_experience: {
    title: string
    company: string
    start: string | null
    end: string | null
    location: string | null
    bullets: string[]
  }[]
  education: { degree: string; institution: string; field: string | null; year: number | string | null }[]
  certifications: ProfileCertification[]
  preferred_titles: string[]
  preferred_locations: string[]
  salary_min: number | null
  salary_max: number | null
  work_type: string | null
  onboarding_complete: number | null
}

export interface ResumeRecord {
  id: number
  file_name: string | null
  file_type: string | null
  word_count: number | null
  imported_at: string | null
  is_active: number | null
}

export interface ResumeImportResult {
  resume: ResumeRecord
  profile: UserProfile | null
  profile_updated: boolean
  profile_suggestions: UserProfile | null
  profile_fields: string[]
}

export interface ProfileValidationSection {
  id: string
  label: string
  score: number
  complete: boolean
  counts_toward_score?: boolean
  missing: string[]
  warnings: string[]
}

export interface ProfileValidationResult {
  score: number
  complete: boolean
  sections: ProfileValidationSection[]
  missing_required: string[]
  warnings: string[]
  next_actions: string[]
}

export interface ProfileExportResult {
  schema_version: number
  exported_at: string
  profile: UserProfile
  validation: ProfileValidationResult
}

export interface ResumeDiffResult {
  left: ResumeRecord
  right: ResumeRecord
  summary: Record<string, number>
  truncated: boolean
  lines: { kind: 'added' | 'removed' | 'unchanged'; text: string }[]
}

export interface GapResult {
  coverage: number | null
  match_score: number | null
  semantic_score: number | null
  semantic_layer: string | null
  phrase_coverage: number | null
  fit_score: number | null
  score_components: Record<string, number>
  matched: string[]
  missing: string[]
  matched_phrases: string[]
  missing_phrases: string[]
  suggestions: string[]
}

export interface TailorDraft {
  coverage: number | null
  summary: string | null
  strengths: string[]
  evidence: string[]
  bullet_suggestions: string[]
  verify_before_using: string[]
  missing_keywords: string[]
}

export interface BulletChange {
  original: string
  rewritten: string
  change_type: string
  reasoning: string | null
  status: string | null
}

export interface TailoredBullets {
  id: number
  job_id: number
  user_id: number
  has_unapproved: boolean
  changes: BulletChange[]
  created_at: string | null
}

export interface TailoredResumeSummary {
  id: number
  job_id: number
  user_id: number
  created_at: string | null
  has_unapproved: number | null
  exported_at: string | null
  export_path: string | null
  archived_at: string | null
  change_count: number
  accepted_count: number
  rejected_count: number
  flagged_count: number
  preview: string[]
}

export interface TailoredResumePreview extends TailoredResumeSummary {
  changes: BulletChange[]
}

export const resumeApi = {
  getProfile: () => request<UserProfile>('/resume/profile'),
  getProfileOrNull: () => request<UserProfile>('/resume/profile').catch(error => {
    if (error instanceof ApiClientError && error.status === 404) return null
    throw error
  }),
  updateProfile: (data: Partial<UserProfile>) =>
    request<UserProfile>('/resume/profile', { method: 'PUT', body: JSON.stringify(data) }),
  validateProfile: () => request<ProfileValidationResult>('/resume/profile/validation'),
  exportProfile: () => request<ProfileExportResult>('/resume/profile/export'),
  importProfile: (profile: UserProfile) =>
    request<UserProfile>('/resume/profile/import', { method: 'POST', body: JSON.stringify({ profile }) }),
  active: () => request<ResumeRecord>('/resume/active'),
  activeOrNull: () => request<ResumeRecord | null>('/resume/current'),
  history: () => request<ResumeRecord[]>('/resume/history'),
  activate: (id: number) => request<ActionResult>(`/resume/${id}/activate`, { method: 'POST' }),
  deleteResume: (id: number) => request<ActionResult>(`/resume/${id}`, { method: 'DELETE' }),
  diffResumes: (leftId: number, rightId: number) => request<ResumeDiffResult>(`/resume/diff/${leftId}/${rightId}`),
  importResume: async (file: File): Promise<ResumeImportResult> => {
    const fd = new FormData()
    fd.append('file', file)
    const res = await fetch(`${API_BASE}/resume/import`, { method: 'POST', body: fd, credentials: 'include' })
    if (!res.ok) {
      const body = await res.json().catch(() => ({ detail: res.statusText }))
      throw new ApiClientError(res.status, body, res.statusText)
    }
    return res.json() as Promise<ResumeImportResult>
  },
  gaps: (jobId: number) => request<GapResult>(`/resume/gaps/${jobId}`),
  draft: (jobId: number) => request<TailorDraft>(`/resume/draft/${jobId}`),
  tailor: (jobId: number) => request<{ job_id: number; has_unapproved: boolean; changes: BulletChange[] }>(`/resume/tailor/${jobId}`, { method: 'POST' }),
  getTailoredBullets: (jobId: number) => request<TailoredBullets>(`/resume/tailor/${jobId}`),
  tailoringHistory: (jobId: number) => request<TailoredResumeSummary[]>(`/resume/tailor/${jobId}/history`),
  tailoredVersion: (tailoredId: number) => request<TailoredResumePreview>(`/resume/tailor/version/${tailoredId}`),
  archiveTailoredVersion: (tailoredId: number, cleanupOutputs = false) =>
    request<ActionResult>(`/resume/tailor/version/${tailoredId}?cleanup_outputs=${cleanupOutputs ? 'true' : 'false'}`, { method: 'DELETE' }),
  updateBullet: (jobId: number, index: number, status: string, editedText?: string) =>
    request<ActionResult>(`/resume/tailor/${jobId}/bullets/${index}`, {
      method: 'PATCH',
      body: JSON.stringify({ status, edited_text: editedText }),
    }),
  exportVersion: (jobId: number, fmt: string, tailoredId: number) => {
    window.location.assign(`${API_BASE}/resume/export/${jobId}?fmt=${fmt}&tailored_id=${tailoredId}`)
  },
}
