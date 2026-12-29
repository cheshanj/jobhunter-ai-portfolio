import { useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { AlertTriangle, Archive, BarChart2, Briefcase, CheckCircle, ClipboardCheck, Clock, Download, Eye, FileCheck2, FileText, GitCompare, History, Lightbulb, Mail, Search, ShieldAlert, Sparkles, Target, Trash2, X } from 'lucide-react'
import {
  API_BASE,
  apiErrorMessage,
} from '../api/client'
import { coverLettersApi, type CoverLetter, type CoverLetterSummary } from '../api/coverLetters'
import type { JobSummary } from '../api/jobs'
import { resumeApi, type BulletChange, type GapResult, type TailoredResumeSummary, type TailorDraft } from '../api/resume'
import { settingsApi } from '../api/settings'
import { Empty, ErrorBanner, Spinner } from '../components/StateViews'
import { useJobs } from '../hooks/useJobs'
import { resumeKeys, useActiveResume, useResumeDraft, useResumeGaps, useTailoredBullets, useTailoringHistory } from '../hooks/useResume'

// ── AI privacy gate ───────────────────────────────────────────────────────────
// Acknowledged once per session; persists across job switches within the tab.

const NOTICE_KEY = 'jh_ai_notice_ack'

function useAiNoticeAck() {
  const [acked, setAcked] = useState(() => sessionStorage.getItem(NOTICE_KEY) === '1')
  function acknowledge() {
    sessionStorage.setItem(NOTICE_KEY, '1')
    setAcked(true)
  }
  return { acked, acknowledge }
}

function AiPrivacyGate({ onAck }: { onAck: () => void }) {
  return (
    <div style={{
      padding: '20px 22px',
      background: 'var(--warning-subtle)',
      borderRadius: 12,
      border: '2px solid oklch(0.67 0.18 72 / 0.50)',
      display: 'flex', flexDirection: 'column', gap: 14,
    }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
        <div style={{
          width: 36, height: 36, borderRadius: 10, flexShrink: 0,
          background: 'oklch(0.67 0.18 72 / 0.20)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          color: 'var(--warning)',
        }}>
          <ShieldAlert size={18} />
        </div>
        <div>
          <p style={{ fontSize: 14, fontWeight: 800, color: 'var(--warning)', marginBottom: 6 }}>
            Verify everything before using
          </p>
          <p style={{ fontSize: 13, color: 'var(--text-2)', lineHeight: 1.65 }}>
            AI generation sends your resume, profile details, and job text to Claude (Anthropic).
            The output may contain errors, fabricated details, or phrases that don't match your
            actual experience. <strong style={{ color: 'var(--text)' }}>Review every line before
            submitting an application.</strong>
          </p>
        </div>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <button className="btn btn-md btn-warning" onClick={onAck} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <AlertTriangle size={14} />
          I understand — proceed
        </button>
        <span style={{ fontSize: 11, color: 'var(--text-3)' }}>Acknowledged once per session</span>
      </div>
    </div>
  )
}

function AiReviewReminder() {
  return (
    <div style={{
      padding: '8px 12px',
      background: 'var(--warning-subtle)',
      borderRadius: 8,
      border: '1px solid oklch(0.67 0.18 72 / 0.35)',
      display: 'flex', alignItems: 'center', gap: 8,
      marginBottom: 4,
    }}>
      <AlertTriangle size={13} style={{ color: 'var(--warning)', flexShrink: 0 }} />
      <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.5 }}>
        <strong style={{ color: 'var(--warning)' }}>Review before using.</strong>{' '}
        AI output may contain errors — verify every bullet against your real experience.
      </p>
    </div>
  )
}

function exportFormatLabel(fmt: string) {
  if (fmt === 'ats') return 'ATS TXT'
  if (fmt === 'all') return 'ALL ZIP'
  return fmt.toUpperCase()
}

// ── Resume status card ────────────────────────────────────────────────────────

