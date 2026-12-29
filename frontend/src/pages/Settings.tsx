import { type CSSProperties, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useLocation } from 'react-router'
import { AlertTriangle, CheckCircle, CircleDollarSign, ClipboardList, DatabaseBackup, Download, FileDown, Key, Link2, Lock, LogOut, Monitor, Pencil, Play, Plus, Search, ShieldCheck, Terminal, Trash2, UserX, XCircle } from 'lucide-react'
import { authApi, type AdminUser, type AuthSession, type AuthUser } from '../api/auth'
import { jobsApi } from '../api/jobs'
import { settingsApi, type SearchProfile, type SearchProfileInput, type SettingsPreferences } from '../api/settings'
import { jobKeys } from '../hooks/useJobs'
import { ErrorBanner, Spinner } from '../components/StateViews'

const BOARD_OPTIONS = [
  { key: 'indeed', label: 'Indeed' },
  { key: 'linkedin', label: 'LinkedIn' },
  { key: 'glassdoor', label: 'Glassdoor' },
  { key: 'zip_recruiter', label: 'ZipRecruiter' },
  { key: 'google', label: 'Google' },
  { key: 'craigslist', label: 'Craigslist' },
  { key: 'jobbank', label: 'Job Bank' },
  { key: 'workbc', label: 'WorkBC' },
]

const JOB_TYPES = [
  { value: '', label: 'Any type' },
  { value: 'fulltime', label: 'Full-time' },
  { value: 'parttime', label: 'Part-time' },
  { value: 'contract', label: 'Contract' },
  { value: 'internship', label: 'Internship' },
]

const modalBackdropStyle: CSSProperties = {
  position: 'fixed',
  inset: 0,
  zIndex: 1000,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  padding: 16,
  background: 'rgba(0, 0, 0, 0.5)',
}

const EXPORT_FORMATS = ['docx', 'pdf', 'tex', 'ats', 'all'] as const
type ExportFmt = typeof EXPORT_FORMATS[number]

const FMT_LABELS: Record<ExportFmt, string> = {
  docx: 'Word Document (.docx)',
  pdf:  'PDF',
  tex:  'LaTeX (.tex)',
  ats:  'ATS Plain Text (.txt)',
  all:  'All Formats (zip)',
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

// ── API status card ───────────────────────────────────────────────────────────

function ApiStatusCard() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['api-status'],
    queryFn: settingsApi.status,
  })

  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  if (!data) return null

  const keySet = data.anthropic_key_set

  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Key size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">API Configuration</span>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {/* API key status */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '12px 14px', background: 'var(--surface-alt)', borderRadius: 8, border: '1px solid var(--border)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ width: 32, height: 32, borderRadius: 8, background: keySet ? 'var(--success-subtle)' : 'var(--danger-subtle)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              {keySet
                ? <CheckCircle size={16} style={{ color: 'var(--success)' }} />
                : <XCircle size={16} style={{ color: 'var(--danger)' }} />
              }
            </div>
            <div>
              <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text)' }}>Anthropic API Key</div>
              <div style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 1 }}>
                {keySet ? 'sk-ant-••••••••••••' : 'Not configured'}
              </div>
            </div>
          </div>
          <span className={`bdg ${keySet ? 'bdg-success' : 'bdg-danger'}`}>{keySet ? 'Set' : 'Not Set'}</span>
        </div>

        {/* Models grid */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
          {[
            { label: 'Scam Scoring', value: data.haiku_model, icon: 'shield' },
            { label: 'Resume Tailoring', value: data.sonnet_model, icon: 'file-text' },
          ].map(item => (
            <div key={item.label} style={{ padding: '10px 12px', background: 'var(--surface-alt)', borderRadius: 8, border: '1px solid var(--border)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: 6 }}>{item.label}</div>
              <span className="bdg bdg-accent" style={{ fontFamily: 'DM Mono, monospace' }}>{item.value}</span>
            </div>
          ))}
        </div>

        {!keySet && (
          <div style={{ padding: '12px 14px', background: 'var(--warning-subtle)', border: '1px solid oklch(0.67 0.18 72 / 0.30)', borderRadius: 8, fontSize: 12, color: 'var(--text-2)', lineHeight: 1.6 }}>
            <strong style={{ color: 'var(--warning)' }}>API key not set.</strong>{' '}
            Add <code>ANTHROPIC_API_KEY=sk-ant-…</code> to your <code>.env</code> file and restart the server.
          </div>
        )}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          {Object.entries(data.oauth_providers ?? {}).map(([provider, ready]) => (
            <span key={provider} className={`bdg ${ready ? 'bdg-success' : 'bdg-neutral'}`}>{provider}: {ready ? 'ready' : 'not set'}</span>
          ))}
        </div>
      </div>
    </div>
  )
}

function DeploymentReadinessCard() {
  const { data, isLoading, error } = useQuery({ queryKey: ['api-status'], queryFn: settingsApi.status })
  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  if (!data) return null

  const checks = [
    { label: data.deployment_public_disabled ? 'Private single-user mode' : 'Public multi-user mode', ok: true },
    { label: 'Owner email restricted', ok: data.private_owner_restricted },
    { label: 'Strong auth secret', ok: data.auth_secret_strong },
    { label: 'AUTH_BASE_URL set', ok: data.auth_base_url_set },
    { label: 'Secure cookies', ok: data.auth_cookie_secure },
    { label: 'Explicit CORS', ok: data.cors_explicit },
    { label: 'SMTP reset email', ok: data.smtp_configured },
    {
      label: data.deployment_public_disabled
        ? 'Persistent SQLite storage'
        : data.postgres_configured && !data.postgres_supported
          ? 'PostgreSQL URL set · runtime adapter pending'
          : 'PostgreSQL',
      ok: data.deployment_public_disabled || (data.postgres_configured && data.postgres_supported),
      warning: !data.deployment_public_disabled && data.postgres_configured && !data.postgres_supported,
    },
    { label: 'Session revocation', ok: data.session_revocation_enabled },
  ]

  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <AlertTriangle size={15} style={{ color: data.ready_for_deployment ? 'var(--success)' : 'var(--warning)' }} />
          <span className="settings-card-title">Deployment Readiness</span>
        </div>
        <span className={`bdg ${data.ready_for_deployment ? 'bdg-success' : 'bdg-warning'}`}>
          {data.ready_for_deployment ? 'Ready' : 'Blocked'}
        </span>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        {checks.map(check => (
          <span key={check.label} className={`bdg ${check.ok ? 'bdg-success' : check.warning ? 'bdg-warning' : 'bdg-neutral'}`}>{check.label}</span>
        ))}
      </div>
      {data.readiness.length > 0 && (
        <div style={{ marginTop: 12, display: 'flex', flexDirection: 'column', gap: 6 }}>
          {data.readiness.map(item => (
            <p key={item} style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.5 }}>{item}</p>
          ))}
        </div>
      )}
      <div style={{ marginTop: 12, display: 'grid', gap: 6 }}>
        {Object.entries(data.oauth_callback_urls).map(([provider, url]) => (
          <div key={provider} style={{ fontSize: 11, color: 'var(--text-3)', wordBreak: 'break-all' }}>
            <strong style={{ color: 'var(--text-2)', textTransform: 'capitalize' }}>{provider}:</strong> {url}
          </div>
        ))}
      </div>
    </div>
  )
}

