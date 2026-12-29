import { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { AlarmClock, ArrowRight, Calendar, CheckCircle, Download, ExternalLink, FileText, Mail, Paperclip, X } from 'lucide-react'
import { applicationsApi, type ApplicationRecord } from '../api/applications'
import { API_BASE, apiErrorMessage } from '../api/client'
import { coverLettersApi } from '../api/coverLetters'
import { jobsApi, type JobSummary } from '../api/jobs'
import { resumeApi } from '../api/resume'
import { ErrorBanner, Spinner } from '../components/StateViews'

type AppStatus = 'applied' | 'interviewing' | 'offered' | 'rejected' | 'withdrawn'

const COLUMN_CONFIG: Record<string, { label: string; color: string; next: AppStatus | null }> = {
  saved:        { label: 'Saved',        color: '#6366f1', next: 'applied' },
  applied:      { label: 'Applied',      color: '#3b82f6', next: 'interviewing' },
  interviewing: { label: 'Interviewing', color: '#f59e0b', next: 'offered' },
  offered:      { label: 'Offered',      color: '#22c55e', next: null },
  rejected:     { label: 'Rejected',     color: '#ef4444', next: null },
  withdrawn:    { label: 'Withdrawn',    color: '#6b7280', next: null },
}

const ALL_COLUMNS = ['saved', 'applied', 'interviewing', 'offered', 'rejected', 'withdrawn']

const NEXT_STATUS: Partial<Record<AppStatus, AppStatus>> = {
  applied:      'interviewing',
  interviewing: 'offered',
}

function isOverdue(dateStr: string | null | undefined): boolean {
  if (!dateStr) return false
  return new Date(dateStr) < new Date()
}

function isUpcoming(dateStr: string | null | undefined): boolean {
  if (!dateStr) return false
  const diff = (new Date(dateStr).getTime() - Date.now()) / (1000 * 60 * 60 * 24)
  return diff >= 0 && diff <= 3
}

function clean(value: string): string | null {
  const trimmed = value.trim()
  return trimmed.length ? trimmed : null
}

function formatTimelineDate(value: string): string {
  return value.includes('T') ? value.slice(0, 10) : value
}

// ── Card modal ─────────────────────────────────────────────────────────────────

function CardModal({ app, onClose }: Readonly<{ app: ApplicationRecord; onClose: () => void }>) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [status, setStatus]     = useState<AppStatus>(app.status as AppStatus)
  const [notes, setNotes]       = useState(app.notes ?? '')
  const [followUp, setFollowUp] = useState(app.follow_up_at ?? '')
  const [contactPerson, setContactPerson] = useState(app.contact_person ?? '')
  const [applicationUrl, setApplicationUrl] = useState(app.application_url ?? '')
  const [portalLoginNote, setPortalLoginNote] = useState(app.portal_login_note ?? '')
  const [interviewDate, setInterviewDate] = useState(app.interview_date ?? '')
  const [nextAction, setNextAction] = useState(app.next_action ?? '')
  const [followUpNotes, setFollowUpNotes] = useState(app.follow_up_notes ?? '')
  const [rejectionReason, setRejectionReason] = useState(app.rejection_reason ?? '')
  const [saved, setSaved]       = useState(false)
  const [tailoredId, setTailoredId] = useState<string>(app.tailored_resume_id ? String(app.tailored_resume_id) : '')
  const [letterId, setLetterId]     = useState<string>(app.cover_letter_id ? String(app.cover_letter_id) : '')
  const [attachSaved, setAttachSaved] = useState(false)
  const dialogRef = useRef<HTMLDivElement>(null)
  const returnFocusRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    returnFocusRef.current = document.activeElement as HTMLElement | null
    const dialog = dialogRef.current
    const focusable = () => Array.from(dialog?.querySelectorAll<HTMLElement>(
      'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href]',
    ) ?? [])
    focusable()[0]?.focus()
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }
      if (event.key !== 'Tab') return
      const items = focusable()
      if (!items.length) return
      const first = items[0]
      const last = items[items.length - 1]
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
      returnFocusRef.current?.focus()
    }
  }, [onClose])

  const updateStatus = useMutation({
    mutationFn: () => applicationsApi.update(app.job_id, {
      status,
      notes: clean(notes),
      follow_up_at: clean(followUp),
      contact_person: clean(contactPerson),
      application_url: clean(applicationUrl),
      portal_login_note: clean(portalLoginNote),
      interview_date: clean(interviewDate),
      next_action: clean(nextAction),
      follow_up_notes: clean(followUpNotes),
      rejection_reason: clean(rejectionReason),
    }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['pipeline'] }); setSaved(true) },
  })

  const setAttachments = useMutation({
    mutationFn: () => applicationsApi.setAttachments(
      app.job_id,
      tailoredId ? Number(tailoredId) : null,
      letterId ? Number(letterId) : null,
    ),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['pipeline'] }); setAttachSaved(true) },
  })

  const { data: resumeVersions } = useQuery({
    queryKey: ['tailor-history', app.job_id],
    queryFn: () => resumeApi.tailoringHistory(app.job_id),
  })
  const { data: letterVersions } = useQuery({
    queryKey: ['cover-letter-history', app.job_id],
    queryFn: () => coverLettersApi.history(app.job_id),
  })

  function handleSave() {
    updateStatus.mutate()
  }

  const statuses: AppStatus[] = ['applied', 'interviewing', 'offered', 'rejected', 'withdrawn']

  return (
    <div
      className="modal-overlay"
      onClick={onClose}
      role="presentation"
    >
      <div
        ref={dialogRef}
        className="modal-box"
        style={{ width: 560, maxHeight: '90vh', overflowY: 'auto' }}
        onClick={e => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="tracker-dialog-title"
      >
        {/* Header */}
        <div style={{ padding: '20px 24px 0', borderBottom: '1px solid var(--border)', paddingBottom: 16, marginBottom: 20, display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16 }}>
          <div>
            <h2 id="tracker-dialog-title" style={{ fontWeight: 700, fontSize: 16, color: 'var(--text)', lineHeight: 1.3, marginBottom: 3 }}>
              {app.title ?? `Job #${app.job_id}`}
            </h2>
            <div style={{ fontSize: 13, color: 'var(--text-2)' }}>
              {app.company ?? '—'} · Applied {app.applied_at?.slice(0, 10)}
            </div>
          </div>
          <button className="icon-btn" onClick={onClose} style={{ marginTop: 2 }} type="button" aria-label="Close application dialog">
            <X size={18} />
          </button>
        </div>

        <div style={{ padding: '0 24px 24px', display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            <button
              type="button"
              className="btn btn-sm btn-outline"
              onClick={() => navigate(`/resume?jobId=${app.job_id}`)}
            >
              <FileText size={13} /> Tailor
            </button>
            <button
              type="button"
              className="btn btn-sm btn-outline"
              onClick={() => navigate('/jobs')}
            >
              <ExternalLink size={13} /> Job Feed
            </button>
            {applicationUrl && (
              <a className="btn btn-sm btn-outline" href={applicationUrl} target="_blank" rel="noreferrer">
                <ExternalLink size={13} /> Application URL
              </a>
            )}
          </div>

          {/* Status */}
          <div>
            <span className="form-label" id="status-label">Status</span>
            <div role="group" aria-labelledby="status-label" style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {statuses.map(s => {
                const cfg = COLUMN_CONFIG[s]
                const active = status === s
                return (
                  <button
                    key={s}
                    onClick={() => setStatus(s)}
                    style={{
                      padding: '5px 12px', borderRadius: 99,
                      border: `1.5px solid ${active ? cfg.color : 'var(--border)'}`,
                      background: active ? `${cfg.color}18` : 'var(--surface)',
                      color: active ? cfg.color : 'var(--text-2)',
                      fontWeight: active ? 700 : 400, fontSize: 12, cursor: 'pointer',
                      fontFamily: 'inherit', transition: 'all 0.12s',
                    }}
                  >
                    {cfg.label}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Notes */}
          <div>
            <label className="form-label" htmlFor="tracker-notes">Notes</label>
            <textarea
              id="tracker-notes"
              className="form-textarea"
              value={notes}
              onChange={e => setNotes(e.target.value)}
              rows={4}
              placeholder="Interview notes, recruiter name, compensation details…"
            />
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 12 }}>
            <div>
              <label className="form-label" htmlFor="tracker-contact">Contact Person</label>
              <input
                id="tracker-contact"
                className="form-input"
                value={contactPerson}
                onChange={e => setContactPerson(e.target.value)}
                placeholder="Recruiter or hiring manager"
              />
            </div>
            <div>
              <label className="form-label" htmlFor="tracker-url">Application URL</label>
              <input
                id="tracker-url"
                className="form-input"
                value={applicationUrl}
                onChange={e => setApplicationUrl(e.target.value)}
                placeholder="https://company.example/careers"
              />
            </div>
            <div>
              <label className="form-label" htmlFor="tracker-interview">Interview Date</label>
              <input
                id="tracker-interview"
                type="date"
                className="form-input"
                value={interviewDate}
                onChange={e => setInterviewDate(e.target.value)}
              />
            </div>
            <div>
              <label className="form-label" htmlFor="tracker-next-action">Next Action</label>
              <input
                id="tracker-next-action"
                className="form-input"
                value={nextAction}
                onChange={e => setNextAction(e.target.value)}
                placeholder="Send thank-you note"
              />
            </div>
          </div>

          <div>
            <label className="form-label" htmlFor="tracker-portal">Company Portal Login Note</label>
            <textarea
              id="tracker-portal"
              className="form-textarea"
              value={portalLoginNote}
              onChange={e => setPortalLoginNote(e.target.value)}
              rows={2}
              placeholder="Portal name, username hint, MFA note"
            />
          </div>

          {/* Follow-up date */}
          <div>
            <label htmlFor="tracker-follow-up" className="form-label" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              Follow-up Date
              {followUp && isOverdue(followUp) && <span className="bdg bdg-danger">Overdue</span>}
              {followUp && isUpcoming(followUp) && !isOverdue(followUp) && <span className="bdg bdg-warning">Soon</span>}
            </label>
            <input
              id="tracker-follow-up"
              type="date"
              className="form-input"
              value={followUp}
              onChange={e => setFollowUp(e.target.value)}
            />
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 12 }}>
            <div>
              <label className="form-label" htmlFor="tracker-follow-up-notes">Follow-up Notes</label>
              <textarea
                id="tracker-follow-up-notes"
                className="form-textarea"
                value={followUpNotes}
                onChange={e => setFollowUpNotes(e.target.value)}
                rows={3}
                placeholder="What to ask or mention"
              />
            </div>
            <div>
              <label className="form-label" htmlFor="tracker-rejection">Rejection Reason</label>
              <textarea
                id="tracker-rejection"
                className="form-textarea"
                value={rejectionReason}
                onChange={e => setRejectionReason(e.target.value)}
                rows={3}
                placeholder="Reason, signal, or lesson learned"
              />
            </div>
          </div>

          {/* Documents */}
          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 18 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, marginBottom: 14 }}>
              <Paperclip size={13} style={{ color: 'var(--text-3)' }} />
              <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--text-2)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Documents</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div>
                <label className="form-label" htmlFor="attach-resume">Tailored Resume Version</label>
                <select
                  id="attach-resume"
                  className="filter-select"
                  style={{ width: '100%' }}
                  value={tailoredId}
                  onChange={e => { setTailoredId(e.target.value); setAttachSaved(false) }}
                >
                  <option value="">— None —</option>
                  {(resumeVersions ?? []).map(v => (
                    <option key={v.id} value={String(v.id)}>
                      Version #{v.id} · {v.created_at?.slice(0, 10)} {v.has_unapproved ? '(unapproved)' : '✓'}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="form-label" htmlFor="attach-letter">Cover Letter Version</label>
                <select
                  id="attach-letter"
                  className="filter-select"
                  style={{ width: '100%' }}
                  value={letterId}
                  onChange={e => { setLetterId(e.target.value); setAttachSaved(false) }}
                >
                  <option value="">— None —</option>
                  {(letterVersions ?? []).map(v => (
                    <option key={v.id} value={String(v.id)}>
                      Letter #{v.id} · {v.created_at?.slice(0, 10)} {v.approved ? '✓ approved' : '(pending)'}
                    </option>
                  ))}
                </select>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <button
                  className="btn btn-sm btn-outline"
                  onClick={() => setAttachments.mutate()}
                  disabled={setAttachments.isPending}
                >
                  <Paperclip size={12} /> {setAttachments.isPending ? 'Saving…' : 'Save Attachments'}
                </button>
                {attachSaved && (
                  <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--success)', display: 'flex', alignItems: 'center', gap: 4 }}>
                    <CheckCircle size={12} /> Saved
                  </span>
                )}
                {setAttachments.error && (
                  <span style={{ fontSize: 12, color: 'var(--danger)' }}>{(setAttachments.error as Error).message}</span>
                )}
              </div>
            </div>
          </div>

          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 18 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, marginBottom: 12 }}>
              <Calendar size={13} style={{ color: 'var(--text-3)' }} />
              <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--text-2)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Timeline</span>
            </div>
            {(app.timeline ?? []).length === 0 ? (
              <p style={{ fontSize: 12, color: 'var(--text-3)' }}>No timeline events yet.</p>
            ) : (
              <div style={{ display: 'grid', gap: 8 }}>
                {app.timeline.map(event => (
                  <div key={`${event.event}-${event.at}`} style={{ display: 'grid', gridTemplateColumns: '86px 1fr', gap: 10, alignItems: 'start' }}>
                    <span style={{ fontSize: 11, color: 'var(--text-3)' }}>{formatTimelineDate(event.at)}</span>
                    <span style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.45 }}>{event.label}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {updateStatus.error && (
            <p style={{ fontSize: 12, color: 'var(--danger)' }}>
              {updateStatus.error.message}
            </p>
          )}

          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 8 }}>
            <button className="btn btn-md btn-ghost" onClick={onClose}>Close</button>
            {saved ? (
              <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--success)', display: 'flex', alignItems: 'center', gap: 5 }}>
                <CheckCircle size={14} /> Saved
              </span>
            ) : (
              <button className="btn btn-md btn-primary" onClick={handleSave} disabled={updateStatus.isPending}>
                {updateStatus.isPending ? 'Saving…' : 'Save'}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function followUpColor(overdue: boolean, upcoming: boolean): string {
  if (overdue) return 'var(--danger)'
  if (upcoming) return 'var(--warning)'
  return 'var(--text-3)'
}

async function downloadGeneratedFile(url: string, filename: string) {
  const res = await fetch(url, { credentials: 'include' })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(apiErrorMessage(body, res.statusText))
  }
  const blob = await res.blob()
  const objectUrl = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = objectUrl
  a.download = filename
  a.click()
  URL.revokeObjectURL(objectUrl)
}

// ── Kanban card ───────────────────────────────────────────────────────────────

function KanbanCard({
  app,
  colKey,
  onOpen,
  onAdvance,
}: Readonly<{
  app: ApplicationRecord
  colKey: string
  onOpen: () => void
  onAdvance?: () => void
}>) {
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  const [downloadError, setDownloadError] = useState<string | null>(null)
  const [downloading, setDownloading] = useState<'resume' | 'letter' | null>(null)
  const cfg = COLUMN_CONFIG[colKey]
  const overdue  = isOverdue(app.follow_up_at)
  const upcoming = !overdue && isUpcoming(app.follow_up_at)
  const showAdvance = !!cfg.next && (hovered || focused)
  const hasAttachments = Boolean(app.tailored_resume_id || app.cover_letter_id)

  async function handleDownload(kind: 'resume' | 'letter') {
    setDownloadError(null)
    setDownloading(kind)
    try {
      if (kind === 'resume' && app.tailored_resume_id) {
        await downloadGeneratedFile(
          `${API_BASE}/resume/export/${app.job_id}?fmt=docx&tailored_id=${app.tailored_resume_id}`,
          `attached_resume_job${app.job_id}_v${app.tailored_resume_id}.docx`,
        )
      }
      if (kind === 'letter' && app.cover_letter_id) {
        await downloadGeneratedFile(
          `${API_BASE}/cover-letters/${app.cover_letter_id}/export`,
          `attached_cover_letter_job${app.job_id}_v${app.cover_letter_id}.docx`,
        )
      }
    } catch (error) {
      setDownloadError((error as Error).message)
    } finally {
      setDownloading(null)
    }
  }

  return (
    <div
      className="kanban-card"
      style={{ borderTop: `3px solid ${cfg.color}`, width: '100%', textAlign: 'left', fontFamily: 'inherit' }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={e => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocused(false)
      }}
    >
      <button
        type="button"
        className="kanban-card-open"
        aria-label={`Open application ${app.title ?? `job ${app.job_id}`}`}
        onClick={onOpen}
      >
        <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text)', lineHeight: 1.35, marginBottom: 3, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
          {app.title ?? `Job #${app.job_id}`}
        </div>
        <div style={{ fontSize: 12, color: 'var(--text-2)', marginBottom: 8 }}>{app.company ?? '—'}</div>

        {app.notes && (
          <div style={{ fontSize: 11, color: 'var(--text-3)', fontStyle: 'italic', lineHeight: 1.5, marginBottom: 8, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
            {app.notes}
          </div>
        )}
        {(app.contact_person || app.next_action) && (
          <div style={{ display: 'grid', gap: 4, marginBottom: 8 }}>
            {app.contact_person && (
              <span style={{ fontSize: 11, color: 'var(--text-2)' }}>Contact: {app.contact_person}</span>
            )}
            {app.next_action && (
              <span style={{ fontSize: 11, color: 'var(--text-2)' }}>Next: {app.next_action}</span>
            )}
          </div>
        )}
      </button>

      {hasAttachments && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap', marginBottom: 8 }}>
          {app.tailored_resume_id && (
            <button
              type="button"
              className="btn btn-sm btn-outline"
              style={{ padding: '3px 7px', fontSize: 11 }}
              onClick={() => handleDownload('resume')}
              disabled={downloading !== null}
              title="Download attached tailored resume"
            >
              {downloading === 'resume' ? <Download size={11} /> : <FileText size={11} />} Resume
            </button>
          )}
          {app.cover_letter_id && (
            <button
              type="button"
              className="btn btn-sm btn-outline"
              style={{ padding: '3px 7px', fontSize: 11 }}
              onClick={() => handleDownload('letter')}
              disabled={downloading !== null}
              title="Download attached cover letter"
            >
              {downloading === 'letter' ? <Download size={11} /> : <Mail size={11} />} Letter
            </button>
          )}
        </div>
      )}
      {downloadError && <p style={{ fontSize: 11, color: 'var(--danger)', marginBottom: 8 }}>{downloadError}</p>}

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', minHeight: 22 }}>
        {app.follow_up_at ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 11,
            color: followUpColor(overdue, upcoming),
            fontWeight: overdue || upcoming ? 600 : 400 }}>
            {overdue ? <AlarmClock size={11} /> : <Calendar size={11} />}
            {app.follow_up_at}
            {overdue && ' · Overdue'}
          </div>
        ) : <span />}

        {showAdvance && (
          <button
            type="button"
            aria-label={`Advance ${app.title ?? `job ${app.job_id}`} to ${COLUMN_CONFIG[cfg.next!].label}`}
            onClick={e => { e.stopPropagation(); onAdvance?.() }}
            style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '3px 9px', borderRadius: 6, background: cfg.color, color: 'white', border: 'none', cursor: 'pointer', fontSize: 11, fontWeight: 600, fontFamily: 'inherit' }}
          >
            <ArrowRight size={11} /> Advance
          </button>
        )}
      </div>
    </div>
  )
}