function ResumeCard() {
  const { data, isLoading, error } = useActiveResume()

  if (isLoading) return <div style={{ padding: 8 }}><Spinner label="Checking active resume" /></div>
  if (error || !data) return (
    <div style={{ padding: '8px 0' }}>
      <Empty
        message="No resume imported."
        detail="Upload your resume before generating gap reports or tailored drafts."
        action={<a className="btn btn-sm btn-primary" href="/profile">Open Profile</a>}
      />
    </div>
  )
  return (
    <div style={{ padding: '8px 12px', background: 'var(--success-subtle)', borderRadius: 8, border: '1px solid oklch(0.55 0.18 145 / 0.25)', display: 'flex', flexDirection: 'column', gap: 2 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <CheckCircle size={13} style={{ color: 'var(--success)', flexShrink: 0 }} />
        <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--success)' }}>Resume imported</span>
        <span className="bdg bdg-accent" style={{ fontFamily: 'DM Mono, monospace' }}>.{data.file_type}</span>
      </div>
      <p style={{ fontSize: 11, color: 'var(--text-2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{data.file_name}</p>
      <p style={{ fontSize: 11, color: 'var(--text-3)' }}>{data.word_count?.toLocaleString()} words · {data.imported_at?.slice(0, 10)}</p>
    </div>
  )
}

// ── Gap display ───────────────────────────────────────────────────────────────

function CoverageBar({ coverage }: { coverage: number | null }) {
  const pct = Math.round((coverage ?? 0) * 100)
  const { label, color, fillCls } =
    pct >= 70 ? { label: 'GOOD FIT',    color: 'var(--success)', fillCls: 'score-fill-success' }  :
    pct >= 40 ? { label: 'PARTIAL FIT', color: 'var(--warning)', fillCls: 'score-fill-warning' }  :
                { label: 'WEAK FIT',    color: 'var(--danger)',  fillCls: 'score-fill-danger'  }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <span style={{ fontSize: 13, fontWeight: 700, color }}>{label}</span>
        <span style={{ fontSize: 13, fontFamily: 'DM Mono, monospace', color: 'var(--text-2)' }}>{pct}% coverage</span>
      </div>
      <div className="score-track" style={{ height: 8 }}>
        <div className={fillCls} style={{ width: `${pct}%` }} />
      </div>
      {pct < 40 && (
        <p style={{ fontSize: 12, color: 'var(--danger)' }}>Low match — tailoring will have limited effect.</p>
      )}
    </div>
  )
}

function KeywordChips({ keywords, variant }: { keywords: string[]; variant: 'matched' | 'missing' }) {
  if (!keywords.length) return null
  const cls = variant === 'matched' ? 'bdg-success' : 'bdg-danger'
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
      {keywords.map(k => <span key={k} className={`bdg ${cls}`}>{k}</span>)}
    </div>
  )
}

function GapPanel({ gap }: { gap: GapResult }) {
  const semanticPct = Math.round((gap.semantic_score ?? 0) * 100)
  const semanticLayer = gap.semantic_layer === 'relevance_sentence_transformer' ? 'Deep relevance model' : 'Local semantic fallback'
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <CoverageBar coverage={gap.coverage} />
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
        <span className="bdg bdg-neutral">Semantic {semanticPct}%</span>
        <span className="bdg bdg-neutral">{semanticLayer}</span>
      </div>
      {gap.matched.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Matched ({gap.matched.length})</p>
          <KeywordChips keywords={gap.matched.slice(0, 20)} variant="matched" />
        </div>
      )}
      {gap.missing.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Missing ({gap.missing.length})</p>
          <KeywordChips keywords={gap.missing.slice(0, 20)} variant="missing" />
        </div>
      )}
      {gap.matched_phrases.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Matched phrases</p>
          <KeywordChips keywords={gap.matched_phrases.slice(0, 8)} variant="matched" />
        </div>
      )}
      {gap.missing_phrases.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Missing phrases</p>
          <KeywordChips keywords={gap.missing_phrases.slice(0, 8)} variant="missing" />
        </div>
      )}
      {gap.suggestions.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Suggestions</p>
          <ul style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            {gap.suggestions.map((s, i) => (
              <li key={i} style={{ fontSize: 13, color: 'var(--text-2)', display: 'flex', gap: 8 }}>
                <span style={{ color: 'var(--border)', flexShrink: 0 }}>·</span>{s}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

// ── Draft display ─────────────────────────────────────────────────────────────

function DraftPanel({ draft, jobId }: { draft: TailorDraft; jobId: number }) {
  const [downloading, setDownloading] = useState(false)
  const [dlError, setDlError] = useState<string | null>(null)

  async function downloadDocx() {
    setDownloading(true); setDlError(null)
    try {
      const res = await fetch(`${API_BASE}/resume/export-draft/${jobId}`, { credentials: 'include' })
      if (!res.ok) { const b = await res.json().catch(() => ({})); throw new Error(apiErrorMessage(b, res.statusText)) }
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a'); a.href = url; a.download = `resume_draft_job_${jobId}.docx`; a.click()
      URL.revokeObjectURL(url)
    } catch (e) { setDlError((e as Error).message) }
    finally { setDownloading(false) }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {draft.summary && (
        <div style={{ padding: '12px 14px', background: 'var(--accent-subtle)', borderRadius: 8, border: '1px solid oklch(0.65 0.22 50 / 0.25)' }}>
          <p style={{ fontSize: 12, fontWeight: 700, color: 'var(--accent)', marginBottom: 6 }}>Suggested summary</p>
          <p style={{ fontSize: 13, color: 'var(--text-2)', lineHeight: 1.65 }}>{draft.summary}</p>
        </div>
      )}
      {draft.bullet_suggestions.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Bullet focus suggestions</p>
          <ul style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {draft.bullet_suggestions.map((s, i) => (
              <li key={i} style={{ fontSize: 13, color: 'var(--text-2)', padding: '8px 12px', background: 'var(--surface-alt)', borderRadius: 7, border: '1px solid var(--border)' }}>
                {s}
              </li>
            ))}
          </ul>
        </div>
      )}
      {draft.evidence.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Supporting evidence</p>
          <ul style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            {draft.evidence.map((e, i) => (
              <li key={i} style={{ fontSize: 13, color: 'var(--text-2)', display: 'flex', gap: 8 }}>
                <CheckCircle size={13} style={{ color: 'var(--success)', flexShrink: 0, marginTop: 1 }} />{e}
              </li>
            ))}
          </ul>
        </div>
      )}
      {draft.verify_before_using.length > 0 && (
        <div style={{ padding: '12px 14px', background: 'var(--warning-subtle)', borderRadius: 8, border: '1px solid oklch(0.67 0.18 72 / 0.30)' }}>
          <p style={{ fontSize: 12, fontWeight: 700, color: 'var(--warning)', marginBottom: 8 }}>Verify before using</p>
          <ul style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            {draft.verify_before_using.map((v, i) => (
              <li key={i} style={{ fontSize: 13, color: 'var(--text-2)', display: 'flex', gap: 8 }}>
                <span style={{ color: 'var(--warning)', flexShrink: 0 }}>·</span>{v}
              </li>
            ))}
          </ul>
        </div>
      )}
      {draft.missing_keywords.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Keywords not in your resume</p>
          <KeywordChips keywords={draft.missing_keywords} variant="missing" />
        </div>
      )}
      <div>
        <button className="btn btn-md btn-primary" onClick={downloadDocx} disabled={downloading}>
          {downloading ? 'Generating…' : '↓ Export Draft DOCX'}
        </button>
        {dlError && <p style={{ fontSize: 12, color: 'var(--danger)', marginTop: 6 }}>{dlError}</p>}
      </div>
    </div>
  )
}

// ── Bullet approval ───────────────────────────────────────────────────────────

const CHANGE_TYPE_CLS: Record<string, string> = {
  reframed:    'bdg-ml',
  strengthened:'bdg-rule',
  quantified:  'bdg-accent',
  unchanged:   'bdg-neutral',
  gap_flagged: 'bdg-warning',
}

function BulletRow({ bullet, index, jobId }: { bullet: BulletChange; index: number; jobId: number }) {
  const qc = useQueryClient()
  const [editMode, setEditMode] = useState(false)
  const [editText, setEditText] = useState(bullet.rewritten)

  const isCritical  = ['reframed', 'strengthened', 'quantified'].includes(bullet.change_type)
  const isGapFlagged = bullet.change_type === 'gap_flagged'
  const isUnchanged  = bullet.change_type === 'unchanged'
  const currentStatus = bullet.status

  const update = useMutation({
    mutationFn: ({ status, text }: { status: string; text?: string }) =>
      resumeApi.updateBullet(jobId, index, status, text),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tailored-bullets', jobId] }),
  })

  function handleEdit() {
    update.mutate({ status: 'edited', text: editText })
    setEditMode(false)
  }

  const cardBg =
    currentStatus === 'accepted' ? 'var(--success-subtle)' :
    currentStatus === 'rejected' ? 'var(--danger-subtle)'  :
    'var(--surface)'

  const cardBorder =
    currentStatus === 'accepted' ? 'oklch(0.55 0.18 145 / 0.30)' :
    currentStatus === 'rejected' ? 'oklch(0.56 0.24 22 / 0.20)'  :
    'var(--border)'

  return (
    <div style={{ borderRadius: 10, border: `1px solid ${cardBorder}`, background: cardBg, padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 10, opacity: currentStatus === 'rejected' ? 0.65 : 1 }}>
      {/* Header row */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <span className={`bdg ${CHANGE_TYPE_CLS[bullet.change_type] ?? 'bdg-neutral'}`}>{bullet.change_type}</span>
        {currentStatus && currentStatus !== 'accepted' && (
          <span style={{ fontSize: 11, fontWeight: 600, color:
            currentStatus === 'rejected' ? 'var(--danger)' :
            currentStatus === 'edited'   ? 'var(--accent)' :
            currentStatus === 'flagged'  ? 'var(--warning)' :
            'var(--text-3)'
          }}>{currentStatus}</span>
        )}
        {currentStatus === 'accepted' && (
          <span style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 11, fontWeight: 600, color: 'var(--success)' }}>
            <CheckCircle size={11} /> accepted
          </span>
        )}
      </div>

      {/* Before / after two columns (for critical types) */}
      {!isUnchanged && !isGapFlagged ? (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
          <div style={{ padding: '8px 10px', background: 'var(--surface-alt)', borderRadius: 7, border: '1px solid var(--border)' }}>
            <p style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 5 }}>Before</p>
            <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.6 }}>{bullet.original}</p>
          </div>
          <div style={{ padding: '8px 10px', background: currentStatus === 'accepted' ? 'var(--success-subtle)' : 'var(--surface)', borderRadius: 7, border: `1px solid ${currentStatus === 'accepted' ? 'oklch(0.55 0.18 145 / 0.30)' : 'var(--border)'}` }}>
            <p style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 5 }}>After</p>
            {editMode ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <textarea
                  value={editText}
                  onChange={e => setEditText(e.target.value)}
                  rows={3}
                  className="form-textarea"
                  style={{ fontSize: 12 }}
                  aria-label={`Edit tailored bullet ${index + 1}`}
                />
                <div style={{ display: 'flex', gap: 6 }}>
                  <button className="btn btn-sm btn-primary" onClick={handleEdit} disabled={update.isPending}>Save</button>
                  <button className="btn btn-sm btn-ghost" onClick={() => { setEditMode(false); setEditText(bullet.rewritten) }}>Cancel</button>
                </div>
              </div>
            ) : (
              <p style={{ fontSize: 12, color: currentStatus === 'rejected' ? 'var(--text-3)' : 'var(--text)', lineHeight: 1.6, textDecoration: currentStatus === 'rejected' ? 'line-through' : 'none' }}>
                {bullet.status === 'edited' ? editText : bullet.rewritten}
              </p>
            )}
          </div>
        </div>
      ) : isUnchanged ? (
        <p style={{ fontSize: 12, color: 'var(--text-3)', lineHeight: 1.6 }}>{bullet.original}</p>
      ) : (
        /* gap_flagged */
        <div style={{ padding: '8px 12px', background: 'var(--warning-subtle)', borderRadius: 7, border: '1px solid oklch(0.67 0.18 72 / 0.30)' }}>
          <p style={{ fontSize: 12, color: 'var(--warning)', lineHeight: 1.5 }}>
            Skill gap — not present in your profile: <em>{bullet.original}</em>
          </p>
        </div>
      )}

      {/* Reasoning */}
      {bullet.reasoning && !isUnchanged && !isGapFlagged && (
        <p style={{ fontSize: 11, color: 'var(--text-3)', fontStyle: 'italic', lineHeight: 1.5 }}>{bullet.reasoning}</p>
      )}

      {/* Action buttons */}
      {isCritical && !editMode && (
        <div style={{ display: 'flex', gap: 6 }}>
          <button
            onClick={() => update.mutate({ status: 'accepted' })}
            disabled={update.isPending || currentStatus === 'accepted'}
            className={`btn btn-sm ${currentStatus === 'accepted' ? 'btn-success' : 'btn-outline'}`}
          >Accept</button>
          <button
            onClick={() => update.mutate({ status: 'rejected' })}
            disabled={update.isPending || currentStatus === 'rejected'}
            className={`btn btn-sm ${currentStatus === 'rejected' ? 'btn-danger' : 'btn-outline'}`}
          >Reject</button>
          <button
            onClick={() => setEditMode(true)}
            disabled={update.isPending}
            className="btn btn-sm btn-outline"
          >Edit</button>
        </div>
      )}
    </div>
  )
}

