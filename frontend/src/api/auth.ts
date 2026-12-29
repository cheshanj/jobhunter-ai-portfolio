import { API_BASE, request } from './client'
import type { ActionResult } from './shared'

export interface AuthUser {
  id: number
  email: string | null
  display_name: string | null
  avatar_url: string | null
  role: string | null
  created_at: string | null
  last_login_at: string | null
}

export interface AuthStatus {
  authenticated: boolean
  user: AuthUser | null
}

export interface LinkedProvider {
  id: number
  provider: string
  email: string | null
  email_verified: number | null
  created_at: string | null
  last_login_at: string | null
}

export interface AuthSession {
  id: number
  created_at: string | null
  expires_at: string | null
  current: boolean
}

export interface AdminUser {
  id: number
  email: string | null
  display_name: string | null
  role: string | null
  is_active: number | null
  created_at: string | null
  last_login_at: string | null
}

export const authApi = {
  me: () => request<AuthUser>('/auth/me'),
  current: () => request<AuthStatus>('/auth/status').then(status => status.user),
  login: (email: string, password: string) =>
    request<AuthUser>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  register: (email: string, password: string) =>
    request<AuthUser>('/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) }),
  logout: () => request<ActionResult>('/auth/logout', { method: 'POST' }),
  oauthUrl: (provider: string, mode: 'login' | 'register' = 'login') =>
    `${API_BASE}/auth/${provider}/${mode === 'register' ? 'signup' : 'login'}`,
  providers: () => request<LinkedProvider[]>('/auth/providers'),
  sessions: () => request<AuthSession[]>('/auth/sessions'),
  revokeSession: (sessionId: number) =>
    request<ActionResult>(`/auth/sessions/${sessionId}`, { method: 'DELETE' }),
  revokeOtherSessions: () =>
    request<ActionResult & { revoked: number }>('/auth/sessions/revoke-others', { method: 'POST' }),
  unlinkProvider: (provider: string) =>
    request<ActionResult>(`/auth/providers/${encodeURIComponent(provider)}`, { method: 'DELETE' }),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<ActionResult>('/auth/password/change', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
  requestPasswordReset: (email: string) =>
    request<{ ok: boolean; reset_token?: string }>('/auth/password/reset/request', {
      method: 'POST',
      body: JSON.stringify({ email }),
    }),
  confirmPasswordReset: (token: string, newPassword: string) =>
    request<ActionResult>('/auth/password/reset/confirm', {
      method: 'POST',
      body: JSON.stringify({ token, new_password: newPassword }),
    }),
  exportAccount: () => {
    window.location.assign(`${API_BASE}/auth/account/export`)
  },
  deleteAccount: (confirm: string) =>
    request<ActionResult>('/auth/account', {
      method: 'DELETE',
      body: JSON.stringify({ confirm }),
    }),
  adminUsers: () => request<AdminUser[]>('/auth/admin/users'),
  updateUserRole: (userId: number, role: 'user' | 'admin') =>
    request<AdminUser>(`/auth/admin/users/${userId}/role`, {
      method: 'PATCH',
      body: JSON.stringify({ role }),
    }),
  deactivateUser: (userId: number, confirmEmail: string, adminPassword: string) =>
    request<ActionResult>(`/auth/admin/users/${userId}/deactivate`, {
      method: 'POST',
      body: JSON.stringify({ confirm_email: confirmEmail, admin_password: adminPassword }),
    }),
}