function AccountCard({ user }: { user: AuthUser }) {
  const qc = useQueryClient()
  const logout = useMutation({
    mutationFn: authApi.logout,
    onSuccess: () => {
      qc.clear()
      window.location.href = '/'
    },
  })
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <ShieldCheck size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Account Security</span>
        </div>
        <span className="bdg bdg-success">{user.role ?? 'user'}</span>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <span style={{ fontSize: 13, color: 'var(--text-2)' }}>{user.email ?? 'Signed in'}</span>
        <button className="btn btn-sm btn-outline" onClick={() => logout.mutate()} disabled={logout.isPending}>
          <LogOut size={13} /> Logout
        </button>
      </div>
    </div>
  )
}

function LinkedProvidersCard() {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({ queryKey: ['linked-providers'], queryFn: authApi.providers })
  const unlink = useMutation({
    mutationFn: authApi.unlinkProvider,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['linked-providers'] }),
  })
  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Link2 size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Linked Providers</span>
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {(data ?? []).map(p => (
          <div key={p.provider} data-testid={`linked-provider-${p.provider}`} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8 }}>
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)', textTransform: 'capitalize' }}>{p.provider}</div>
              <div style={{ fontSize: 11, color: 'var(--text-3)' }}>{p.email ?? 'No email'} · {p.email_verified ? 'verified' : 'unverified'}</div>
            </div>
            {p.provider !== 'email' && (
              <button className="btn btn-sm btn-outline" onClick={() => unlink.mutate(p.provider)} disabled={unlink.isPending}>
                Disconnect
              </button>
            )}
          </div>
        ))}
        {(data ?? []).length === 0 && <p style={{ fontSize: 13, color: 'var(--text-3)' }}>No linked providers found.</p>}
        {unlink.error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{(unlink.error as Error).message}</p>}
      </div>
    </div>
  )
}

function formatSessionTime(value: string | null) {
  if (!value) return 'Unknown'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value.slice(0, 19)
  return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function SessionsCard() {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({ queryKey: ['auth-sessions'], queryFn: authApi.sessions })
  const revoke = useMutation({
    mutationFn: (sessionId: number) => authApi.revokeSession(sessionId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['auth-sessions'] }),
  })
  const revokeOthers = useMutation({
    mutationFn: authApi.revokeOtherSessions,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['auth-sessions'] }),
  })
  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  const sessions = data ?? []
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Monitor size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Active Sessions</span>
        </div>
        <span className="bdg bdg-neutral">{sessions.length}</span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {sessions.map((session: AuthSession) => (
          <div key={session.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8 }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>Session #{session.id}</span>
                {session.current && <span className="bdg bdg-success">Current</span>}
              </div>
              <div style={{ fontSize: 11, color: 'var(--text-3)' }}>Created {formatSessionTime(session.created_at)} · Expires {formatSessionTime(session.expires_at)}</div>
            </div>
            <button className="btn btn-sm btn-outline" onClick={() => revoke.mutate(session.id)} disabled={session.current || revoke.isPending}>
              Revoke
            </button>
          </div>
        ))}
        {sessions.length === 0 && <p style={{ fontSize: 13, color: 'var(--text-3)' }}>No active sessions found.</p>}
        <button className="btn btn-sm btn-outline" onClick={() => revokeOthers.mutate()} disabled={revokeOthers.isPending || sessions.length <= 1} style={{ alignSelf: 'flex-start' }}>
          Revoke other sessions
        </button>
        {revokeOthers.data && <p style={{ fontSize: 12, color: 'var(--success)' }}>Revoked {revokeOthers.data.revoked} session(s).</p>}
        {(revoke.error || revokeOthers.error) && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{((revoke.error || revokeOthers.error) as Error).message}</p>}
      </div>
    </div>
  )
}

function PasswordCard({ userEmail }: { userEmail: string | null }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [token, setToken] = useState('')
  const [resetNext, setResetNext] = useState('')
  const [resetMsg, setResetMsg] = useState<string | null>(null)
  const change = useMutation({
    mutationFn: () => authApi.changePassword(current, next),
    onSuccess: () => { setCurrent(''); setNext('') },
  })
  const reset = useMutation({
    mutationFn: () => authApi.requestPasswordReset(userEmail ?? ''),
    onSuccess: data => setResetMsg(data.reset_token ? `Reset token: ${data.reset_token}` : 'Reset request recorded.'),
  })
  const confirmReset = useMutation({
    mutationFn: () => authApi.confirmPasswordReset(token, resetNext),
    onSuccess: () => { setToken(''); setResetNext(''); setResetMsg('Password reset completed.') },
  })
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Lock size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Password</span>
        </div>
      </div>
      <div style={{ display: 'grid', gap: 10 }}>
        <form
          style={{ display: 'grid', gap: 10 }}
          onSubmit={e => {
            e.preventDefault()
            if (current && next) change.mutate()
          }}
        >
          <label className="form-label" htmlFor="current-password">Current password</label>
          <input id="current-password" className="input" type="password" autoComplete="current-password" value={current} onChange={e => setCurrent(e.target.value)} />
          <label className="form-label" htmlFor="new-password">New password</label>
          <input id="new-password" className="input" type="password" autoComplete="new-password" value={next} onChange={e => setNext(e.target.value)} />
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="submit" className="btn btn-sm btn-outline" disabled={change.isPending || !current || !next}>
              Change password
            </button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => reset.mutate()} disabled={reset.isPending || !userEmail}>
              Request reset
            </button>
          </div>
        </form>
        <form
          style={{ display: 'grid', gap: 10 }}
          onSubmit={e => {
            e.preventDefault()
            if (token && resetNext) confirmReset.mutate()
          }}
        >
          <label className="form-label" htmlFor="password-reset-token">Reset token</label>
          <input id="password-reset-token" className="input" autoComplete="one-time-code" value={token} onChange={e => setToken(e.target.value)} />
          <label className="form-label" htmlFor="reset-new-password">New password from reset token</label>
          <input id="reset-new-password" className="input" type="password" autoComplete="new-password" value={resetNext} onChange={e => setResetNext(e.target.value)} />
          <button type="submit" className="btn btn-sm btn-ghost" disabled={confirmReset.isPending || !token || !resetNext} style={{ alignSelf: 'flex-start' }}>
            Confirm reset token
          </button>
        </form>
        {change.isSuccess && <p role="status" style={{ fontSize: 12, color: 'var(--success)' }}>Password changed.</p>}
        {change.error && <p role="alert" style={{ fontSize: 12, color: 'var(--danger)' }}>{(change.error as Error).message}</p>}
        {confirmReset.error && <p role="alert" style={{ fontSize: 12, color: 'var(--danger)' }}>{(confirmReset.error as Error).message}</p>}
        {resetMsg && <p role="status" aria-live="polite" style={{ fontSize: 12, color: 'var(--text-3)', wordBreak: 'break-all' }}>{resetMsg}</p>}
      </div>
    </div>
  )
}