function BulletsPanel({ jobId }: { jobId: number }) {
  const qc = useQueryClient()
  const { acked, acknowledge } = useAiNoticeAck()
  const [exportFmt, setExportFmt] = useState<'docx' | 'pdf' | 'tex' | 'ats' | 'all' | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)
  const prefs = useQuery({ queryKey: ['settings-preferences'], queryFn: settingsApi.preferences })
  const selectedExportFmt = exportFmt ?? prefs.data?.export_default_format ?? 'docx'

  const { data, isLoading, error } = useTailoredBullets(jobId)

  const tailor = useMutation({
    mutationFn: () => resumeApi.tailor(jobId),
    onSuccess: () => qc.invalidateQueries({ queryKey: resumeKeys.tailored(jobId) }),
  })

  if (isLoading) return <Spinner label="Loading document history" />
  if (error) return <ErrorBanner message={(error as Error).message} />

  if (!acked) {
    return (
      <div style={{ padding: '8px 0' }}>
        <AiPrivacyGate onAck={acknowledge} />
      </div>
    )
  }

  if (!data) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16, padding: '8px 0' }}>
        <AiReviewReminder />
        <div style={{ textAlign: 'center', padding: '32px 0' }}>
          <Sparkles size={28} style={{ color: 'var(--text-3)', margin: '0 auto 12px' }} />
          <p style={{ fontSize: 14, color: 'var(--text-2)', marginBottom: 6 }}>No AI bullets yet for this job.</p>
          <p style={{ fontSize: 12, color: 'var(--text-3)', marginBottom: 16 }}>Requires ANTHROPIC_API_KEY</p>
          <button className="btn btn-md btn-primary" onClick={() => tailor.mutate()} disabled={tailor.isPending}>
            {tailor.isPending ? 'Generating…' : 'Generate AI Bullets'}
          </button>
          {tailor.error && <p style={{ fontSize: 12, color: 'var(--danger)', marginTop: 8 }}>{(tailor.error as Error).message}</p>}
        </div>
      </div>
    )
  }

  const pendingCount = data.changes.filter(
    c => ['reframed', 'strengthened', 'quantified'].includes(c.change_type) && !['accepted', 'rejected', 'edited'].includes(c.status ?? '')
  ).length

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <AiReviewReminder />
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ fontSize: 12, color: 'var(--text-3)' }}>Generated {data.created_at?.slice(0, 10)}</span>
          {data.has_unapproved
            ? <span className="bdg bdg-warning">{pendingCount} pending</span>
            : <span className="bdg bdg-success">All reviewed</span>
          }
        </div>
        <button className="btn btn-sm btn-ghost" onClick={() => tailor.mutate()} disabled={tailor.isPending}>
          Regenerate
        </button>
      </div>

      {data.changes.map((bullet, i) => (
        <BulletRow key={i} bullet={bullet} index={i} jobId={jobId} />
      ))}

      {!data.has_unapproved && (
        <div style={{ paddingTop: 8 }}>
          <div style={{ display: 'flex', gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
            {(['docx', 'pdf', 'tex', 'ats', 'all'] as const).map(fmt => (
              <button key={fmt} className={`btn btn-sm ${selectedExportFmt === fmt ? 'btn-primary' : 'btn-outline'}`} onClick={() => setExportFmt(fmt)}>
                {fmt.toUpperCase()}
              </button>
            ))}
          </div>
          <button
            className="btn btn-md btn-success"
            onClick={async () => {
              setExportError(null)
              const res = await fetch(`${API_BASE}/resume/export/${jobId}?fmt=${selectedExportFmt}`, { credentials: 'include' })
              if (!res.ok) { const b = await res.json().catch(() => ({})); setExportError(apiErrorMessage(b, res.statusText)); return }
              const blob = await res.blob()
              const url = URL.createObjectURL(blob)
              const ext = selectedExportFmt === 'all' ? 'zip' : selectedExportFmt === 'ats' ? 'txt' : selectedExportFmt
              const a = document.createElement('a'); a.href = url; a.download = `resume_tailored_job${jobId}.${ext}`; a.click()
              URL.revokeObjectURL(url)
            }}
          >
            ↓ Export Approved {exportFormatLabel(selectedExportFmt)}
          </button>
          {exportError && <p style={{ fontSize: 12, color: 'var(--danger)', marginTop: 6 }}>{exportError}</p>}
        </div>
      )}
    </div>
  )
}

// ── Cover letter ──────────────────────────────────────────────────────────────

