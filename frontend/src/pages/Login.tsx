import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AlertTriangle, KeyRound, RotateCcw } from 'lucide-react'
import { authApi, type AuthUser } from '../api/auth'

type Props = {
  onAuth: (user: AuthUser) => void
}

function GoogleLogo() {
  return (
    <svg width="15" height="15" viewBox="0 0 18 18" aria-hidden="true">
      <path fill="#4285F4" d="M17.64 9.2c0-.63-.06-1.24-.16-1.82H9v3.44h4.84a4.14 4.14 0 0 1-1.79 2.72v2.26h2.9c1.7-1.57 2.69-3.88 2.69-6.6z" />
      <path fill="#34A853" d="M9 18c2.43 0 4.47-.8 5.96-2.2l-2.9-2.26c-.8.54-1.84.86-3.06.86-2.35 0-4.34-1.58-5.05-3.72H.96v2.33A9 9 0 0 0 9 18z" />
      <path fill="#FBBC05" d="M3.95 10.68A5.41 5.41 0 0 1 3.67 9c0-.58.1-1.15.28-1.68V4.99H.96A9 9 0 0 0 0 9c0 1.45.35 2.82.96 4.01l2.99-2.33z" />
      <path fill="#EA4335" d="M9 3.58c1.32 0 2.5.45 3.44 1.35l2.58-2.58A8.65 8.65 0 0 0 9 0 9 9 0 0 0 .96 4.99l2.99 2.33C4.66 5.18 6.65 3.58 9 3.58z" />
    </svg>
  )
}

function AppleLogo() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="currentColor" d="M16.37 1.43c0 1.13-.42 2.18-1.25 3.13-.99 1.12-2.18 1.77-3.43 1.67-.05-1.08.45-2.24 1.25-3.13.86-.96 2.35-1.68 3.43-1.67zM20.8 17.14c-.55 1.25-.82 1.8-1.53 2.9-.99 1.52-2.38 3.42-4.1 3.44-1.53.02-1.93-1-4.01-.99-2.08.01-2.52 1.01-4.05.99-1.72-.02-3.04-1.73-4.03-3.25-2.76-4.24-3.05-9.22-1.35-11.87 1.2-1.88 3.1-2.98 4.89-2.98 1.82 0 2.97 1 4.48 1 1.46 0 2.35-1 4.46-1 1.59 0 3.28.87 4.48 2.36-3.94 2.16-3.3 7.78.76 9.4z" />
    </svg>
  )
}

function MicrosoftLogo() {
  return (
    <svg width="15" height="15" viewBox="0 0 23 23" aria-hidden="true">
      <path fill="#F25022" d="M1 1h10v10H1z" />
      <path fill="#7FBA00" d="M12 1h10v10H12z" />
      <path fill="#00A4EF" d="M1 12h10v10H1z" />
      <path fill="#FFB900" d="M12 12h10v10H12z" />
    </svg>
  )
}

function LinkedInLogo() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#0A66C2" d="M20.45 20.45h-3.56v-5.58c0-1.33-.03-3.04-1.85-3.04-1.85 0-2.13 1.44-2.13 2.94v5.68H9.35V9h3.41v1.56h.05c.48-.9 1.64-1.85 3.37-1.85 3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 1 1 0-4.13 2.06 2.06 0 0 1 0 4.13zM7.12 20.45H3.56V9h3.56v11.45zM22.23 0H1.77C.79 0 0 .77 0 1.72v20.56C0 23.23.79 24 1.77 24h20.46c.98 0 1.77-.77 1.77-1.72V1.72C24 .77 23.21 0 22.23 0z" />
    </svg>
  )
}

const providers = [
  { id: 'google', label: 'Google', Logo: GoogleLogo },
  { id: 'apple', label: 'Apple', Logo: AppleLogo },
  { id: 'microsoft', label: 'Microsoft', Logo: MicrosoftLogo },
  { id: 'linkedin', label: 'LinkedIn', Logo: LinkedInLogo },
]

const oauthErrorMessages: Record<string, { title: string; message: string }> = {
  access_denied: {
    title: 'Sign-in was cancelled',
    message: 'Google did not grant access. You can try again whenever you are ready.',
  },
  session_expired: {
    title: 'Sign-in session expired',
    message: 'The sign-in request could not be securely verified. Start a new sign-in attempt.',
  },
  token_exchange_failed: {
    title: 'Google could not complete sign-in',
    message: 'The secure exchange with Google failed. Please try again.',
  },
  id_token_invalid: {
    title: 'Google response could not be verified',
    message: 'No account was signed in. Please retry so Google can issue a fresh secure response.',
  },
  account_not_allowed: {
    title: 'Account not authorized',
    message: 'This private deployment only allows its configured owner account.',
  },
  provider_unavailable: {
    title: 'Google sign-in is temporarily unavailable',
    message: 'The provider or its configuration could not be reached. You can retry or use your password.',
  },
  oauth_failed: {
    title: 'Sign-in could not be completed',
    message: 'No account was signed in. Please retry or use your email and password.',
  },
}

