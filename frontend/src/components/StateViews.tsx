import type { ReactNode } from 'react'
import { AlertCircle, Inbox } from 'lucide-react'

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" aria-label={label} style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10, padding: '48px 0', color: 'var(--text-3)' }}>
      <div style={{
        width: 28, height: 28, borderRadius: '50%',
        border: '2.5px solid var(--border)',
        borderTopColor: 'var(--accent)',
        animation: 'spin 0.75s linear infinite',
      }} />
      <span style={{ fontSize: 13 }}>{label}</span>
    </div>
  )
}

function friendlyError(message: string) {
  if (/Failed to fetch|NetworkError|Load failed/i.test(message)) return 'Could not reach the local API. Check that the backend is running, then try again.'
  if (/401|Authentication required|Unauthorized/i.test(message)) return 'Your session is not active. Log in again to continue.'
  if (/403|Admin access required|Forbidden/i.test(message)) return 'You do not have permission to use this action.'
  return message
}

export function ErrorBanner({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <div role="alert" aria-live="assertive" style={{
      display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12,
      padding: '10px 14px', borderRadius: 10,
      background: 'var(--danger-subtle)', border: '1px solid var(--danger)',
      color: 'var(--danger)', fontSize: 13,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <AlertCircle size={15} style={{ flexShrink: 0 }} />
        <span>{friendlyError(message)}</span>
      </div>
      {action}
    </div>
  )
}

export function Empty({
  message = 'Nothing here yet.',
  detail,
  action,
}: {
  message?: string
  detail?: string
  action?: ReactNode
}) {
  return (
    <div role="status" style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
      gap: 10, padding: '48px 24px', color: 'var(--text-3)', textAlign: 'center',
    }}>
      <Inbox size={32} strokeWidth={1.5} />
      <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--text-2)' }}>{message}</span>
      {detail && <span style={{ fontSize: 12, maxWidth: 360, lineHeight: 1.5 }}>{detail}</span>}
      {action}
    </div>
  )
}
