import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CheckCircle2, ChevronDown, ListChecks, Loader2, XCircle, X } from 'lucide-react'
import { settingsApi, type TaskRecord } from '../api/settings'

function taskIcon(task: TaskRecord) {
  if (task.status === 'failed') return <XCircle size={13} style={{ color: 'var(--danger)' }} />
  if (task.status === 'succeeded') return <CheckCircle2 size={13} style={{ color: 'var(--success)' }} />
  return <Loader2 size={13} style={{ color: 'var(--warning)', animation: 'spin 0.9s linear infinite' }} />
}

function taskProgress(task: TaskRecord) {
  const current = task.progress_current
  const total = task.progress_total
  if (typeof current !== 'number' || typeof total !== 'number' || total <= 0) return null
  const pct = Math.max(0, Math.min(100, Math.round((current / total) * 100)))
  return { current, total, pct }
}

export function GlobalTaskCenter() {
  const [open, setOpen] = useState(false)
  const [dismissedIdle, setDismissedIdle] = useState(false)
  const { data } = useQuery({
    queryKey: ['settings-tasks'],
    queryFn: settingsApi.tasks,
    refetchInterval: 5000,
  })
  const tasks = useMemo(() => data ?? [], [data])
  const active = useMemo(() => tasks.filter(t => ['queued', 'running'].includes(t.status)), [tasks])
  const failed = useMemo(() => tasks.filter(t => t.status === 'failed'), [tasks])
  const latestTerminal = useMemo(() => tasks.find(t => !['queued', 'running'].includes(t.status)), [tasks])
  const visible = useMemo(() => {
    if (!open) return active.slice(0, 3)
    const ordered = [...active]
    if (latestTerminal && !ordered.some(t => t.id === latestTerminal.id)) ordered.push(latestTerminal)
    return ordered.slice(0, 4)
  }, [active, latestTerminal, open])
  const hasTasks = active.length > 0 || Boolean(latestTerminal)
  const shouldShow = active.length > 0 || (open && hasTasks) || Boolean(latestTerminal && !dismissedIdle)

  if (!shouldShow || (dismissedIdle && active.length === 0)) return null

  return (
    <div style={{ position: 'fixed', right: 16, bottom: 16, zIndex: 80, width: 'min(360px, calc(100vw - 32px))' }}>
      <div className="settings-card" style={{ padding: 12, boxShadow: 'var(--shadow-lg)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => setOpen(v => !v)}
            aria-expanded={open}
            aria-label="Open background task status"
            style={{ flex: 1, justifyContent: 'space-between' }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <ListChecks size={14} />
              Background tasks
              {active.length > 0 && <span className="bdg bdg-warning">{active.length} active</span>}
              {failed.length > 0 && active.length > 0 && <span className="bdg bdg-danger">{failed.length} failed</span>}
              {active.length === 0 && latestTerminal && <span className={latestTerminal.status === 'failed' ? 'bdg bdg-danger' : 'bdg bdg-success'}>{latestTerminal.status}</span>}
            </span>
            <ChevronDown size={14} style={{ transform: open ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }} />
          </button>
          {active.length === 0 && (
            <button
              type="button"
              className="icon-btn"
              onClick={() => setDismissedIdle(true)}
              aria-label="Dismiss background task status"
            >
              <X size={14} />
            </button>
          )}
        </div>

        {(open || active.length > 0) && (
          <div style={{ display: 'grid', gap: 6, marginTop: 8 }}>
            {visible.map(task => {
              const progress = taskProgress(task)
              return (
                <div key={task.id} style={{ display: 'grid', gap: 3, padding: '8px 9px', border: '1px solid var(--border)', borderRadius: 8, background: 'var(--surface-alt)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 700, color: 'var(--text)' }}>
                      {taskIcon(task)}
                      {task.label ?? task.kind}
                    </span>
                    <span style={{ fontSize: 11, color: 'var(--text-3)' }}>{task.status}</span>
                  </div>
                  {progress && (
                    <div style={{ display: 'grid', gap: 3 }}>
                      <div
                        role="progressbar"
                        aria-label={`${task.label ?? task.kind} progress`}
                        aria-valuemin={0}
                        aria-valuemax={progress.total}
                        aria-valuenow={progress.current}
                        style={{ height: 6, borderRadius: 999, overflow: 'hidden', background: 'var(--border)' }}
                      >
                        <div
                          style={{
                            width: `${progress.pct}%`,
                            height: '100%',
                            borderRadius: 'inherit',
                            background: 'var(--warning)',
                            transition: 'width 0.25s ease',
                          }}
                        />
                      </div>
                      <span style={{ fontSize: 11, color: 'var(--text-3)' }}>
                        {progress.current} of {progress.total} / {progress.pct}%
                      </span>
                    </div>
                  )}
                  {(task.message || task.error) && (
                    <span style={{ fontSize: 11, color: task.error ? 'var(--danger)' : 'var(--text-3)' }}>{task.error ?? task.message}</span>
                  )}
                </div>
              )
            })}
            {visible.length === 0 && (
              <span style={{ fontSize: 12, color: 'var(--text-3)', padding: 6 }}>
                No queued background work. This fills when long actions like scrape runs, score-all batches, resume tailoring, or cover-letter generation are queued.
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
