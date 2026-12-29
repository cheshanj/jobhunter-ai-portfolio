/**
 * Base API transport only. Domain calls and response types live beside this
 * file in focused modules such as jobs.ts, resume.ts, auth.ts, and scam.ts.
 */

export const API_BASE = '/api/v1'

export interface ApiErrorEnvelope {
  error?: {
    code?: string
    message?: string
    field?: string
    details?: unknown
  }
  detail?: string
}

export class ApiClientError extends Error {
  status: number
  code: string
  field?: string
  details?: unknown

  constructor(status: number, body: ApiErrorEnvelope, fallback: string) {
    const apiError = body.error
    super(apiError?.message ?? body.detail ?? fallback)
    this.name = 'ApiClientError'
    this.status = status
    this.code = apiError?.code ?? `http_${status}`
    this.field = apiError?.field
    this.details = apiError?.details
  }
}

export function apiErrorMessage(body: ApiErrorEnvelope, fallback: string) {
  return body.error?.message ?? body.detail ?? fallback
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...init?.headers },
    credentials: 'include',
    ...init,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }))
    throw new ApiClientError(res.status, body, res.statusText)
  }
  return res.json() as Promise<T>
}