function AdminUsersCard({ user }: { user: AuthUser }) {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({
    queryKey: ['admin-users'],
    queryFn: authApi.adminUsers,
    enabled: user.role === 'admin',
  })
  const [roleConfirm, setRoleConfirm] = useState<{ id: number; email: string; role: 'user' | 'admin' } | null>(null)
  const [roleConfirmInput, setRoleConfirmInput] = useState('')
  const [roleError, setRoleError] = useState<string | null>(null)
  const [deactivateTarget, setDeactivateTarget] = useState<{ id: number; email: string } | null>(null)
  const [deactivatePassword, setDeactivatePassword] = useState('')
  const [deactivateError, setDeactivateError] = useState<string | null>(null)
  const roleDialogRef = useRef<HTMLDivElement>(null)
  const deactivateDialogRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const dialog = roleConfirm ? roleDialogRef.current : deactivateTarget ? deactivateDialogRef.current : null
    if (!dialog) return
    const previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null
    dialog.querySelector<HTMLElement>('input, button')?.focus()

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        if (roleConfirm) setRoleConfirm(null)
        if (deactivateTarget) setDeactivateTarget(null)
        return
      }
      if (event.key !== 'Tab') return
      const focusable = Array.from(dialog!.querySelectorAll<HTMLElement>('input:not(:disabled), button:not(:disabled), [tabindex]:not([tabindex="-1"])'))
      if (focusable.length === 0) return
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('keydown', handleKeyDown)
      previouslyFocused?.focus()
    }
  }, [roleConfirm, deactivateTarget])
  const roleMut = useMutation({
    mutationFn: ({ id, role }: { id: number; role: 'user' | 'admin' }) => authApi.updateUserRole(id, role),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin-users'] })
      setRoleConfirm(null)
      setRoleConfirmInput('')
      setRoleError(null)
    },
    onError: (err: Error) => setRoleError(err.message),
  })
  const deactivateMut = useMutation({
    mutationFn: ({ id, email, password }: { id: number; email: string; password: string }) =>
      authApi.deactivateUser(id, email, password),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin-users'] })
      setDeactivateTarget(null)
      setDeactivatePassword('')
      setDeactivateError(null)
    },
    onError: (err: Error) => setDeactivateError(err.message),
  })
  if (user.role !== 'admin') return null
  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <ShieldCheck size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">User Roles</span>
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {(data ?? []).map((u: AdminUser) => (
          <div key={u.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8 }}>
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{u.email ?? `User #${u.id}`}</div>
              <div style={{ fontSize: 11, color: 'var(--text-3)' }}>Last login {u.last_login_at?.slice(0, 10) ?? 'never'}</div>
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <select
                className="filter-select"
                value={u.role ?? 'user'}
                aria-label={`Role for ${u.email ?? `user ${u.id}`}`}
                onChange={e => {
                  if (u.id === user.id) return
                  setRoleConfirmInput('')
                  setRoleError(null)
                  setRoleConfirm({ id: u.id, email: u.email ?? '', role: e.target.value as 'user' | 'admin' })
                }}
                disabled={roleMut.isPending || u.id === user.id}
                title={u.id === user.id ? 'You cannot change your own role' : undefined}
              >
                <option value="user">User</option>
                <option value="admin">Admin</option>
              </select>
              {u.id !== user.id && (
                <button
                  className="btn btn-sm btn-outline"
                  onClick={() => {
                    setDeactivateTarget({ id: u.id, email: u.email ?? '' })
                    setDeactivatePassword('')
                    setDeactivateError(null)
                  }}
                >
                  Deactivate
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
      {roleConfirm && (
        <div style={modalBackdropStyle} role="dialog" aria-modal="true" aria-labelledby="role-change-title" aria-describedby="role-change-description">
          <div ref={roleDialogRef} className="settings-card" style={{ width: 'min(420px, 92vw)' }}>
            <h2 id="role-change-title" className="modal-title">Confirm Role Change</h2>
            <p id="role-change-description" style={{ fontSize: 13, color: 'var(--text-2)' }}>Type {roleConfirm.email} to set role to {roleConfirm.role}.</p>
            <label className="form-label" htmlFor="role-change-confirmation">Confirmation email</label>
            <input id="role-change-confirmation" className="input" value={roleConfirmInput} onChange={e => setRoleConfirmInput(e.target.value)} />
            {roleError && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{roleError}</p>}
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button className="btn btn-sm btn-outline" onClick={() => setRoleConfirm(null)}>Cancel</button>
              <button className="btn btn-sm btn-primary" disabled={roleConfirmInput !== roleConfirm.email || roleMut.isPending} onClick={() => roleMut.mutate({ id: roleConfirm.id, role: roleConfirm.role })}>Confirm</button>
            </div>
          </div>
        </div>
      )}
      {deactivateTarget && (
        <div style={modalBackdropStyle} role="dialog" aria-modal="true" aria-labelledby="deactivate-title" aria-describedby="deactivate-description">
          <div ref={deactivateDialogRef} className="settings-card" style={{ width: 'min(420px, 92vw)' }}>
            <h2 id="deactivate-title" className="modal-title">Deactivate Account</h2>
            <p id="deactivate-description" style={{ fontSize: 13, color: 'var(--text-2)' }}>Enter your admin password to deactivate {deactivateTarget.email}.</p>
            <label className="form-label" htmlFor="deactivate-admin-password">Admin password</label>
            <input id="deactivate-admin-password" className="input" type="password" autoComplete="current-password" value={deactivatePassword} onChange={e => setDeactivatePassword(e.target.value)} />
            {deactivateError && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{deactivateError}</p>}
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button className="btn btn-sm btn-outline" onClick={() => setDeactivateTarget(null)}>Cancel</button>
              <button className="btn btn-sm btn-primary" disabled={!deactivatePassword || deactivateMut.isPending} onClick={() => deactivateMut.mutate({ id: deactivateTarget.id, email: deactivateTarget.email, password: deactivatePassword })}>Deactivate</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function PrivacyCard({ user }: { user: AuthUser }) {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({ queryKey: ['privacy'], queryFn: settingsApi.privacy })
  const cleanupTypes = useQuery({ queryKey: ['cleanup-types'], queryFn: settingsApi.cleanupTypes })
  const update = useMutation({
    mutationFn: settingsApi.updatePrivacy,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['privacy'] }),
  })
  const [clearConfirm, setClearConfirm] = useState('')
  const [backupConfirm, setBackupConfirm] = useState('')
  const [restoreConfirm, setRestoreConfirm] = useState('')
  const [restoreFile, setRestoreFile] = useState<File | null>(null)
  const [restoreFileError, setRestoreFileError] = useState<string | null>(null)
  const [cleanupType, setCleanupType] = useState<string>('all')
  const clear = useMutation({
    mutationFn: () => cleanupType === 'all'
      ? settingsApi.clearOutputs(clearConfirm)
      : settingsApi.clearOutputsByType(cleanupType, clearConfirm),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['cleanup-types'] })
      setClearConfirm('')
    },
  })
  const [purgeScope, setPurgeScope] = useState('30')
  const purge = useMutation({
    mutationFn: () => jobsApi.purge({
      older_than_days: purgeScope === '0' ? null : Number(purgeScope),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: jobKeys.all })
      qc.invalidateQueries({ queryKey: jobKeys.stats })
    },
  })
  const backup = useMutation({ mutationFn: settingsApi.backup })
  const restore = useMutation({ mutationFn: () => {
    if (!restoreFile) throw new Error('Choose a backup file first.')
    if (restoreFileError) throw new Error(restoreFileError)
    return settingsApi.restore(restoreFile, restoreConfirm)
  } })

  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  if (!data) return null

  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <DatabaseBackup size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Privacy & Data</span>
        </div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        <label>
          <span className="form-label">Inactive resume/upload retention days</span>
          <input className="input" type="number" value={data.retention_days} onChange={e => update.mutate({ ...data, retention_days: Number(e.target.value) })} />
        </label>
        <label>
          <span className="form-label">Generated output retention days</span>
          <input className="input" type="number" value={data.generated_retention_days} onChange={e => update.mutate({ ...data, generated_retention_days: Number(e.target.value) })} />
        </label>
      </div>
      <p style={{ marginTop: 7, fontSize: 11, color: 'var(--text-3)', lineHeight: 1.45 }}>
        Retention is enforced lazily when these privacy settings are viewed or saved. The first value removes expired inactive resume records and stored upload files; it does not delete jobs or the active resume record.
      </p>
      <label style={{ display: 'flex', alignItems: 'flex-start', gap: 10, marginTop: 14, padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8, background: 'var(--surface-alt)' }}>
        <input
          type="checkbox"
          checked={data.allow_training_data_use}
          onChange={e => update.mutate({ ...data, allow_training_data_use: e.target.checked })}
          style={{ marginTop: 3 }}
        />
        <span>
          <span style={{ display: 'block', fontSize: 12, fontWeight: 700, color: 'var(--text)' }}>Use my data to improve matching models</span>
          <span style={{ display: 'block', fontSize: 12, color: 'var(--text-3)', lineHeight: 1.45 }}>
            When enabled, your resume/profile details and job actions can be included in future ML/deep learning training datasets.
          </span>
        </span>
      </label>
      <div style={{ display: 'grid', gap: 10, marginTop: 14 }}>
        <div style={{ padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8, background: 'var(--surface-alt)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, marginBottom: 8 }}>
            <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--text)' }}>Generated output cleanup</span>
            <select className="filter-select" value={cleanupType} onChange={e => setCleanupType(e.target.value)} aria-label="Generated output cleanup type">
              <option value="all">All types</option>
              {(cleanupTypes.data ?? []).map(item => (
                <option key={item.artifact_type} value={item.artifact_type}>
                  {item.artifact_type} ({item.count})
                </option>
              ))}
            </select>
          </div>
          {(cleanupTypes.data ?? []).length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 8 }}>
              {cleanupTypes.data?.map(item => (
                <span key={item.artifact_type} className="bdg bdg-neutral">{item.artifact_type}: {item.count} · {formatBytes(item.bytes)}</span>
              ))}
            </div>
          )}
          <label className="form-label" htmlFor="clear-output-confirmation">Cleanup confirmation</label>
          <input id="clear-output-confirmation" className="input" value={clearConfirm} onChange={e => setClearConfirm(e.target.value)} placeholder='Type CLEAR to clear generated outputs' />
        </div>
        <button className="btn btn-sm btn-outline" onClick={() => clear.mutate()} disabled={clear.isPending || clearConfirm !== 'CLEAR'}>
          <Trash2 size={13} /> Clear {cleanupType === 'all' ? 'generated outputs' : cleanupType}
        </button>
        <div style={{ padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8, background: 'var(--surface-alt)' }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--text)', marginBottom: 4 }}>Job feed cleanup</div>
          <p style={{ fontSize: 11, color: 'var(--text-3)', lineHeight: 1.45, marginBottom: 8 }}>
            Removes stale postings from the shared job catalogue. Jobs you applied to, tailored a resume for, or wrote a cover letter for are always kept.
          </p>
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <label style={{ flex: '1 1 160px' }}>
              <span className="form-label" id="purge-scope-label">Delete</span>
              <select
                className="filter-select"
                value={purgeScope}
                onChange={e => setPurgeScope(e.target.value)}
                aria-labelledby="purge-scope-label"
                style={{ width: '100%' }}
              >
                <option value="30">Older than 30 days</option>
                <option value="14">Older than 14 days</option>
                <option value="7">Older than 7 days</option>
                <option value="0">Every job</option>
              </select>
            </label>
            <button
              className="btn btn-sm btn-outline"
              onClick={() => purge.mutate()}
              disabled={purge.isPending}
            >
              <Trash2 size={13} /> {purge.isPending ? 'Cleaning…' : 'Clean job feed'}
            </button>
          </div>
          {purge.isError && (
            <p style={{ fontSize: 11, color: 'var(--danger)', marginTop: 8 }}>{(purge.error as Error).message}</p>
          )}
          {purge.isSuccess && (
            <p style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 8 }}>
              Deleted {purge.data.deleted.toLocaleString()} job(s). Kept {purge.data.skipped_tracked.toLocaleString()} tracked,{' '}
              {purge.data.remaining.toLocaleString()} remaining.
            </p>
          )}
        </div>
        {user.role === 'admin' && (
          <>
            <label className="form-label" htmlFor="backup-confirmation">Backup confirmation</label>
            <input id="backup-confirmation" className="input" value={backupConfirm} onChange={e => setBackupConfirm(e.target.value)} placeholder='Type BACKUP to create a backup' />
            <button className="btn btn-sm btn-outline" onClick={() => backup.mutate(backupConfirm)} disabled={backup.isPending || backupConfirm !== 'BACKUP'}>
              <DatabaseBackup size={13} /> Create backup
            </button>
            <label className="form-label" htmlFor="restore-confirmation">Restore confirmation</label>
            <input id="restore-confirmation" className="input" value={restoreConfirm} onChange={e => setRestoreConfirm(e.target.value)} placeholder='Type RESTORE to enable restore' />
            <label className="btn btn-sm btn-outline" style={{ cursor: 'pointer', alignSelf: 'flex-start' }}>
              <DatabaseBackup size={13} /> Choose backup
              <input
                type="file"
                accept=".db,.sqlite,.sqlite3"
                style={{ display: 'none' }}
                onChange={e => {
                  const file = e.target.files?.[0]
                  if (!file) return
                  const validExt = /\.(db|sqlite|sqlite3)$/i.test(file.name)
                  setRestoreFile(file)
                  setRestoreFileError(validExt ? null : 'Choose a .db, .sqlite, or .sqlite3 backup file.')
                }}
              />
            </label>
            {restoreFile && <p style={{ fontSize: 12, color: restoreFileError ? 'var(--danger)' : 'var(--text-3)' }}>Selected: {restoreFile.name} · {formatBytes(restoreFile.size)}{restoreFileError ? ` — ${restoreFileError}` : ''}</p>}
            <button className="btn btn-sm btn-outline" onClick={() => restore.mutate()} disabled={restore.isPending || restoreConfirm !== 'RESTORE' || !restoreFile || Boolean(restoreFileError)}>
              {restore.isPending ? 'Restoring backup...' : 'Restore selected backup'}
            </button>
          </>
        )}
      </div>
      {clear.data && <p style={{ fontSize: 12, color: 'var(--text-3)' }}>Deleted {clear.data.deleted_files} files.</p>}
      {backup.data && <p style={{ fontSize: 12, color: 'var(--text-3)' }}>Backup: <code>{backup.data.path}</code></p>}
      {restore.isSuccess && <p style={{ fontSize: 12, color: 'var(--text-3)' }}>Restore completed.</p>}
      {restore.error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{(restore.error as Error).message}</p>}
    </div>
  )
}