function CoverLetterPanel({ jobId }: { jobId: number }) {
  const qc = useQueryClient()
  const { acked, acknowledge } = useAiNoticeAck()
  const [editing, setEditing] = useState(false)
  const [editContent, setEditContent] = useState('')
  const [generating, setGenerating] = useState(false)
  const [genError, setGenError] = useState<string | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)

  const { data: letter, isLoading } = useQuery({
    queryKey: ['cover-letter', jobId],
    queryFn: () => coverLettersApi.get(jobId).catch(e => {
      if ((e as Error).message.includes('No cover letter') || (e as Error).message.includes('404')) return null
      throw e
    }),
  })

  const approveMut = useMutation({
    mutationFn: () => coverLettersApi.approve((letter as CoverLetter).id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['cover-letter', jobId] }),
  })

  const updateMut = useMutation({
    mutationFn: (content: string) => coverLettersApi.updateContent((letter as CoverLetter).id, content),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['cover-letter', jobId] }); setEditing(false) },
  })

  async function generate() {
    setGenerating(true); setGenError(null)
    try {
      await coverLettersApi.generate(jobId)
      qc.invalidateQueries({ queryKey: ['cover-letter', jobId] })
    } catch (e) { setGenError((e as Error).message) }
    finally { setGenerating(false) }
  }

  async function exportDocx() {
    setExportError(null)
    const res = await fetch(`${API_BASE}/cover-letters/${(letter as CoverLetter).id}/export`, { credentials: 'include' })
    if (!res.ok) { const body = await res.json().catch(() => ({})); setExportError(apiErrorMessage(body, res.statusText)); return }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a'); a.href = url; a.download = `cover_letter_job${jobId}.docx`; a.click()
    URL.revokeObjectURL(url)
  }

  if (isLoading) return <Spinner />

  if (!acked) {
    return (
      <div style={{ padding: '8px 0' }}>
        <AiPrivacyGate onAck={acknowledge} />
      </div>
    )
  }

  if (!letter && !generating) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16, padding: '8px 0' }}>
        <AiReviewReminder />
        <div style={{ textAlign: 'center', padding: '32px 0' }}>
          <Mail size={28} style={{ color: 'var(--text-3)', margin: '0 auto 12px' }} />
          <p style={{ fontSize: 14, color: 'var(--text-2)', marginBottom: 6 }}>No cover letter yet for this job.</p>
          <p style={{ fontSize: 12, color: 'var(--text-3)', marginBottom: 16 }}>Requires ANTHROPIC_API_KEY · ~280 words, grounded in your profile</p>
          <button className="btn btn-md btn-primary" onClick={generate}>Generate Cover Letter</button>
          {genError && <p style={{ fontSize: 12, color: 'var(--danger)', marginTop: 8 }}>{genError}</p>}
        </div>
      </div>
    )
  }

  if (generating) {
    return (
      <div style={{ textAlign: 'center', padding: '48px 0' }}>
        <Spinner />
        <p style={{ fontSize: 12, color: 'var(--text-3)', marginTop: 10 }}>Generating with the configured Claude Sonnet model…</p>
      </div>
    )
  }

  if (!letter) return null

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {letter.approved
            ? <span className="bdg bdg-success"><CheckCircle size={10} /> Approved</span>
            : <span className="bdg bdg-warning">Pending Approval</span>
          }
          <span style={{ fontSize: 12, color: 'var(--text-3)' }}>{letter.created_at?.slice(0, 10)}</span>
        </div>
        <button className="btn btn-sm btn-ghost" onClick={generate} disabled={generating}>Regenerate</button>
      </div>

      <AiReviewReminder />

      {editing ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <textarea
            value={editContent}
            onChange={e => setEditContent(e.target.value)}
            rows={14}
            className="form-textarea"
            style={{ fontSize: 13, lineHeight: 1.7 }}
            aria-label="Edit cover letter"
          />
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="btn btn-md btn-primary" onClick={() => updateMut.mutate(editContent)} disabled={updateMut.isPending}>
              {updateMut.isPending ? 'Saving…' : 'Save Changes'}
            </button>
            <button className="btn btn-md btn-ghost" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </div>
      ) : (
        <div
          style={{ padding: '14px 16px', background: 'var(--surface-alt)', borderRadius: 10, border: '1px solid var(--border)', fontSize: 13, color: 'var(--text-2)', lineHeight: 1.75, whiteSpace: 'pre-wrap', cursor: 'text' }}
          onClick={() => { setEditing(true); setEditContent(letter.content) }}
          title="Click to edit"
        >
          {letter.content}
        </div>
      )}

      <div style={{ display: 'flex', gap: 10 }}>
        {!letter.approved && !editing && (
          <button className="btn btn-md btn-success" onClick={() => approveMut.mutate()} disabled={approveMut.isPending}>
            <CheckCircle size={14} /> {approveMut.isPending ? 'Approving…' : 'Approve'}
          </button>
        )}
        {letter.approved && (
          <button className="btn btn-md btn-primary" onClick={exportDocx}>↓ Export DOCX</button>
        )}
        {!editing && (
          <button className="btn btn-md btn-outline" onClick={() => { setEditing(true); setEditContent(letter.content) }}>Edit</button>
        )}
      </div>
      {exportError && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{exportError}</p>}
    </div>
  )
}

// ── Document history ──────────────────────────────────────────────────────────