// ── Saved column ──────────────────────────────────────────────────────────────

function SavedColumn() {
  const qc = useQueryClient()
  const { data } = useQuery({
    queryKey: ['jobs-saved'],
    queryFn: () => jobsApi.list({ limit: 200 }),
    select: (page) => page.items.filter((j: JobSummary) => j.is_bookmarked && !j.applied),
  })

  const apply = useMutation({
    mutationFn: (jobId: number) => applicationsApi.apply(jobId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['pipeline'] })
      qc.invalidateQueries({ queryKey: ['jobs-saved'] })
      qc.invalidateQueries({ queryKey: ['jobs'] })
    },
  })

  const cfg = COLUMN_CONFIG.saved

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, minHeight: 60 }}>
      {(data ?? []).length === 0 ? (
        <div style={{ border: '1.5px dashed var(--border)', borderRadius: 10, height: 60, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <span style={{ fontSize: 11, color: 'var(--text-3)' }}>Save jobs from feed</span>
        </div>
      ) : (data ?? []).map((job: JobSummary) => (
        <div key={job.id} className="kanban-card" style={{ borderTop: `3px solid ${cfg.color}` }}>
          <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text)', lineHeight: 1.35, marginBottom: 3, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
            {job.title ?? '—'}
          </div>
          <div style={{ fontSize: 12, color: 'var(--text-2)', marginBottom: 8 }}>{job.company ?? '—'}</div>
          <button
            onClick={() => apply.mutate(job.id)}
            disabled={apply.isPending}
            className="btn btn-sm btn-primary"
            style={{ width: '100%', justifyContent: 'center' }}
          >
            Mark Applied
          </button>
        </div>
      ))}
    </div>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────

export function Tracker() {
  const qc = useQueryClient()
  const [selected, setSelected] = useState<ApplicationRecord | null>(null)
  const closeSelected = useCallback(() => setSelected(null), [])

  const { data, isLoading, error } = useQuery({
    queryKey: ['pipeline'],
    queryFn: applicationsApi.pipeline,
  })

  const advance = useMutation({
    mutationFn: ({ jobId, status }: { jobId: number; status: AppStatus }) =>
      applicationsApi.updateStatus(jobId, status),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['pipeline'] }),
  })

  const grouped = ALL_COLUMNS.reduce((acc, col) => {
    acc[col] = (data ?? []).filter((a: ApplicationRecord) => a.status === col)
    return acc
  }, {} as Record<string, ApplicationRecord[]>)

  const activeColumns = ['applied', 'interviewing', 'offered'] as AppStatus[]
  const totalActive = activeColumns.reduce((n, k) => n + (grouped[k]?.length ?? 0), 0)

  return (
    <div className="fixed-page">
      {/* Header */}
      <div className="page-header">
        <div>
          <h1 className="page-title">Application Tracker</h1>
          <p className="page-subtitle">{totalActive} active applications</p>
        </div>
        {/* Pipeline summary */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          {activeColumns.map(k => {
            const cfg = COLUMN_CONFIG[k]
            const count = grouped[k]?.length ?? 0
            return (
              <div key={k} style={{ display: 'flex', alignItems: 'center', gap: 5, padding: '5px 10px', borderRadius: 8, background: `${cfg.color}14`, border: `1px solid ${cfg.color}33` }}>
                <span style={{ fontSize: 13, fontWeight: 800, color: cfg.color }}>{count}</span>
                <span style={{ fontSize: 11, color: cfg.color, opacity: 0.85 }}>{cfg.label}</span>
              </div>
            )
          })}
        </div>
      </div>

      {isLoading && <Spinner />}
      {error && <div style={{ padding: 16 }}><ErrorBanner message={error.message} /></div>}

      {/* Board */}
      {!isLoading && !error && (
        <div className="tracker-board-scroll">
          <div className="tracker-board-inner">
            {/* Saved column */}
            <div style={{ width: 224, flexShrink: 0, display: 'flex', flexDirection: 'column', gap: 0 }}>
              <div style={{ padding: '12px 14px', display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
                <div style={{ width: 8, height: 8, borderRadius: '50%', background: COLUMN_CONFIG.saved.color, flexShrink: 0 }} />
                <span style={{ fontWeight: 700, fontSize: 12, color: 'var(--text)', letterSpacing: '0.02em', textTransform: 'uppercase' }}>Saved</span>
              </div>
              <SavedColumn />
            </div>

            {/* Status columns */}
            {(['applied', 'interviewing', 'offered', 'rejected', 'withdrawn'] as AppStatus[]).map(colKey => {
              const cfg = COLUMN_CONFIG[colKey]
              const apps = grouped[colKey] ?? []
              return (
                <div key={colKey} style={{ width: 224, flexShrink: 0, display: 'flex', flexDirection: 'column', gap: 0 }}>
                  <div style={{ padding: '12px 14px', display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
                    <div style={{ width: 8, height: 8, borderRadius: '50%', background: cfg.color, flexShrink: 0 }} />
                    <span style={{ fontWeight: 700, fontSize: 12, color: 'var(--text)', letterSpacing: '0.02em', textTransform: 'uppercase' }}>
                      {cfg.label}
                    </span>
                    <span style={{ marginLeft: 'auto', fontSize: 11, fontWeight: 700, color: 'var(--text-3)', background: 'var(--border)', borderRadius: 99, padding: '1px 7px' }}>
                      {apps.length}
                    </span>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8, minHeight: 60 }}>
                    {apps.length === 0 ? (
                      <div style={{ border: '1.5px dashed var(--border)', borderRadius: 10, height: 60, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                        <span style={{ fontSize: 11, color: 'var(--text-3)' }}>Empty</span>
                      </div>
                    ) : apps.map(app => {
                      const nextStatus = NEXT_STATUS[app.status as AppStatus]
                      return (
                        <KanbanCard
                          key={app.job_id}
                          app={app}
                          colKey={colKey}
                          onOpen={() => setSelected(app)}
                          onAdvance={nextStatus
                            ? () => advance.mutate({ jobId: app.job_id, status: nextStatus })
                            : undefined
                          }
                        />
                      )
                    })}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {selected && <CardModal app={selected} onClose={closeSelected} />}
    </div>
  )
}