function AccountDataCard() {
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState('')
  const del = useMutation({
    mutationFn: () => authApi.deleteAccount(confirm),
    onSuccess: () => { qc.clear(); window.location.href = '/' },
  })
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <FileDown size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Account Data</span>
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <button className="btn btn-sm btn-outline" onClick={() => authApi.exportAccount()} style={{ alignSelf: 'flex-start' }}>
          <Download size={13} /> Export account data
        </button>
        <label className="form-label" htmlFor="delete-account-confirmation">Account deletion confirmation</label>
        <input id="delete-account-confirmation" className="input" value={confirm} onChange={e => setConfirm(e.target.value)} placeholder='Type DELETE to deactivate account' />
        <button className="btn btn-sm btn-outline" onClick={() => del.mutate()} disabled={del.isPending || confirm !== 'DELETE'} style={{ alignSelf: 'flex-start' }}>
          <UserX size={13} /> Delete account
        </button>
        {del.error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{(del.error as Error).message}</p>}
      </div>
    </div>
  )
}

function AuditLogCard() {
  const { data, isLoading, error } = useQuery({ queryKey: ['audit-log'], queryFn: settingsApi.auditLog })
  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <ClipboardList size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Audit Log</span>
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {(data ?? []).slice(0, 25).map(ev => (
          <div key={ev.id} style={{ padding: '9px 10px', border: '1px solid var(--border)', borderRadius: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
              <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--text)' }}>{ev.event_type}</span>
              <span style={{ fontSize: 11, color: 'var(--text-3)' }}>{ev.created_at.slice(0, 19)}</span>
            </div>
            {ev.summary && <p style={{ fontSize: 12, color: 'var(--text-2)', marginTop: 3 }}>{ev.summary}</p>}
          </div>
        ))}
        {(data ?? []).length === 0 && <p style={{ fontSize: 13, color: 'var(--text-3)' }}>No audit events yet.</p>}
      </div>
    </div>
  )
}

