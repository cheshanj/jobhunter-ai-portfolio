import { request } from './client'
import type { ActionResult } from './shared'

export interface ApplicationRecord {
  job_id: number
  user_id: number
  status: string
  applied_at: string | null
  follow_up_at: string | null
  notes: string | null
  contact_person: string | null
  application_url: string | null
  portal_login_note: string | null
  interview_date: string | null
  next_action: string | null
  follow_up_notes: string | null
  rejection_reason: string | null
  updated_at: string | null
  title: string | null
  company: string | null
  tailored_resume_id: number | null
  cover_letter_id: number | null
  timeline: ApplicationTimelineEvent[]
}

export interface ApplicationTimelineEvent {
  event: string
  label: string
  at: string
}

export interface ApplicationUpdate {
  status?: string
  notes?: string | null
  follow_up_at?: string | null
  contact_person?: string | null
  application_url?: string | null
  portal_login_note?: string | null
  interview_date?: string | null
  next_action?: string | null
  follow_up_notes?: string | null
  rejection_reason?: string | null
}

export const applicationsApi = {
  pipeline: () => request<ApplicationRecord[]>('/applications/'),
  followUps: () => request<ApplicationRecord[]>('/applications/follow-ups'),
  apply: (jobId: number, notes?: string) =>
    request<ApplicationRecord>(`/applications/${jobId}/apply`, {
      method: 'POST',
      body: JSON.stringify({ notes }),
    }),
  updateStatus: (jobId: number, status: string, notes?: string) =>
    request<ApplicationRecord>(`/applications/${jobId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status, notes }),
    }),
  update: (jobId: number, body: ApplicationUpdate) =>
    request<ApplicationRecord>(`/applications/${jobId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  setFollowUp: (jobId: number, follow_up_date: string) =>
    request<ActionResult>(`/applications/${jobId}/follow-up`, {
      method: 'PUT',
      body: JSON.stringify({ follow_up_date }),
    }),
  setAttachments: (jobId: number, tailoredResumeId: number | null, coverLetterId: number | null) =>
    request<ActionResult>(`/applications/${jobId}/attachments`, {
      method: 'PATCH',
      body: JSON.stringify({ tailored_resume_id: tailoredResumeId, cover_letter_id: coverLetterId }),
    }),
}