function ResumeVersionCard({ v, jobId }: { v: TailoredResumeSummary; jobId: number }) {
  const [fmt, setFmt] = useState<'docx' | 'pdf' | 'tex' | 'ats' | 'all' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [cleanupArmed, setCleanupArmed] = useState(false)
  const qc = useQueryClient()
  const prefs = useQuery({ queryKey: ['settings-preferences'], queryFn: settingsApi.preferences })
  const selectedFmt = fmt ?? prefs.data?.export_default_format ?? 'docx'
  const preview = useQuery({
    queryKey: ['tailored-version', v.id],
    queryFn: () => resumeApi.tailoredVersion(v.id),
    enabled: previewOpen,
  })
  const archive = useMutation({
    mutationFn: (cleanupOutputs: boolean) => resumeApi.archiveTailoredVersion(v.id, cleanupOutputs),
    onSuccess: () => {
      setCleanupArmed(false)
      qc.invalidateQueries({ queryKey: resumeKeys.tailored(jobId) })
    },
  })

  async function doExport() {
    setError(null)
    const res = await fetch(`${API_BASE}/resume/export/${jobId}?fmt=${selectedFmt}&tailored_id=${v.id}`, { credentials: 'include' })
    if (!res.ok) { const b = await res.json().catch(() => ({})); setError(apiErrorMessage(b, res.statusText)); return }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const ext = selectedFmt === 'all' ? 'zip' : selectedFmt === 'ats' ? 'txt' : selectedFmt
    const a = document.createElement('a'); a.href = url; a.download = `resume_v${v.id}_job${jobId}.${ext}`; a.click()
    URL.revokeObjectURL(url)
  }

  const hasIssue = v.has_unapproved === 1
  const isArchived = Boolean(v.archived_at)

  return (
    <div style={{ padding: '12px 14px', borderRadius: 10, border: '1px solid var(--border)', background: isArchived ? 'var(--surface-alt)' : 'var(--surface)', display: 'flex', flexDirection: 'column', gap: 10, opacity: isArchived ? 0.72 : 1 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <FileText size={13} style={{ color: 'var(--text-3)' }} />
          <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)' }}>Version #{v.id}</span>
          {isArchived && <span className="bdg bdg-neutral"><Archive size={9} /> Archived</span>}
          {hasIssue
            ? <span className="bdg bdg-warning">Unapproved changes</span>
            : <span className="bdg bdg-success">All reviewed</span>
          }
          {v.exported_at && <span className="bdg bdg-neutral"><Download size={9} /> Exported {v.exported_at.slice(0, 10)}</span>}
        </div>
        <span style={{ fontSize: 11, color: 'var(--text-3)', display: 'flex', alignItems: 'center', gap: 4 }}>
          <Clock size={10} /> {v.created_at?.slice(0, 10)}
        </span>
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <span className="bdg bdg-neutral">{v.change_count} changes</span>
        <span className="bdg bdg-success">{v.accepted_count} accepted</span>
        {v.rejected_count > 0 && <span className="bdg bdg-danger">{v.rejected_count} rejected</span>}
        {v.flagged_count > 0 && <span className="bdg bdg-warning">{v.flagged_count} gaps</span>}
      </div>
      {v.preview?.length > 0 && !previewOpen && (
        <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.55 }}>
          {v.preview[0]}
        </p>
      )}
      <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
        <button className="btn btn-sm btn-outline" type="button" onClick={() => setPreviewOpen(open => !open)}>
          <Eye size={12} /> {previewOpen ? 'Hide Preview' : 'Preview'}
        </button>
        {!isArchived && (
          <button className="btn btn-sm btn-outline" type="button" onClick={() => archive.mutate(false)} disabled={archive.isPending}>
            <Archive size={12} /> {archive.isPending ? 'Archiving...' : 'Archive'}
          </button>
        )}
        {!isArchived && v.exported_at && (
          cleanupArmed ? (
            <button className="btn btn-sm btn-outline" type="button" onClick={() => archive.mutate(true)} disabled={archive.isPending}>
              <Trash2 size={12} /> Confirm cleanup
            </button>
          ) : (
            <button className="btn btn-sm btn-outline" type="button" onClick={() => setCleanupArmed(true)} disabled={archive.isPending}>
              <Trash2 size={12} /> Archive + cleanup files
            </button>
          )
        )}
      </div>
      {previewOpen && (
        <div style={{ padding: '10px 12px', background: 'var(--surface-alt)', borderRadius: 8, border: '1px solid var(--border)', display: 'flex', flexDirection: 'column', gap: 8 }}>
          {preview.isLoading && <Spinner label="Loading version preview" />}
          {preview.error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{(preview.error as Error).message}</p>}
          {preview.data?.changes.slice(0, 8).map((change, index) => (
            <div key={`${v.id}-${index}`} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
              <div style={{ padding: '8px', borderRadius: 7, border: '1px solid var(--border)', background: 'var(--surface)' }}>
                <p style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4 }}>Before</p>
                <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.55 }}>{change.original}</p>
              </div>
              <div style={{ padding: '8px', borderRadius: 7, border: '1px solid oklch(0.55 0.18 145 / 0.28)', background: 'var(--success-subtle)' }}>
                <p style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4 }}>After</p>
                <p style={{ fontSize: 12, color: 'var(--text)', lineHeight: 1.55 }}>{change.status === 'edited' ? change.rewritten : change.rewritten}</p>
              </div>
            </div>
          ))}
          {preview.data && preview.data.changes.length > 8 && (
            <p style={{ fontSize: 11, color: 'var(--text-3)' }}>{preview.data.changes.length - 8} more changes hidden in preview.</p>
          )}
        </div>
      )}
      {!hasIssue && (
        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          {(['docx', 'pdf', 'tex', 'ats', 'all'] as const).map(f => (
            <button key={f} className={`btn btn-sm ${selectedFmt === f ? 'btn-primary' : 'btn-outline'}`} onClick={() => setFmt(f)}>{f.toUpperCase()}</button>
          ))}
          <button className="btn btn-sm btn-success" onClick={doExport} style={{ marginLeft: 4 }}>
            <Download size={12} /> Re-export {exportFormatLabel(selectedFmt)}
          </button>
        </div>
      )}
      {hasIssue && (
        <p style={{ fontSize: 12, color: 'var(--warning)' }}>Complete approval flow to enable export.</p>
      )}
      {error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{error}</p>}
      {archive.error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{(archive.error as Error).message}</p>}
    </div>
  )
}

function CoverLetterVersionCard({ v }: { v: CoverLetterSummary }) {
  const [error, setError] = useState<string | null>(null)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [cleanupArmed, setCleanupArmed] = useState(false)
  const qc = useQueryClient()
  const preview = useQuery({
    queryKey: ['cover-letter-version', v.id],
    queryFn: () => coverLettersApi.getVersion(v.id),
    enabled: previewOpen,
  })
  const archive = useMutation({
    mutationFn: (cleanupOutputs: boolean) => coverLettersApi.archiveVersion(v.id, cleanupOutputs),
    onSuccess: () => {
      setCleanupArmed(false)
      qc.invalidateQueries({ queryKey: ['cover-letter-history', v.job_id] })
    },
  })

  async function doExport() {
    setError(null)
    if (!v.approved) { setError('Approve the cover letter before exporting.'); return }
    const res = await fetch(`${API_BASE}/cover-letters/${v.id}/export`, { credentials: 'include' })
    if (!res.ok) { const b = await res.json().catch(() => ({})); setError(apiErrorMessage(b, res.statusText)); return }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a'); a.href = url; a.download = `cover_letter_v${v.id}_job${v.job_id}.docx`; a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div style={{ padding: '12px 14px', borderRadius: 10, border: '1px solid var(--border)', background: v.archived_at ? 'var(--surface-alt)' : 'var(--surface)', display: 'flex', flexDirection: 'column', gap: 10, opacity: v.archived_at ? 0.72 : 1 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Mail size={13} style={{ color: 'var(--text-3)' }} />
          <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)' }}>Letter #{v.id}</span>
          {v.archived_at && <span className="bdg bdg-neutral"><Archive size={9} /> Archived</span>}
          {v.approved
            ? <span className="bdg bdg-success"><CheckCircle size={9} /> Approved</span>
            : <span className="bdg bdg-warning">Pending</span>
          }
          {v.exported_at && <span className="bdg bdg-neutral"><Download size={9} /> Exported {v.exported_at.slice(0, 10)}</span>}
        </div>
        <span style={{ fontSize: 11, color: 'var(--text-3)', display: 'flex', alignItems: 'center', gap: 4 }}>
          <Clock size={10} /> {v.created_at?.slice(0, 10)}
        </span>
      </div>
      {v.excerpt && !previewOpen && (
        <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.55 }}>{v.excerpt}</p>
      )}
      {previewOpen && (
        <div style={{ padding: '10px 12px', background: 'var(--surface-alt)', borderRadius: 8, border: '1px solid var(--border)', fontSize: 12, color: 'var(--text-2)', lineHeight: 1.65, whiteSpace: 'pre-wrap' }}>
          {preview.isLoading ? <Spinner label="Loading letter preview" /> : preview.data?.content}
          {preview.error && <p style={{ color: 'var(--danger)' }}>{(preview.error as Error).message}</p>}
        </div>
      )}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        <button className="btn btn-sm btn-outline" type="button" onClick={() => setPreviewOpen(open => !open)}>
          <Eye size={12} /> {previewOpen ? 'Hide Preview' : 'Preview'}
        </button>
        <button className="btn btn-sm btn-success" onClick={doExport} disabled={!v.approved}>
          <Download size={12} /> Re-export DOCX
        </button>
        {!v.archived_at && (
          <button className="btn btn-sm btn-outline" type="button" onClick={() => archive.mutate(false)} disabled={archive.isPending}>
            <Archive size={12} /> {archive.isPending ? 'Archiving...' : 'Archive'}
          </button>
        )}
        {!v.archived_at && v.exported_at && (
          cleanupArmed ? (
            <button className="btn btn-sm btn-outline" type="button" onClick={() => archive.mutate(true)} disabled={archive.isPending}>
              <Trash2 size={12} /> Confirm cleanup
            </button>
          ) : (
            <button className="btn btn-sm btn-outline" type="button" onClick={() => setCleanupArmed(true)} disabled={archive.isPending}>
              <Trash2 size={12} /> Archive + cleanup files
            </button>
          )
        )}
        {!v.approved && <span style={{ fontSize: 12, color: 'var(--text-3)', alignSelf: 'center' }}>Approve in Cover Letter tab first</span>}
      </div>
      {error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{error}</p>}
      {archive.error && <p style={{ fontSize: 12, color: 'var(--danger)' }}>{(archive.error as Error).message}</p>}
    </div>
  )
}