function ModelHealthCard() {
  const { data, isLoading, error } = useQuery({ queryKey: ['model-health'], queryFn: settingsApi.modelHealth })
  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  if (!data) return null
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <ShieldCheck size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Model Artifact Health</span>
        </div>
        <span className={`bdg ${data.available && data.metadata_ok ? 'bdg-success' : 'bdg-warning'}`}>
          {data.available && data.metadata_ok ? 'Healthy' : 'Needs attention'}
        </span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {data.artifacts.map(a => (
          <div key={a.name} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '9px 10px', border: '1px solid var(--border)', borderRadius: 8 }}>
            <span style={{ fontSize: 12, color: 'var(--text-2)' }}>{a.name}</span>
            <span className={`bdg ${a.exists && a.hash_ok !== false ? 'bdg-success' : 'bdg-neutral'}`}>
              {!a.exists ? 'missing' : a.hash_ok === false ? 'hash mismatch' : 'present'}
            </span>
          </div>
        ))}
        {data.relevance_model && (
          <div style={{ padding: '9px 10px', border: '1px solid var(--border)', borderRadius: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
              <span style={{ fontSize: 12, color: 'var(--text-2)' }}>semantic relevance model</span>
              <span className={`bdg ${data.relevance_model.runtime_loadable ? 'bdg-success' : data.relevance_model.artifacts_valid ? 'bdg-warning' : 'bdg-neutral'}`}>
                {data.relevance_model.runtime_loadable
                  ? 'runtime ready'
                  : data.relevance_model.artifacts_valid
                    ? 'runtime unavailable'
                    : data.relevance_model.artifacts_present
                      ? 'invalid artifacts'
                      : 'lexical fallback'}
              </span>
            </div>
            {!data.relevance_model.runtime_loadable && (
              <p style={{ marginTop: 6, fontSize: 11, color: 'var(--text-3)' }}>
                Deep semantic inference is not active; relevance scoring uses the local fallback.
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

// ── Search profiles card ──────────────────────────────────────────────────────

function profileToForm(profile?: SearchProfile, prefs?: SettingsPreferences): SearchProfileInput {
  return {
    name: profile?.name ?? '',
    keywords: profile?.keywords ?? '',
    location: profile?.location ?? 'Vancouver, BC',
    boards: profile?.boards?.length ? profile.boards : (prefs?.default_boards ?? ['indeed', 'linkedin']),
    radius_km: profile?.radius_km ?? prefs?.default_radius_km ?? 50,
    results_per_board: profile?.results_per_board ?? prefs?.default_results_per_board ?? 50,
    remote: Boolean(profile?.remote ?? prefs?.default_remote ?? false),
    job_type: profile?.job_type ?? prefs?.default_job_type ?? null,
    is_active: Boolean(profile?.is_active ?? 1),
  }
}

function validateProfileForm(form: SearchProfileInput) {
  if (!form.name.trim()) return 'Profile name is required.'
  if (!form.keywords.trim()) return 'Keywords are required.'
  if (!form.location.trim()) return 'Location is required.'
  if (form.boards.length === 0) return 'Choose at least one job board.'
  if (form.results_per_board < 1 || form.results_per_board > 500) return 'Results per board must be between 1 and 500.'
  if (form.radius_km < 0 || form.radius_km > 500) return 'Radius must be between 0 and 500 km.'
  return null
}

function ProfileFormModal({
  profile, prefs, onClose, onSave, pending,
}: {
  profile?: SearchProfile | null
  prefs?: SettingsPreferences
  onClose: () => void
  onSave: (body: SearchProfileInput) => void
  pending: boolean
}) {
  const [form, setForm] = useState<SearchProfileInput>(() => profileToForm(profile ?? undefined, prefs))
  const error = validateProfileForm(form)
  const enabledBoards = prefs?.enabled_boards?.length ? prefs.enabled_boards : BOARD_OPTIONS.map(b => b.key)

  const set = (patch: Partial<SearchProfileInput>) => setForm(prev => ({ ...prev, ...patch }))
  const toggleBoard = (board: string) => {
    setForm(prev => ({
      ...prev,
      boards: prev.boards.includes(board) ? prev.boards.filter(b => b !== board) : [...prev.boards, board],
    }))
  }

  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(15, 23, 42, 0.45)', zIndex: 50, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 20 }}>
      <div className="settings-card" style={{ width: 'min(680px, 100%)', maxHeight: '90vh', overflowY: 'auto', boxShadow: '0 24px 80px rgba(0,0,0,0.25)' }}>
        <div className="settings-card-header">
          <span className="settings-card-title">{profile ? 'Edit Search Profile' : 'New Search Profile'}</span>
          <button className="btn btn-sm btn-outline" onClick={onClose} disabled={pending}>Close</button>
        </div>

        <div style={{ display: 'grid', gap: 12 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
            <label>
              <span className="form-label">Profile name</span>
              <input className="input" value={form.name} onChange={e => set({ name: e.target.value })} />
            </label>
            <label>
              <span className="form-label">Location</span>
              <input className="input" value={form.location} onChange={e => set({ location: e.target.value })} />
            </label>
          </div>
          <label>
            <span className="form-label">Keywords</span>
            <input className="input" value={form.keywords} onChange={e => set({ keywords: e.target.value })} />
          </label>

          <div>
            <span className="form-label">Job boards</span>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 8 }}>
              {BOARD_OPTIONS.map(board => (
                <label key={board.key} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '9px 10px', border: '1px solid var(--border)', borderRadius: 8, color: enabledBoards.includes(board.key) ? 'var(--text-2)' : 'var(--text-3)', background: 'var(--surface-alt)' }}>
                  <input
                    type="checkbox"
                    checked={form.boards.includes(board.key)}
                    disabled={!enabledBoards.includes(board.key)}
                    onChange={() => toggleBoard(board.key)}
                    style={{ accentColor: 'var(--accent)' }}
                  />
                  {board.label}
                </label>
              ))}
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
            <label>
              <span className="form-label">Results/board</span>
              <input className="input" type="number" min={1} max={500} value={form.results_per_board} onChange={e => set({ results_per_board: Number(e.target.value) })} />
            </label>
            <label>
              <span className="form-label">Radius km</span>
              <input className="input" type="number" min={0} max={500} value={form.radius_km} onChange={e => set({ radius_km: Number(e.target.value) })} />
            </label>
            <label>
              <span className="form-label">Job type</span>
              <select className="filter-select" value={form.job_type ?? ''} onChange={e => set({ job_type: e.target.value || null })}>
                {JOB_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
              </select>
            </label>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12 }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-2)' }}>
              <input type="checkbox" checked={form.remote} onChange={e => set({ remote: e.target.checked })} style={{ accentColor: 'var(--accent)' }} />
              Remote only
            </label>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-2)' }}>
              <input type="checkbox" checked={form.is_active} onChange={e => set({ is_active: e.target.checked })} style={{ accentColor: 'var(--accent)' }} />
              Active profile
            </label>
          </div>

          {error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{error}</p>}
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <button className="btn btn-sm btn-outline" onClick={onClose} disabled={pending}>Cancel</button>
            <button className="btn btn-sm btn-primary" onClick={() => onSave(form)} disabled={pending || Boolean(error)}>
              {pending ? 'Saving...' : 'Save profile'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

function ProfileRow({ profile, onEdit }: { profile: SearchProfile; onEdit: () => void }) {
  const qc = useQueryClient()

  const toggle = useMutation({
    mutationFn: () => profile.is_active
      ? settingsApi.deactivateProfile(profile.name)
      : settingsApi.activateProfile(profile.name),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings-profiles'] }),
  })

  const scrape = useMutation({
    mutationFn: () => settingsApi.scrapeProfile(profile.name),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['settings-tasks'] })
      qc.invalidateQueries({ queryKey: ['settings-profiles'] })
    },
  })

  const remove = useMutation({
    mutationFn: () => settingsApi.deleteProfile(profile.name),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings-profiles'] }),
  })

  return (
    <tr
      style={{ borderBottom: '1px solid var(--border)' }}
      onMouseEnter={e => (e.currentTarget.style.background = 'var(--surface-alt)')}
      onMouseLeave={e => (e.currentTarget.style.background = 'var(--surface)')}
    >
      <td className="search-profile-cell search-profile-name-cell">
        <div style={{ fontWeight: 600, color: 'var(--text)', marginBottom: 3 }}>{profile.name}</div>
        {profile.keywords && (
          <div className="search-profile-keywords" title={profile.keywords}>{profile.keywords}</div>
        )}
      </td>
      <td className="search-profile-cell search-profile-location">{profile.location ?? '—'}</td>
      <td className="search-profile-cell search-profile-results">
        {profile.results_per_board ?? '—'}
        <div className="search-profile-boards" title={profile.boards.join(', ')}>{profile.boards.join(', ')}</div>
      </td>
      <td className="search-profile-cell search-profile-last-run">{profile.last_run_at?.slice(0, 10) ?? 'Never'}</td>
      <td className="search-profile-cell search-profile-toggle">
        {/* CSS toggle switch */}
        <button
          onClick={() => toggle.mutate()}
          disabled={toggle.isPending}
          style={{
            width: 36, height: 20, borderRadius: 99, border: 'none', cursor: 'pointer', position: 'relative',
            background: profile.is_active ? 'var(--success)' : 'var(--border)', transition: 'background 0.2s',
          }}
        >
          <div style={{
            position: 'absolute', top: 2, left: profile.is_active ? 18 : 2,
            width: 16, height: 16, borderRadius: '50%', background: 'white',
            transition: 'left 0.2s', boxShadow: '0 1px 3px rgba(0,0,0,0.2)',
          }} />
        </button>
      </td>
      <td className="search-profile-cell search-profile-actions-cell">
        <div className="search-profile-actions">
          <button className="btn btn-sm btn-outline" onClick={() => scrape.mutate()} disabled={scrape.isPending} title="Run scrape"><Play size={12} /></button>
          <button className="btn btn-sm btn-outline" onClick={onEdit} title="Edit profile"><Pencil size={12} /></button>
          <button className="btn btn-sm btn-outline" onClick={() => remove.mutate()} disabled={remove.isPending} title="Delete profile"><Trash2 size={12} /></button>
        </div>
      </td>
    </tr>
  )
}

function SearchProfilesCard({ autoCreate = false }: { autoCreate?: boolean }) {
  const qc = useQueryClient()
  const prefs = useQuery({ queryKey: ['settings-preferences'], queryFn: settingsApi.preferences })
  const { data, isLoading, error } = useQuery({
    queryKey: ['settings-profiles'],
    queryFn: settingsApi.profiles,
  })
  const [editing, setEditing] = useState<SearchProfile | null | undefined>(() => autoCreate ? null : undefined)

  const create = useMutation({
    mutationFn: settingsApi.createProfile,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['settings-profiles'] }); setEditing(undefined) },
  })
  const update = useMutation({
    mutationFn: ({ name, body }: { name: string; body: SearchProfileInput }) => settingsApi.updateProfile(name, body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['settings-profiles'] }); setEditing(undefined) },
  })

  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />

  const activeCount = (data ?? []).filter((p: SearchProfile) => p.is_active).length

  return (
    <div className="settings-card" id="search-profiles">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Search size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Search Profiles</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span className="bdg bdg-neutral">{activeCount} active</span>
          <button className="btn btn-sm btn-outline" onClick={() => setEditing(null)} disabled={create.isPending}>
            <Plus size={12} /> Add
          </button>
        </div>
      </div>

      {(!data || data.length === 0) ? (
        <div style={{ padding: '24px', textAlign: 'center' }}>
          <p style={{ fontSize: 13, color: 'var(--text-3)', marginBottom: 6 }}>No search profiles yet.</p>
          <p style={{ fontSize: 12, color: 'var(--text-3)' }}>
            Add one: <code>python main.py profile add</code>
          </p>
        </div>
      ) : (
        <div className="search-profile-table-wrap">
          <table className="search-profile-table">
            <thead>
              <tr style={{ background: 'var(--surface-alt)', borderBottom: '1px solid var(--border)' }}>
                {['Profile', 'Location', 'Results/board', 'Last run', 'Active', 'Actions'].map(h => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.map((p: SearchProfile) => <ProfileRow key={p.id} profile={p} onEdit={() => setEditing(p)} />)}
            </tbody>
          </table>
        </div>
      )}

      <div className="search-profile-cli-hint">
        <Terminal size={11} style={{ flexShrink: 0 }} />
        <span>CLI: <code>python main.py profile add</code> · <code>python main.py scrape --all</code></span>
      </div>

      {editing !== undefined && (
        <ProfileFormModal
          profile={editing}
          prefs={prefs.data}
          onClose={() => setEditing(undefined)}
          onSave={body => editing ? update.mutate({ name: editing.name, body }) : create.mutate(body)}
          pending={create.isPending || update.isPending}
        />
      )}
      {(create.error || update.error) && <p style={{ fontSize: 12, color: 'var(--danger)', marginTop: 8 }}>{((create.error || update.error) as Error).message}</p>}
    </div>
  )
}