function readOauthFailure() {
  const params = new URLSearchParams(window.location.search)
  const code = params.get('oauth_error')
  if (!code) return null
  const provider = providers.find(item => item.id === params.get('provider')) ?? providers[0]
  const details = oauthErrorMessages[code] ?? oauthErrorMessages.oauth_failed
  return {
    provider: provider.id,
    providerLabel: provider.label,
    title: details.title.replaceAll('Google', provider.label),
    message: details.message.replaceAll('Google', provider.label),
  }
}

export function Login({ onAuth }: Props) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [resetMessage, setResetMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [oauthFailure, setOauthFailure] = useState(readOauthFailure)
  const oauthFailureRef = useRef<HTMLElement>(null)

  useEffect(() => {
    document.title = oauthFailure ? 'Sign-in problem | JobHunter AI' : 'Sign in | JobHunter AI'
    if (!oauthFailure) return
    const frame = window.requestAnimationFrame(() => oauthFailureRef.current?.focus())
    return () => window.cancelAnimationFrame(frame)
  }, [oauthFailure])

  function dismissOauthFailure() {
    const url = new URL(window.location.href)
    url.searchParams.delete('oauth_error')
    url.searchParams.delete('provider')
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`)
    setOauthFailure(null)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setResetMessage(null)
    setBusy(true)
    try {
      const user = mode === 'login'
        ? await authApi.login(email, password)
        : await authApi.register(email, password)
      onAuth(user)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function requestReset() {
    setError(null)
    setResetMessage(null)
    setBusy(true)
    try {
      const result = await authApi.requestPasswordReset(email)
      const localToken = result.reset_token ? ` Local reset token: ${result.reset_token}` : ''
      setResetMessage(`If an account exists, reset instructions will be sent.${localToken}`)
    } catch {
      setResetMessage('If an account exists, reset instructions will be sent.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-screen">
      <div className="settings-card auth-card">
        <div className="settings-card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <KeyRound size={17} style={{ color: 'var(--accent)' }} />
            <span className="settings-card-title">JobHunter AI</span>
          </div>
          <span className="bdg bdg-neutral">Private</span>
        </div>

        {oauthFailure && (
          <section
            ref={oauthFailureRef}
            className="auth-oauth-error"
            role="alert"
            aria-labelledby="oauth-error-title"
            tabIndex={-1}
          >
            <AlertTriangle size={20} aria-hidden="true" />
            <div>
              <h1 id="oauth-error-title">{oauthFailure.title}</h1>
              <p>{oauthFailure.message}</p>
              <div className="auth-oauth-error-actions">
                <a className="btn btn-sm btn-primary" href={authApi.oauthUrl(oauthFailure.provider)}>
                  <RotateCcw size={14} aria-hidden="true" />
                  Try {oauthFailure.providerLabel} again
                </a>
                <button className="btn btn-sm btn-ghost" type="button" onClick={dismissOauthFailure}>
                  Use email and password
                </button>
              </div>
            </div>
          </section>
        )}

        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label className="form-label" htmlFor="auth-email">Email</label>
          <input id="auth-email" className="input" value={email} onChange={e => { setEmail(e.target.value); setResetMessage(null) }} type="email" autoComplete="email" required />
          <label className="form-label" htmlFor="auth-password">Password</label>
          <input id="auth-password" className="input" value={password} onChange={e => setPassword(e.target.value)} type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} required />
          {error && <p role="alert" style={{ color: 'var(--danger)', fontSize: 12, margin: 0 }}>{error}</p>}
          {resetMessage && <p role="status" aria-live="polite" style={{ color: 'var(--success)', fontSize: 12, margin: 0, overflowWrap: 'anywhere' }}>{resetMessage}</p>}
          <button className="btn btn-md btn-primary" disabled={busy} type="submit">
            {mode === 'login' ? 'Log in' : 'Create account'}
          </button>
        </form>

        <div className="auth-provider-grid">
          {providers.map(provider => {
            const Logo = provider.Logo
            return (
              <a
                key={provider.id}
                data-testid={`oauth-btn-${provider.id}`}
                className="btn btn-sm btn-outline"
                href={authApi.oauthUrl(provider.id, mode)}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 8,
                  textDecoration: 'none',
                }}
              >
                <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flex: '0 0 auto' }}><Logo /></span>
                <span style={{ lineHeight: 1.2 }}>{mode === 'login' ? 'Log in' : 'Sign up'} with {provider.label}</span>
              </a>
            )
          })}
        </div>

        <button
          className="btn btn-sm btn-outline"
          style={{ marginTop: 16, width: '100%', justifyContent: 'center' }}
          onClick={() => {
            setError(null)
            setResetMessage(null)
            setMode(mode === 'login' ? 'register' : 'login')
          }}
        >
          {mode === 'login' ? 'Sign up' : 'Use an existing account'}
        </button>
        {mode === 'login' && (
          <button
            className="btn btn-sm btn-ghost"
            style={{ marginTop: 8, width: '100%', justifyContent: 'center' }}
            onClick={requestReset}
            disabled={busy || !email.trim()}
          >
            Forgot password?
          </button>
        )}
      </div>
    </div>
  )
}