type HistoryTypeFilter = 'all' | 'resume' | 'cover'
type HistoryStatusFilter = 'active' | 'all' | 'pending' | 'approved' | 'exported' | 'archived'
type HistoryDateFilter = 'all' | 'exported' | 'not-exported'

function matchesStatus(item: TailoredResumeSummary | CoverLetterSummary, type: 'resume' | 'cover', status: HistoryStatusFilter) {
  if (status === 'all') return true
  if (status === 'active') return !item.archived_at
  if (status === 'archived') return Boolean(item.archived_at)
  if (status === 'exported') return Boolean(item.exported_at)
  if (type === 'resume') {
    const resume = item as TailoredResumeSummary
    if (status === 'pending') return resume.has_unapproved === 1
    if (status === 'approved') return resume.has_unapproved !== 1
  }
  const letter = item as CoverLetterSummary
  if (status === 'pending') return !letter.approved
  if (status === 'approved') return Boolean(letter.approved)
  return true
}

function matchesDate(item: TailoredResumeSummary | CoverLetterSummary, exported: HistoryDateFilter) {
  if (exported === 'all') return true
  if (exported === 'exported') return Boolean(item.exported_at)
  return !item.exported_at
}

function VersionDiffPanel({ versions }: { versions: TailoredResumeSummary[] }) {
  const [leftId, setLeftId] = useState<number | null>(versions[1]?.id ?? versions[0]?.id ?? null)
  const [rightId, setRightId] = useState<number | null>(versions[0]?.id ?? null)
  const left = useQuery({ queryKey: ['tailored-version', leftId], queryFn: () => resumeApi.tailoredVersion(leftId!), enabled: Boolean(leftId) })
  const right = useQuery({ queryKey: ['tailored-version', rightId], queryFn: () => resumeApi.tailoredVersion(rightId!), enabled: Boolean(rightId) })
  const leftChanges = left.data?.changes ?? []
  const rightChanges = right.data?.changes ?? []
  const maxRows = Math.max(leftChanges.length, rightChanges.length)

  if (versions.length < 2) return null

  return (
    <div style={{ padding: '12px 14px', borderRadius: 10, border: '1px solid var(--border)', background: 'var(--surface-alt)', display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <GitCompare size={14} style={{ color: 'var(--accent)' }} />
        <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>Compare resume versions</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
        <label className="form-label">Left resume version
        <select className="filter-select" value={leftId ?? ''} onChange={e => setLeftId(Number(e.target.value))} style={{ width: '100%', marginTop: 5 }}>
          {versions.map(v => <option key={v.id} value={v.id}>Version #{v.id} · {v.created_at?.slice(0, 10)}</option>)}
        </select>
        </label>
        <label className="form-label">Right resume version
        <select className="filter-select" value={rightId ?? ''} onChange={e => setRightId(Number(e.target.value))} style={{ width: '100%', marginTop: 5 }}>
          {versions.map(v => <option key={v.id} value={v.id}>Version #{v.id} · {v.created_at?.slice(0, 10)}</option>)}
        </select>
        </label>
      </div>
      {(left.isLoading || right.isLoading) && <Spinner label="Loading comparison" />}
      {left.data && right.data && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {Array.from({ length: Math.min(maxRows, 8) }).map((_, index) => {
            const a = leftChanges[index]
            const b = rightChanges[index]
            return (
              <div key={index} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <div style={{ padding: '8px', borderRadius: 7, border: '1px solid var(--border)', background: 'var(--surface)' }}>
                  <p style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4 }}>Left</p>
                  <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.55 }}>{a?.rewritten ?? a?.original ?? 'No matching change'}</p>
                </div>
                <div style={{ padding: '8px', borderRadius: 7, border: '1px solid var(--border)', background: 'var(--surface)' }}>
                  <p style={{ fontSize: 10, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4 }}>Right</p>
                  <p style={{ fontSize: 12, color: 'var(--text)', lineHeight: 1.55 }}>{b?.rewritten ?? b?.original ?? 'No matching change'}</p>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

function HistoryPanel({ jobId }: { jobId: number }) {
  const [typeFilter, setTypeFilter] = useState<HistoryTypeFilter>('all')
  const [statusFilter, setStatusFilter] = useState<HistoryStatusFilter>('active')
  const [dateFilter, setDateFilter] = useState<HistoryDateFilter>('all')
  const { data: resumeVersions, isLoading: rvLoading } = useTailoringHistory(jobId)
  const { data: letterVersions, isLoading: lvLoading } = useQuery({
    queryKey: ['cover-letter-history', jobId],
    queryFn: () => coverLettersApi.history(jobId),
  })

  const isLoading = rvLoading || lvLoading

  if (isLoading) return <Spinner />

  const filteredResumes = (resumeVersions ?? [])
    .filter(v => matchesStatus(v, 'resume', statusFilter))
    .filter(v => matchesDate(v, dateFilter))
  const filteredLetters = (letterVersions ?? [])
    .filter(v => matchesStatus(v, 'cover', statusFilter))
    .filter(v => matchesDate(v, dateFilter))
  const showResumes = typeFilter === 'all' || typeFilter === 'resume'
  const showLetters = typeFilter === 'all' || typeFilter === 'cover'
  const noResumes = !filteredResumes.length
  const noLetters = !filteredLetters.length

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 28 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 8 }}>
        <label className="form-label">
          Type
          <select className="filter-select" value={typeFilter} onChange={e => setTypeFilter(e.target.value as HistoryTypeFilter)} style={{ width: '100%', marginTop: 5 }}>
            <option value="all">All documents</option>
            <option value="resume">Resumes</option>
            <option value="cover">Cover letters</option>
          </select>
        </label>
        <label className="form-label">
          Status
          <select className="filter-select" value={statusFilter} onChange={e => setStatusFilter(e.target.value as HistoryStatusFilter)} style={{ width: '100%', marginTop: 5 }}>
            <option value="active">Active only</option>
            <option value="all">All statuses</option>
            <option value="pending">Pending review</option>
            <option value="approved">Approved/reviewed</option>
            <option value="exported">Exported</option>
            <option value="archived">Archived</option>
          </select>
        </label>
        <label className="form-label">
          Exported
          <select className="filter-select" value={dateFilter} onChange={e => setDateFilter(e.target.value as HistoryDateFilter)} style={{ width: '100%', marginTop: 5 }}>
            <option value="all">Any export date</option>
            <option value="exported">Has export date</option>
            <option value="not-exported">Not exported</option>
          </select>
        </label>
      </div>
      {/* Resume versions */}
      {showResumes && <div>
        <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 12 }}>
          Tailored Resume Versions ({filteredResumes.length})
        </p>
        {noResumes ? (
          <Empty message="No tailored resume versions yet." detail="Generate AI bullets for this job, review every change, then export the approved version." />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <VersionDiffPanel versions={filteredResumes} />
            {filteredResumes.map(v => <ResumeVersionCard key={v.id} v={v} jobId={jobId} />)}
          </div>
        )}
      </div>}

      {/* Cover letter versions */}
      {showLetters && <div>
        <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 12 }}>
          Cover Letter Versions ({filteredLetters.length})
        </p>
        {noLetters ? (
          <Empty message="No cover letters generated yet." detail="Generate a cover letter for this job, approve it, then export from history." />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {filteredLetters.map(v => <CoverLetterVersionCard key={v.id} v={v} />)}
          </div>
        )}
      </div>}
    </div>
  )
}

// ── Job picker ────────────────────────────────────────────────────────────────

function JobPicker({
  value,
  onChange,
  jobs,
  isLoading,
}: {
  value: number | null
  onChange: (id: number | null) => void
  jobs: JobSummary[]
  isLoading: boolean
}) {
  const [query, setQuery] = useState('')
  const [focusedJobId, setFocusedJobId] = useState<number | null>(null)
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([])
  const normalizedQuery = query.trim().toLowerCase()
  const selectedJob = jobs.find(job => job.id === value) ?? null

  const filteredJobs = useMemo(() => {
    const sorted = [...jobs].sort((a, b) => {
      const aScore = a.relevance_score ?? -1
      const bScore = b.relevance_score ?? -1
      if (aScore !== bScore) return bScore - aScore
      return String(b.scraped_at ?? '').localeCompare(String(a.scraped_at ?? ''))
    })

    if (!normalizedQuery) return sorted.slice(0, 24)

    return sorted.filter(job => {
      const haystack = [
        job.title,
        job.company,
        job.location,
        job.city,
        job.province,
        job.source_board,
      ].filter(Boolean).join(' ').toLowerCase()
      return haystack.includes(normalizedQuery)
    }).slice(0, 40)
  }, [jobs, normalizedQuery])

  const focusedIndex = filteredJobs.findIndex(job => job.id === focusedJobId)
  const selectedIndex = filteredJobs.findIndex(job => job.id === value)
  const activeIndex = focusedIndex >= 0 ? focusedIndex : selectedIndex >= 0 ? selectedIndex : 0

  function moveOption(event: ReactKeyboardEvent<HTMLButtonElement>, index: number) {
    let nextIndex: number
    if (event.key === 'ArrowDown') nextIndex = Math.min(filteredJobs.length - 1, index + 1)
    else if (event.key === 'ArrowUp') nextIndex = Math.max(0, index - 1)
    else if (event.key === 'Home') nextIndex = 0
    else if (event.key === 'End') nextIndex = filteredJobs.length - 1
    else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onChange(filteredJobs[index].id)
      return
    } else return
    event.preventDefault()
    setFocusedJobId(filteredJobs[nextIndex]?.id ?? null)
    optionRefs.current[nextIndex]?.focus()
  }

  function relevanceLabel(job: JobSummary) {
    if (job.relevance_score == null) return null
    return `${Math.round(job.relevance_score * 100)}% fit`
  }

  return (
    <div className="resume-job-picker">
      {selectedJob && (
        <div className="resume-selected-job">
          <div>
            <span>Selected</span>
            <strong>{selectedJob.title ?? 'Untitled job'}</strong>
            <small>{selectedJob.company ?? 'Unknown company'}</small>
          </div>
          <button className="icon-btn" type="button" onClick={() => onChange(null)} title="Clear target job">
            <X size={14} />
          </button>
        </div>
      )}

      <label className="resume-job-search">
        <Search size={14} />
        <input
          value={query}
          onChange={event => setQuery(event.target.value)}
          placeholder="Search title, company, city, board"
          type="search"
          aria-label="Search target jobs"
        />
      </label>

      <div className="resume-job-picker-meta">
        <span>{isLoading ? 'Loading jobs…' : `${filteredJobs.length} shown of ${jobs.length}`}</span>
        {normalizedQuery && <button type="button" onClick={() => setQuery('')}>Clear</button>}
      </div>

      <div className="resume-job-results" role="listbox" aria-label="Target jobs">
        {!isLoading && filteredJobs.length === 0 && (
          <div className="resume-job-no-results">No matching jobs. Try company, city, or source board.</div>
        )}
        {filteredJobs.map((job, index) => {
          const isSelected = job.id === value
          const fit = relevanceLabel(job)
          return (
            <button
              key={job.id}
              className={`resume-job-result ${isSelected ? 'resume-job-result-active' : ''}`}
              type="button"
              onClick={() => onChange(job.id)}
              role="option"
              aria-selected={isSelected}
              tabIndex={index === activeIndex ? 0 : -1}
              ref={element => { optionRefs.current[index] = element }}
              onFocus={() => setFocusedJobId(job.id)}
              onKeyDown={event => moveOption(event, index)}
            >
              <span className="resume-job-result-title">{job.title ?? 'Untitled job'}</span>
              <span className="resume-job-result-sub">{job.company ?? 'Unknown company'}{job.location ? ` · ${job.location}` : ''}</span>
              <span className="resume-job-result-meta">
                {job.source_board && <span>{job.source_board}</span>}
                {fit && <span>{fit}</span>}
                {job.is_remote ? <span>Remote</span> : null}
              </span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────

type View = 'gap' | 'draft' | 'bullets' | 'cover' | 'history'

const VIEWS: { id: View; label: string; Icon: React.ComponentType<{ size?: number }> }[] = [
  { id: 'gap',     label: 'Gap Analysis',  Icon: BarChart2 },
  { id: 'draft',   label: 'Draft Tips',    Icon: Lightbulb },
  { id: 'bullets', label: 'AI Bullets',    Icon: Sparkles },
  { id: 'cover',   label: 'Cover Letter',  Icon: Mail },
  { id: 'history', label: 'History',       Icon: History },
]

const AI_VIEWS = new Set(['bullets', 'cover'])

function ResumeWorkflowCard({ view, onViewChange, disabled }: { view: View; onViewChange: (view: View) => void; disabled: boolean }) {
  return (
    <nav className="resume-workflow-nav" aria-label="Resume tailoring workflow">
      {VIEWS.map(({ id, label, Icon }, index) => {
        const isActive = view === id
        const isAI = AI_VIEWS.has(id)
        return (
          <button
            key={id}
            className={`resume-workflow-step ${isActive ? 'resume-workflow-step-active' : ''}`}
            onClick={() => onViewChange(id)}
            disabled={disabled}
            aria-current={isActive ? 'step' : undefined}
          >
            <span className="resume-workflow-index">{index + 1}</span>
            <Icon size={15} />
            <span>{label}</span>
            {isAI && <Sparkles size={11} className="resume-workflow-ai" />}
          </button>
        )
      })}
    </nav>
  )
}

function StatusTile({ icon, label, value, tone = 'neutral' }: { icon: ReactNode; label: string; value: string; tone?: 'neutral' | 'success' | 'warning' | 'accent' }) {
  return (
    <div className={`resume-status-tile resume-status-${tone}`}>
      <span className="resume-status-icon">{icon}</span>
      <span className="resume-status-copy">
        <span>{label}</span>
        <strong>{value}</strong>
      </span>
    </div>
  )
}

function JobContextCard({ job }: { job: JobSummary | null }) {
  if (!job) {
    return (
      <div className="resume-context-empty">
        <Target size={18} />
        <span>Select a target job to unlock the tailoring workspace.</span>
      </div>
    )
  }

  const relevance = job.relevance_score == null ? null : Math.round(job.relevance_score * 100)
  const scam = job.scam_score == null || job.scam_score < 0 ? null : Math.round(job.scam_score * 100)

  return (
    <div className="resume-job-context">
      <div className="resume-job-context-head">
        <Briefcase size={16} />
        <span>Target job</span>
      </div>
      <h2>{job.title ?? 'Untitled job'}</h2>
      <p>{job.company ?? 'Unknown company'}{job.location ? ` · ${job.location}` : ''}</p>
      <div className="resume-context-badges">
        {job.source_board && <span className="bdg bdg-neutral">{job.source_board}</span>}
        {job.is_remote ? <span className="bdg bdg-accent">Remote</span> : null}
        {relevance != null && <span className={`bdg ${relevance >= 55 ? 'bdg-success' : 'bdg-warning'}`}>{relevance}% relevance</span>}
        {scam != null && <span className={`bdg ${job.scam_flag ? 'bdg-danger' : 'bdg-success'}`}>{scam}% scam risk</span>}
      </div>
    </div>
  )
}

function TailorContextRail({
  job,
  hasResume,
  activeView,
  coverage,
}: {
  job: JobSummary | null
  hasResume: boolean
  activeView: View
  coverage: number | null
}) {
  const coverageText = coverage == null ? 'Run gap view' : `${Math.round(coverage * 100)}%`
  return (
    <aside className="resume-context-rail" aria-label="Tailoring context">
      <JobContextCard job={job} />
      <div className="resume-context-section">
        <p className="resume-section-label">Readiness</p>
        <div className="resume-check-list">
          <div className={hasResume ? 'complete' : ''}><CheckCircle size={13} /> Active resume</div>
          <div className={job ? 'complete' : ''}><CheckCircle size={13} /> Target job</div>
          <div className={AI_VIEWS.has(activeView) ? 'warning' : 'complete'}><ShieldAlert size={13} /> Human review</div>
          <div><FileCheck2 size={13} /> Export after approval</div>
        </div>
      </div>
      <div className="resume-context-section">
        <p className="resume-section-label">Current Focus</p>
        <div className="resume-focus-card">
          <span>{VIEWS.find(v => v.id === activeView)?.label}</span>
          <strong>{coverageText}</strong>
          <small>{coverage == null ? 'Coverage appears after Gap Analysis loads.' : 'Resume-to-job keyword coverage.'}</small>
        </div>
      </div>
    </aside>
  )
}

export function ResumeTailor() {
  const [searchParams] = useSearchParams()
  const [jobId, setJobId] = useState<number | null>(() => {
    const targetJobId = Number(searchParams.get('jobId'))
    return Number.isFinite(targetJobId) && targetJobId > 0 ? targetJobId : null
  })
  const [view, setView] = useState<View>('gap')
  const jobs = useJobs({ limit: 200 })
  const activeResume = useActiveResume()

  const gap = useResumeGaps(view === 'gap' ? jobId : null)
  const draft = useResumeDraft(view === 'draft' ? jobId : null)

  const active = view === 'gap' ? gap : view === 'draft' ? draft : { isLoading: false, error: null, data: null }
  const isLoading = active.isLoading
  const error = active.error as Error | null
  const selectedJob = (jobs.data?.items ?? []).find(j => j.id === jobId) ?? null
  const hasActiveResume = Boolean(activeResume.data && !activeResume.error)
  const selectedViewLabel = VIEWS.find(v => v.id === view)?.label ?? 'Tailoring'
  const coverage = view === 'gap' && gap.data ? gap.data.coverage : null

  function handleJobChange(id: number | null) {
    setJobId(id)
    setView('gap')
  }

  function renderView() {
    if (!jobId) {
      return (
        <div className="resume-empty-workbench">
          <Empty
            message="Select a job to start tailoring."
            detail="Choose a job, then move through gap analysis, draft suggestions, AI bullets, cover letters, and export history."
            action={<a className="btn btn-sm btn-primary" href="/jobs">Browse jobs</a>}
          />
        </div>
      )
    }

    if (isLoading) return <Spinner label="Loading tailoring data" />
    if (error) return <ErrorBanner message={error.message} />

    if (view === 'gap' && gap.data) return <GapPanel gap={gap.data} />
    if (view === 'draft' && draft.data) return <DraftPanel draft={draft.data} jobId={jobId} />
    if (view === 'bullets') return <BulletsPanel jobId={jobId} />
    if (view === 'cover') return <CoverLetterPanel jobId={jobId} />
    if (view === 'history') return <HistoryPanel jobId={jobId} />
    return null
  }

  return (
    <div className="resume-tailor-page">
      <div className="resume-tailor-sidebar">
        <div className="resume-tailor-sidebar-head">
          <div>
            <div className="resume-tailor-brand">
              <FileText size={17} />
              <span>Resume Tailor</span>
            </div>
            <p>Grounded drafts for one selected job.</p>
          </div>
        </div>

        <div className="resume-tailor-sidebar-body">
          <div className="resume-sidebar-section">
            <p className="resume-section-label">Active Resume</p>
            <ResumeCard />
          </div>

          <div className="resume-sidebar-section">
            <p className="resume-section-label">Target Job</p>
            <JobPicker value={jobId} onChange={handleJobChange} jobs={jobs.data?.items ?? []} isLoading={jobs.isLoading} />
          </div>

          <div className="resume-sidebar-section">
            <p className="resume-section-label">Workflow</p>
            <ResumeWorkflowCard view={view} onViewChange={setView} disabled={!jobId} />
          </div>
        </div>
      </div>

      <div className="resume-tailor-main">
        <div className="resume-workbench">
          <header className="resume-workbench-header">
            <div>
              <p className="resume-section-label">{jobId ? `Job #${jobId}` : 'No target selected'}</p>
              <h1>{selectedViewLabel}</h1>
              <p>{selectedJob ? `${selectedJob.title ?? 'Untitled job'} at ${selectedJob.company ?? 'Unknown company'}` : 'Pick a role and the workspace will prepare the next best action.'}</p>
            </div>
            <div className="resume-header-actions">
              <StatusTile icon={<FileText size={14} />} label="Resume" value={hasActiveResume ? 'Ready' : 'Needed'} tone={hasActiveResume ? 'success' : 'warning'} />
              <StatusTile icon={<Target size={14} />} label="Target" value={jobId ? 'Selected' : 'Open'} tone={jobId ? 'accent' : 'neutral'} />
              <StatusTile icon={<ClipboardCheck size={14} />} label="Review" value="Required" tone="warning" />
            </div>
          </header>

          <div className="resume-workbench-grid">
            <section className="resume-content-panel" aria-label={selectedViewLabel}>
              <div className="resume-panel-titlebar">
                <div>
                  <p className="resume-section-label">{selectedViewLabel}</p>
                  <h2>{jobId ? `Tailoring workspace for Job #${jobId}` : 'Tailoring workspace'}</h2>
                </div>
                {AI_VIEWS.has(view) && <span className="bdg bdg-warning"><ShieldAlert size={10} /> AI review</span>}
              </div>
              <div className="resume-panel-body">
                {renderView()}
              </div>
            </section>

            <TailorContextRail job={selectedJob} hasResume={hasActiveResume} activeView={view} coverage={coverage} />
          </div>
        </div>
      </div>
    </div>
  )
}