// ── Cost model card ───────────────────────────────────────────────────────────

function CostModelCard() {
  const items = [
    { label: 'Scam scoring (LLM)',  cost: '~$1',  period: '/month', color: 'var(--accent)', note: '~500 jobs × Haiku' },
    { label: 'Resume tailoring',    cost: '~$2',  period: '/month', color: 'var(--accent)', note: 'Per-job Sonnet calls' },
    { label: 'ML inference',        cost: 'Free', period: '',       color: 'var(--success)', note: 'Runs locally' },
    { label: 'Rule-based scoring',  cost: 'Free', period: '',       color: 'var(--success)', note: 'No API calls' },
  ]
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <CircleDollarSign size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Estimated Cost</span>
        </div>
        <span className="bdg bdg-success">~$3/month total</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        {items.map(item => (
          <div key={item.label} style={{ padding: '14px 16px', background: 'var(--surface-alt)', borderRadius: 10, border: '1px solid var(--border)' }}>
            <div style={{ fontSize: 12, color: 'var(--text-2)', fontWeight: 500, marginBottom: 8 }}>{item.label}</div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
              <span style={{ fontWeight: 800, fontSize: 22, color: item.color, lineHeight: 1 }}>{item.cost}</span>
              {item.period && <span style={{ fontSize: 11, color: 'var(--text-3)', fontWeight: 500 }}>{item.period}</span>}
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 4 }}>{item.note}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

// ── Export defaults card ──────────────────────────────────────────────────────

function ExportDefaultsCard() {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({ queryKey: ['settings-preferences'], queryFn: settingsApi.preferences })
  const save = useMutation({
    mutationFn: (newFmt: ExportFmt) => {
      if (!data) throw new Error('Preferences are still loading.')
      return settingsApi.updatePreferences({ ...data, export_default_format: newFmt })
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings-preferences'] }),
  })

  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  if (!data) return null
  const fmt = data.export_default_format

  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Download size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Export Defaults</span>
        </div>
        {save.isSuccess && (
          <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--success)', display: 'flex', alignItems: 'center', gap: 4 }}>
            <CheckCircle size={12} /> Saved
          </span>
        )}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <p style={{ fontSize: 13, color: 'var(--text-2)', lineHeight: 1.6 }}>
          Default format used when downloading resume versions from the History tab.
          Stored on your account so it follows you across browsers.
        </p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          {EXPORT_FORMATS.map(f => (
            <button
              key={f}
              onClick={() => save.mutate(f)}
              disabled={save.isPending}
              className={`btn btn-sm ${fmt === f ? 'btn-primary' : 'btn-outline'}`}
            >
              {f.toUpperCase()}
            </button>
          ))}
        </div>
        <p style={{ fontSize: 12, color: 'var(--text-3)' }}>
          Currently: <strong style={{ color: 'var(--text)' }}>{FMT_LABELS[fmt]}</strong>
        </p>
      </div>
    </div>
  )
}

function PreferencesCard() {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({ queryKey: ['settings-preferences'], queryFn: settingsApi.preferences })
  const save = useMutation({
    mutationFn: settingsApi.updatePreferences,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings-preferences'] }),
  })
  const [draft, setDraft] = useState<SettingsPreferences | null>(null)
  const prefs = draft ?? data ?? null

  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  if (!prefs) return null

  const set = (patch: Partial<SettingsPreferences>) => setDraft(prev => ({ ...(prev ?? prefs), ...patch }))
  const toggleEnabledBoard = (board: string) => {
    const current = new Set(prefs.enabled_boards)
    if (current.has(board)) current.delete(board)
    else current.add(board)
    set({ enabled_boards: Array.from(current) })
  }
  const toggleDefaultBoard = (board: string) => {
    const current = new Set(prefs.default_boards)
    if (current.has(board)) current.delete(board)
    else current.add(board)
    set({ default_boards: Array.from(current) })
  }

  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Terminal size={15} style={{ color: 'var(--accent)' }} />
          <span className="settings-card-title">Search & Model Defaults</span>
        </div>
        {save.isSuccess && <span className="bdg bdg-success">Saved</span>}
      </div>

      <div style={{ display: 'grid', gap: 16 }}>
        <section>
          <p style={{ fontSize: 12, fontWeight: 700, color: 'var(--text)', marginBottom: 8 }}>Scrape defaults</p>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
            <label>
              <span className="form-label">Results/board</span>
              <input className="input" type="number" min={1} max={500} value={prefs.default_results_per_board} onChange={e => set({ default_results_per_board: Number(e.target.value) })} />
            </label>
            <label>
              <span className="form-label">Radius km</span>
              <input className="input" type="number" min={0} max={500} value={prefs.default_radius_km} onChange={e => set({ default_radius_km: Number(e.target.value) })} />
            </label>
            <label>
              <span className="form-label">Default type</span>
              <select className="filter-select" value={prefs.default_job_type ?? ''} onChange={e => set({ default_job_type: e.target.value || null })}>
                {JOB_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
              </select>
            </label>
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-2)', marginTop: 10 }}>
            <input type="checkbox" checked={prefs.default_remote} onChange={e => set({ default_remote: e.target.checked })} style={{ accentColor: 'var(--accent)' }} />
            Default new profiles to remote only
          </label>
        </section>

        <section>
          <p style={{ fontSize: 12, fontWeight: 700, color: 'var(--text)', marginBottom: 8 }}>Job board settings</p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8 }}>
            {BOARD_OPTIONS.map(board => (
              <div key={board.key} style={{ padding: '9px 10px', border: '1px solid var(--border)', borderRadius: 8, background: 'var(--surface-alt)', display: 'grid', gap: 6 }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-2)' }}>
                  <input type="checkbox" checked={prefs.enabled_boards.includes(board.key)} onChange={() => toggleEnabledBoard(board.key)} style={{ accentColor: 'var(--accent)' }} />
                  Enabled {board.label}
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: 'var(--text-3)' }}>
                  <input type="checkbox" checked={prefs.default_boards.includes(board.key)} disabled={!prefs.enabled_boards.includes(board.key)} onChange={() => toggleDefaultBoard(board.key)} style={{ accentColor: 'var(--accent)' }} />
                  New profile default
                </label>
              </div>
            ))}
          </div>
        </section>

        <section>
          <p style={{ fontSize: 12, fontWeight: 700, color: 'var(--text)', marginBottom: 8 }}>API/model settings</p>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
            <label>
              <span className="form-label">Scam model</span>
              <input className="input" value={prefs.scam_model} onChange={e => set({ scam_model: e.target.value })} />
            </label>
            <label>
              <span className="form-label">Resume model</span>
              <input className="input" value={prefs.resume_model} onChange={e => set({ resume_model: e.target.value })} />
            </label>
            <label>
              <span className="form-label">LLM requests/min</span>
              <input className="input" type="number" min={1} max={120} value={prefs.llm_requests_per_minute} onChange={e => set({ llm_requests_per_minute: Number(e.target.value) })} />
            </label>
            <label>
              <span className="form-label">Max output tokens</span>
              <input className="input" type="number" min={50} max={4000} value={prefs.llm_max_output_tokens} onChange={e => set({ llm_max_output_tokens: Number(e.target.value) })} />
            </label>
          </div>
          <p style={{ fontSize: 12, color: 'var(--text-3)', lineHeight: 1.5, marginTop: 8 }}>
            These account preferences document intended defaults. Runtime model changes still require matching server environment variables before hosted use.
          </p>
        </section>

        <button className="btn btn-sm btn-primary" onClick={() => save.mutate(prefs)} disabled={save.isPending || prefs.default_boards.length === 0 || prefs.enabled_boards.length === 0} style={{ justifySelf: 'flex-start' }}>
          Save defaults
        </button>
        {save.error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{(save.error as Error).message}</p>}
      </div>
    </div>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────

export function Settings({ user }: { user: AuthUser }) {
  const location = useLocation()
  const autoCreateSearchProfile = new URLSearchParams(location.search).get('newSearchProfile') === '1'

  useEffect(() => {
    if (location.hash !== '#search-profiles') return
    window.setTimeout(() => {
      document.getElementById('search-profiles')?.scrollIntoView({ block: 'start' })
    }, 0)
  }, [location.hash])

  return (
    <div className="scroll-page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Settings</h1>
          <p className="page-subtitle">Authentication, privacy controls, and search profiles</p>
        </div>
      </div>
      <div className="page-content page-content-narrow">
        <AccountCard user={user} />
        <LinkedProvidersCard />
        <SessionsCard />
        <PasswordCard userEmail={user.email} />
        <AccountDataCard />
        <AdminUsersCard user={user} />
        <ApiStatusCard />
        <DeploymentReadinessCard />
        <PreferencesCard />
        <ExportDefaultsCard />
        <PrivacyCard user={user} />
        <AuditLogCard />
        <ModelHealthCard />
        <SearchProfilesCard key={autoCreateSearchProfile ? 'new-search-profile' : 'search-profiles'} autoCreate={autoCreateSearchProfile} />
        <CostModelCard />
      </div>
    </div>
  )
}
