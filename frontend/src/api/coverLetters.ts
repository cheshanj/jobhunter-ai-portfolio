import { API_BASE, request } from './client'
import type { ActionResult } from './shared'

export interface CoverLetter {
  id: number
  job_id: number
  user_id: number
  content: string
  approved: number
  created_at: string | null
  exported_at: string | null
  export_path: string | null
}

export interface CoverLetterSummary {
  id: number
  job_id: number
  user_id: number
  created_at: string | null
  approved: number | null
  exported_at: string | null
  export_path: string | null
  archived_at: string | null
  excerpt: string | null
}

export const coverLettersApi = {
  generate: (jobId: number) => request<CoverLetter>(`/cover-letters/generate/${jobId}`, { method: 'POST' }),
  get: (jobId: number) => request<CoverLetter>(`/cover-letters/${jobId}`),
  getVersion: (letterId: number) => request<CoverLetter>(`/cover-letters/version/${letterId}`),
  history: (jobId: number) => request<CoverLetterSummary[]>(`/cover-letters/history/${jobId}`),
  archiveVersion: (letterId: number, cleanupOutputs = false) =>
    request<ActionResult>(`/cover-letters/version/${letterId}?cleanup_outputs=${cleanupOutputs ? 'true' : 'false'}`, { method: 'DELETE' }),
  approve: (letterId: number) => request<ActionResult>(`/cover-letters/${letterId}/approve`, { method: 'POST' }),
  updateContent: (letterId: number, content: string) =>
    request<CoverLetter>(`/cover-letters/${letterId}/content`, {
      method: 'PATCH',
      body: JSON.stringify({ content }),
    }),
  exportLetter: (letterId: number) => {
    window.location.assign(`${API_BASE}/cover-letters/${letterId}/export`)
  },
}
