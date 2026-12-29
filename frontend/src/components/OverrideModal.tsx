import { useEffect, useId, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle, X, XCircle } from 'lucide-react'
import { scamApi } from '../api/scam'

interface Props {
  jobId: number
  jobTitle: string | null
  onClose: () => void
}

type Verdict = 'safe' | 'suspicious' | 'scam'

const VERDICTS: { value: Verdict; label: string; icon: React.ReactNode; flag: boolean; defaultReason: string; cls: string }[] = [
  {
    value: 'safe',
    label: 'Safe',
    icon: <CheckCircle size={16} />,
    flag: false,
    defaultReason: 'Manually verified — legitimate posting.',
    cls: 'btn-success',
  },
  {
    value: 'suspicious',
    label: 'Suspicious',
    icon: <AlertTriangle size={16} />,
    flag: false,
    defaultReason: 'Looks suspicious but not confirmed scam.',
    cls: 'btn-warning',
  },
  {
    value: 'scam',
    label: 'Confirmed Scam',
    icon: <XCircle size={16} />,
    flag: true,
    defaultReason: 'Manually confirmed scam.',
    cls: 'btn-danger',
  },
]

export function OverrideModal({ jobId, jobTitle, onClose }: Props) {
  const qc = useQueryClient()
  const [verdict, setVerdict] = useState<Verdict>('safe')
  const [reason, setReason] = useState(VERDICTS[0].defaultReason)
  const dialogRef = useRef<HTMLDivElement>(null)
  const titleId = useId()
  const descriptionId = useId()
  const reasonId = useId()

  useEffect(() => {
    const previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const dialog = dialogRef.current
    dialog?.querySelector<HTMLElement>('button, textarea')?.focus()

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }
      if (event.key !== 'Tab' || !dialog) return

      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>('button:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'))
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
  }, [onClose])

  function handleVerdictChange(v: Verdict) {
    setVerdict(v)
    setReason(VERDICTS.find(x => x.value === v)!.defaultReason)
  }

  function handleVerdictKeyDown(event: React.KeyboardEvent<HTMLButtonElement>, index: number) {
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    let nextIndex: number
    if (event.key === 'Home') nextIndex = 0
    else if (event.key === 'End') nextIndex = VERDICTS.length - 1
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') nextIndex = (index - 1 + VERDICTS.length) % VERDICTS.length
    else nextIndex = (index + 1) % VERDICTS.length
    const next = VERDICTS[nextIndex]
    handleVerdictChange(next.value)
    dialogRef.current?.querySelector<HTMLElement>(`[data-verdict="${next.value}"]`)?.focus()
  }

  const override = useMutation({
    mutationFn: () => {
      const v = VERDICTS.find(x => x.value === verdict)!
      return scamApi.override(jobId, v.flag, reason.trim())
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['scam-flagged'] })
      qc.invalidateQueries({ queryKey: ['scam-scored'] })
      qc.invalidateQueries({ queryKey: ['scam-stats'] })
      qc.invalidateQueries({ queryKey: ['scam-explain', jobId] })
      onClose()
    },
  })

  const selected = VERDICTS.find(x => x.value === verdict)!

  return (
    <div className="modal-overlay" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}>
      <div
        ref={dialogRef}
        className="modal-box"
        style={{ width: 420 }}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descriptionId}
      >
        <div className="modal-header">
          <h2 className="modal-title" id={titleId}>Override Scam Verdict</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close override dialog"><X size={16} /></button>
        </div>

        <div style={{ padding: '20px 20px', display: 'flex', flexDirection: 'column', gap: 16 }}>
          <p id={descriptionId} style={{ fontSize: 13, color: 'var(--text-2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {jobTitle ?? `Job #${jobId}`}
          </p>

          {/* Verdict buttons */}
          <div role="radiogroup" aria-label="Scam verdict" style={{ display: 'flex', gap: 8 }}>
            {VERDICTS.map((v, index) => (
              <button
                key={v.value}
                type="button"
                role="radio"
                aria-checked={verdict === v.value}
                tabIndex={verdict === v.value ? 0 : -1}
                data-verdict={v.value}
                onClick={() => handleVerdictChange(v.value)}
                onKeyDown={event => handleVerdictKeyDown(event, index)}
                className={`btn btn-md ${verdict === v.value ? v.cls : 'btn-outline'}`}
                style={{ flex: 1, justifyContent: 'center', flexDirection: 'column', gap: 6, padding: '12px 8px', fontSize: 12 }}
              >
                {v.icon}
                {v.label}
              </button>
            ))}
          </div>

          {/* Reason */}
          <div>
            <label className="form-label" htmlFor={reasonId}>Reason (required)</label>
            <textarea
              id={reasonId}
              className="form-textarea"
              value={reason}
              onChange={e => setReason(e.target.value)}
              rows={3}
            />
          </div>

          {override.error && (
            <p style={{ fontSize: 12, color: 'var(--danger)' }}>{(override.error as Error).message}</p>
          )}

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <button type="button" className="btn btn-md btn-ghost" onClick={onClose}>Cancel</button>
            <button
              type="button"
              className={`btn btn-md ${selected.flag ? 'btn-danger' : 'btn-primary'}`}
              onClick={() => override.mutate()}
              disabled={!reason.trim() || override.isPending}
            >
              {override.isPending ? 'Saving…' : 'Save Override'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
