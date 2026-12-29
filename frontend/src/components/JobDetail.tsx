import { useState, useRef, useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BarChart2, Banknote, BookmarkCheck, BookmarkMinus, Building2,
  CheckCircle, ChevronDown, ChevronUp, Clock, EyeOff, ExternalLink,
  FileText, Link2, MapPin, RefreshCw, RotateCcw, Send, Shield, StickyNote, X,
  Sparkles, History, TrendingUp, Zap, ListChecks, Printer,
} from 'lucide-react'
import { applicationsApi } from '../api/applications'
import { jobsApi, type JobDetail, type JobSource } from '../api/jobs'
import { resumeApi } from '../api/resume'
import { scamApi } from '../api/scam'
import { ErrorBanner, Spinner } from './StateViews'
import {
  formatAge,
  formatDescription,
  normalizeSalary,
  injectLinks,
  type DescBlock,
  type TextPart,
} from '../utils/jobFormat'

interface Props {
  jobId: number
  onClose: () => void
}

// ── Sub-components ────────────────────────────────────────────────────────────

function ScoreBar({ score, flag }: { score: number | null; flag: number | null }) {
  if (score == null) return <span style={{ fontSize: 12, color: 'var(--text-3)' }}>Not scored</span>
  const pct = Math.round(score * 100)
  const fillClass = flag ? 'score-fill-danger' : score >= 0.4 ? 'score-fill-warning' : 'score-fill-success'
  const color = flag ? 'var(--danger)' : score >= 0.4 ? 'var(--warning)' : 'var(--success)'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
      <div className="score-track" style={{ flex: 1 }}>
        <div className={fillClass} style={{ width: `${pct}%` }} />
      </div>
      <span style={{ fontSize: 12, fontWeight: 700, color, fontFamily: 'DM Mono, monospace', minWidth: 32 }}>{pct}%</span>
      <span className={`bdg ${flag ? 'bdg-danger' : score >= 0.4 ? 'bdg-warning' : 'bdg-success'}`}>
        {flag ? 'Flagged' : score >= 0.4 ? 'Borderline' : 'Clean'}
      </span>
    </div>
  )
}

function Section({
  icon, title, defaultOpen = true, children,
}: {
  icon: React.ReactNode; title: string; defaultOpen?: boolean; children: React.ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div style={{ borderTop: '1px solid var(--border)', paddingTop: 14, marginTop: 14 }}>
      <button
        onClick={() => setOpen(v => !v)}
        style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', background: 'none', border: 'none', cursor: 'pointer', padding: 0, marginBottom: open ? 10 : 0, color: 'var(--text)', fontFamily: 'inherit' }}
      >
        <span style={{ fontWeight: 700, fontSize: 13, display: 'flex', alignItems: 'center', gap: 7 }}>
          {icon}
          {title}
        </span>
        {open
          ? <ChevronUp size={14} style={{ color: 'var(--text-3)', flexShrink: 0 }} />
          : <ChevronDown size={14} style={{ color: 'var(--text-3)', flexShrink: 0 }} />}
      </button>
      {open && children}
    </div>
  )
}

function RichText({ parts }: { parts: TextPart[] }) {
  return (
    <>
      {parts.map((p, i) =>
        typeof p === 'string' ? (
          <span key={i}>{p}</span>
        ) : (
          <a key={i} href={p.href} target="_blank" rel="noreferrer"
            style={{ color: 'var(--accent)', textDecoration: 'underline', wordBreak: 'break-all' }}>
            {p.label}
          </a>
        )
      )}
    </>
  )
}

function DescBlocks({ blocks }: { blocks: DescBlock[] }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {blocks.map((b, i) => {
        if (b.type === 'heading') {
          return (
            <p key={i} style={{ fontSize: 12, fontWeight: 700, color: 'var(--text)', textTransform: 'uppercase', letterSpacing: '0.05em', marginTop: 8 }}>
              {b.text}
            </p>
          )
        }
        if (b.type === 'bullet') {
          return (
            <div key={i} style={{ display: 'flex', gap: 8, fontSize: 13, color: 'var(--text-2)', lineHeight: 1.6 }}>
              <span style={{ color: 'var(--text-3)', flexShrink: 0, marginTop: 1 }}>•</span>
              <span><RichText parts={injectLinks(b.text)} /></span>
            </div>
          )
        }
        return (
          <p key={i} style={{ fontSize: 13, color: 'var(--text-2)', lineHeight: 1.7 }}>
            <RichText parts={injectLinks(b.text)} />
          </p>
        )
      })}
    </div>
  )
}

type ExtractedSections = {
  summary: DescBlock[]
  company: DescBlock[]
  responsibilities: DescBlock[]
  requirements: DescBlock[]
  benefits: DescBlock[]
}

const SUMMARY_SECTION_RE = /\b(introduction|job overview|position overview|role overview|summary|about the role)\b/i
const COMPANY_SECTION_RE = /\b(about us|about the company|company|who we are|organization|employer|our team)\b/i
const RESPONSIBILITIES_SECTION_RE = /\b(responsibilities|duties|what you(?:'ll| will) do|day-to-day)\b/i
const REQUIREMENTS_SECTION_RE = /\b(requirements?|qualifications?|skills?|what you bring|experience|must have|education)\b/i
const BENEFITS_SECTION_RE = /\b(benefits?|perks|compensation|salary|schedule)\b/i
const STOP_SECTION_RE = /\b(job description|introduction|job overview|position overview|role overview|summary|about the role|about us|about the company|company|who we are|organization|employer|our team|responsibilities|duties|what you(?:'ll| will) do|day-to-day|requirements?|qualifications?|skills?|what you bring|experience|must have|education|benefits?|perks|compensation|salary|how to apply|apply|schedule)\b/i

function blocksAfterHeading(blocks: DescBlock[], headingRe: RegExp): DescBlock[] {
  const headingIndex = blocks.findIndex(block => block.type === 'heading' && headingRe.test(block.text))
  if (headingIndex < 0) return []
  const out: DescBlock[] = []
  for (let i = headingIndex + 1; i < blocks.length; i += 1) {
    const block = blocks[i]
    if (block.type === 'heading' && (STOP_SECTION_RE.test(block.text) || out.length > 0)) break
    out.push(block)
    if (out.length >= 8) break
  }
  return out
}

function extractSections(blocks: DescBlock[]): ExtractedSections {
  return {
    summary: blocksAfterHeading(blocks, SUMMARY_SECTION_RE),
    company: blocksAfterHeading(blocks, COMPANY_SECTION_RE),
    responsibilities: blocksAfterHeading(blocks, RESPONSIBILITIES_SECTION_RE),
    requirements: blocksAfterHeading(blocks, REQUIREMENTS_SECTION_RE),
    benefits: blocksAfterHeading(blocks, BENEFITS_SECTION_RE),
  }
}

function ActionStatus({ message }: { message: string | null }) {
  if (!message) return null
  const isError = /failed|error/i.test(message)
  return (
    <div
      role="status"
      className={isError ? 'surface-block-warning' : 'surface-block'}
      style={{ fontSize: 12, color: isError ? 'var(--danger)' : 'var(--text-2)', marginBottom: 12 }}
    >
      {message}
    </div>
  )
}

function GapPanel({ jobId }: { jobId: number }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['gaps', jobId],
    queryFn: () => resumeApi.gaps(jobId),
  })
  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  if (!data) return null
  const pct = Math.round((data.coverage ?? 0) * 100)
  const semanticPct = Math.round((data.semantic_score ?? 0) * 100)
  const semanticLayer = data.semantic_layer === 'relevance_sentence_transformer' ? 'Deep relevance model' : 'Local semantic fallback'
  const { label, color } =
    pct >= 70 ? { label: 'GOOD FIT',    color: 'var(--success)' } :
    pct >= 40 ? { label: 'PARTIAL FIT', color: 'var(--warning)' } :
                { label: 'WEAK FIT',    color: 'var(--danger)'  }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <span style={{ fontSize: 12, fontWeight: 700, color }}>{label}</span>
        <div className="score-track" style={{ flex: 1 }}>
          <div style={{ height: '100%', borderRadius: 99, background: color, width: `${pct}%`, transition: 'width 0.3s' }} />
        </div>
        <span style={{ fontSize: 12, color: 'var(--text-3)', fontWeight: 600, minWidth: 32 }}>{pct}%</span>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
        <span className="bdg bdg-neutral">Semantic {semanticPct}%</span>
        <span className="bdg bdg-neutral">{semanticLayer}</span>
      </div>
      {data.missing.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 5 }}>Missing keywords</p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
            {data.missing.slice(0, 16).map(k => <span key={k} className="bdg bdg-danger">{k}</span>)}
          </div>
        </div>
      )}
      {data.matched.length > 0 && (
        <div>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 5 }}>Matched</p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
            {data.matched.slice(0, 16).map(k => <span key={k} className="bdg bdg-success">{k}</span>)}
          </div>
        </div>
      )}
    </div>
  )
}

type SaveStatus = 'idle' | 'saving' | 'saved' | 'error'

function SaveIndicator({ status }: { status: SaveStatus }) {
  if (status === 'idle') return null
  const color = status === 'saved' ? 'var(--success)' : status === 'error' ? 'var(--danger)' : 'var(--text-3)'
  const text = status === 'saving' ? 'Saving…' : status === 'saved' ? 'Saved' : 'Save failed'
  return <span style={{ fontSize: 11, color }}>{text}</span>
}

function NotesArea({
  label, placeholder, initialValue, onSave, onStatus,
}: {
  label: string; placeholder: string; initialValue: string; onSave: (text: string) => Promise<unknown>
  onStatus?: (message: string) => void
}) {
  const [value, setValue] = useState(initialValue)
  const [status, setStatus] = useState<SaveStatus>('idle')
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const handleChange = (text: string) => {
    setValue(text)
    setStatus('saving')
    if (timerRef.current) clearTimeout(timerRef.current)
    timerRef.current = setTimeout(() => {
      onSave(text)
        .then(() => {
          setStatus('saved')
          onStatus?.(`${label} saved.`)
        })
        .catch(() => {
          setStatus('error')
          onStatus?.(`${label} save failed.`)
        })
    }, 900)
  }

  useEffect(() => () => { if (timerRef.current) clearTimeout(timerRef.current) }, [])

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>{label}</p>
        <SaveIndicator status={status} />
      </div>
      <textarea
        className="form-textarea"
        rows={3}
        placeholder={placeholder}
        value={value}
        onChange={e => handleChange(e.target.value)}
      />
    </div>
  )
}

function TimelinePanel({ jobId }: { jobId: number }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['timeline', jobId],
    queryFn: () => jobsApi.timeline(jobId),
  })
  if (isLoading) return <Spinner />
  if (error) return <ErrorBanner message={(error as Error).message} />
  if (!data || data.length === 0) return <p style={{ fontSize: 12, color: 'var(--text-3)', fontStyle: 'italic' }}>No events yet.</p>

  const EVENT_COLORS: Record<string, string> = {
    posted: 'var(--text-3)',
    scraped: 'var(--accent)',
    viewed: 'var(--text-2)',
    tailored: 'var(--warning)',
    applied: 'var(--success)',
    status: 'var(--success)',
    follow_up: 'var(--accent)',
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 0 }}>
      {data.map((ev, i) => (
        <div key={i} style={{ display: 'flex', gap: 10, alignItems: 'flex-start', paddingBottom: 10, position: 'relative' }}>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', flexShrink: 0 }}>
            <div style={{ width: 8, height: 8, borderRadius: '50%', background: EVENT_COLORS[ev.event] ?? 'var(--text-3)', marginTop: 4, flexShrink: 0 }} />
            {i < data.length - 1 && <div style={{ width: 1, flex: 1, background: 'var(--border)', minHeight: 14, marginTop: 2 }} />}
          </div>
          <div>
            <p style={{ fontSize: 13, color: 'var(--text)', fontWeight: 500 }}>{ev.label}</p>
            <p style={{ fontSize: 11, color: 'var(--text-3)' }}>{formatAge(ev.at)}</p>
          </div>
        </div>
      ))}
    </div>
  )
}

function SourceComparison({ sources }: { sources: JobSource[] }) {
  if (sources.length < 2) return null
  const salaryDisplays = sources
    .map(src => normalizeSalary(src.salary_min, src.salary_max, src.salary_interval, src.salary_currency)?.display)
    .filter((value): value is string => !!value)
  const uniqueSalaries = new Set(salaryDisplays)
  const trustLabels = new Set(sources.map(src => src.trust_source ?? 'commercial'))
  return (
    <div className="surface-block" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <p style={{ fontSize: 12, fontWeight: 700, color: 'var(--text)' }}>Cross-board duplicate</p>
      <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.5 }}>
        Found on {sources.length} boards: {sources.map(src => src.source_board).join(', ')}.
      </p>
      {uniqueSalaries.size > 1 && (
        <p style={{ fontSize: 12, color: 'var(--warning)', lineHeight: 1.5 }}>
          Salary differs by source. Compare the board rows before relying on one range.
        </p>
      )}
      {trustLabels.size > 1 && (
        <p style={{ fontSize: 12, color: 'var(--text-3)', lineHeight: 1.5 }}>
          Trust source differs across listings.
        </p>
      )}
    </div>
  )
}

function buildPrintHtml(job: JobDetail, descriptionBlocks: DescBlock[], extractedSections: ExtractedSections): string {
  const esc = (value: unknown) => String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch] ?? ch))
  const blocksHtml = (blocks: DescBlock[]) => blocks.map(block => {
    if (block.type === 'heading') return `<h3>${esc(block.text)}</h3>`
    if (block.type === 'bullet') return `<li>${esc(block.text)}</li>`
    return `<p>${esc(block.text)}</p>`
  }).join('')
  const salary = normalizeSalary(job.salary_min, job.salary_max, job.salary_interval, job.salary_currency)
  const sourceRows = (job.sources ?? []).map(src => {
    const srcSalary = normalizeSalary(src.salary_min, src.salary_max, src.salary_interval, src.salary_currency)
    return `<tr><td>${esc(src.source_board)}</td><td>${esc(srcSalary?.display ?? '')}</td><td>${esc(src.trust_source ?? '')}</td><td>${esc(src.url ?? '')}</td></tr>`
  }).join('')
  return `<!doctype html>
<html><head><title>${esc(job.title)} - Job Detail</title>
<style>
body{font-family:Arial,sans-serif;color:#111;line-height:1.45;margin:32px;max-width:840px}
h1{font-size:24px;margin:0 0 4px} h2{font-size:16px;margin:24px 0 8px;border-bottom:1px solid #ddd;padding-bottom:4px}
h3{font-size:13px;margin:14px 0 6px;text-transform:uppercase;letter-spacing:.04em}
p,li,td{font-size:12px} table{width:100%;border-collapse:collapse} td,th{border:1px solid #ddd;padding:6px;text-align:left;vertical-align:top}
.muted{color:#555} .badge{display:inline-block;border:1px solid #aaa;border-radius:999px;padding:2px 8px;font-size:11px;margin-right:4px}
@media print{button{display:none}}
</style></head><body>
<button onclick="window.print()">Print</button>
<h1>${esc(job.title)}</h1>
<p class="muted">${esc(job.company)}${job.location ? ` · ${esc(job.location)}` : ''}</p>
<p><span class="badge">${esc(job.source_board)}</span>${job.job_type ? `<span class="badge">${esc(job.job_type)}</span>` : ''}${job.trust_source ? `<span class="badge">${esc(job.trust_source)}</span>` : ''}</p>
<h2>Overview</h2>
<p>${esc(salary?.display ?? 'Salary not listed')}</p>
<p>${esc([job.city, job.province, job.country].filter(Boolean).join(', '))}</p>
${extractedSections.summary.length ? `<h2>Role Summary</h2>${blocksHtml(extractedSections.summary)}` : ''}
${extractedSections.company.length ? `<h2>Company</h2>${blocksHtml(extractedSections.company)}` : ''}
${extractedSections.responsibilities.length ? `<h2>Responsibilities</h2>${blocksHtml(extractedSections.responsibilities)}` : ''}
${extractedSections.requirements.length ? `<h2>Qualifications</h2>${blocksHtml(extractedSections.requirements)}` : ''}
${extractedSections.benefits.length ? `<h2>Benefits</h2>${blocksHtml(extractedSections.benefits)}` : ''}
<h2>Signals</h2>
<p>Scam: ${esc(job.scam_score != null ? `${Math.round(job.scam_score * 100)}%` : 'Not scored')} ${job.scam_flag ? '(flagged)' : ''}</p>
<p>Relevance: ${esc(job.relevance_score != null ? `${Math.round(job.relevance_score * 100)}%` : 'Not scored')}</p>
<h2>Description</h2>${blocksHtml(descriptionBlocks)}
${sourceRows ? `<h2>Sources</h2><table><thead><tr><th>Board</th><th>Salary</th><th>Trust</th><th>URL</th></tr></thead><tbody>${sourceRows}</tbody></table>` : ''}
</body></html>`
}

// ── Main panel ────────────────────────────────────────────────────────────────

export function JobDetailPanel({ jobId, onClose }: Props) {
  const qc = useQueryClient()
  const [descExpanded, setDescExpanded] = useState(false)
  const [actionMessage, setActionMessage] = useState<string | null>(null)

  const { data: job, isLoading, error } = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => jobsApi.get(jobId),
  })

  const companyNotesQ = useQuery({
    queryKey: ['company-notes', jobId],
    queryFn: () => jobsApi.getCompanyNotes(jobId),
    enabled: !!job,
  })

  const hide = useMutation({
    mutationFn: () => jobsApi.hide(jobId),
    onSuccess: () => {
      setActionMessage('Job hidden from your feed.')
      qc.invalidateQueries({ queryKey: ['jobs'] })
      window.setTimeout(onClose, 450)
    },
    onError: () => setActionMessage('Hide action failed.'),
  })
  const toggleSave = useMutation({
    mutationFn: () => job?.is_bookmarked ? jobsApi.unsave(jobId) : jobsApi.save(jobId),
    onSuccess: () => {
      setActionMessage(job?.is_bookmarked ? 'Removed from saved jobs.' : 'Saved for later review.')
      qc.invalidateQueries({ queryKey: ['jobs'] })
      qc.invalidateQueries({ queryKey: ['job', jobId] })
    },
    onError: () => setActionMessage('Save action failed.'),
  })
  const apply = useMutation({
    mutationFn: () => applicationsApi.apply(jobId),
    onSuccess: () => {
      setActionMessage('Application marked as applied and added to the timeline.')
      qc.invalidateQueries({ queryKey: ['jobs'] })
      qc.invalidateQueries({ queryKey: ['job', jobId] })
      qc.invalidateQueries({ queryKey: ['timeline', jobId] })
    },
    onError: () => setActionMessage('Could not mark this job as applied.'),
  })
  const rescoreScam = useMutation({
    mutationFn: () => scamApi.scoreOne(jobId, false),
    onSuccess: () => { setActionMessage('Scam score refreshed.'); qc.invalidateQueries({ queryKey: ['job', jobId] }); qc.invalidateQueries({ queryKey: ['jobs'] }) },
    onError: () => setActionMessage('Scam rescore failed.'),
  })
  const forceLlm = useMutation({
    mutationFn: () => scamApi.scoreOne(jobId, true),
    onSuccess: () => { setActionMessage('LLM scam review completed.'); qc.invalidateQueries({ queryKey: ['job', jobId] }); qc.invalidateQueries({ queryKey: ['jobs'] }) },
    onError: () => setActionMessage('LLM scam review failed.'),
  })
  const resetScore = useMutation({
    mutationFn: () => scamApi.queue(jobId),
    onSuccess: () => { setActionMessage('Scam score reset and queued for the next scoring run.'); qc.invalidateQueries({ queryKey: ['job', jobId] }); qc.invalidateQueries({ queryKey: ['jobs'] }) },
    onError: () => setActionMessage('Score reset failed.'),
  })
  const rescoreRelevance = useMutation({
    mutationFn: () => jobsApi.rescoreRelevance(jobId),
    onSuccess: () => { setActionMessage('Relevance score refreshed.'); qc.invalidateQueries({ queryKey: ['job', jobId] }); qc.invalidateQueries({ queryKey: ['jobs'] }) },
    onError: () => setActionMessage('Relevance scoring failed.'),
  })

  if (isLoading) return (
    <div className="detail-panel" style={{ alignItems: 'center', justifyContent: 'center' }}>
      <Spinner />
    </div>
  )
  if (error || !job) return (
    <div className="detail-panel" style={{ padding: 16 }}>
      <ErrorBanner message={(error as Error)?.message ?? 'Job not found.'} />
    </div>
  )

  const salary = normalizeSalary(job.salary_min, job.salary_max, job.salary_interval, job.salary_currency)
  const descBlocks = formatDescription(job.description ?? '')
  const extractedSections = extractSections(descBlocks)
  const DESC_THRESHOLD = 600
  const descLong = (job.description?.length ?? 0) > DESC_THRESHOLD
  const visibleBlocks = descLong && !descExpanded
    ? formatDescription((job.description ?? '').slice(0, DESC_THRESHOLD) + '…')
    : descBlocks
  const printDetail = () => {
    const win = window.open('', '_blank')
    if (!win) {
      setActionMessage('Print view could not be opened.')
      return
    }
    win.opener = null
    win.document.write(buildPrintHtml(job, descBlocks, extractedSections))
    win.document.close()
    win.focus()
  }

  return (
    <div className="detail-panel" data-job-detail-panel tabIndex={-1} aria-label="Job details">
      {/* ── Header ── */}
      <div className="detail-panel-header">
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontWeight: 700, fontSize: 15, color: 'var(--text)', lineHeight: 1.3, marginBottom: 3 }}>
            {job.title ?? '—'}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 12, color: 'var(--text-2)' }}>
              {job.company ?? 'Unknown'}{job.location ? ` · ${job.location}` : ''}
            </span>
            {(job.posted_at || job.scraped_at) && (
              <span className="bdg bdg-neutral" style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
                <Clock size={10} />
                {formatAge(job.posted_at ?? job.scraped_at)}
              </span>
            )}
          </div>
        </div>
        <button className="icon-btn" onClick={onClose} aria-label="Close job details" type="button"><X size={16} /></button>
      </div>

      <div className="detail-panel-body">
        <ActionStatus message={actionMessage} />

        {/* ── Meta badges ── */}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 14 }}>
          {job.source_board && <span className="bdg bdg-neutral">{job.source_board}</span>}
          {job.job_type && <span className="bdg bdg-neutral">{job.job_type}</span>}
          {job.is_remote ? <span className="bdg bdg-accent">Remote</span> : null}
          {job.trust_source === 'government' && <span className="bdg bdg-success">Gov Verified</span>}
          {job.relevance_flag === 1 && <span className="bdg bdg-success">Recommended</span>}
          {job.scam_flag === 1 && <span className="bdg bdg-danger">Scam Risk</span>}
        </div>

        {/* ── Actions ── */}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 16 }}>
          <button
            onClick={() => apply.mutate()}
            disabled={!!job.applied || apply.isPending}
            className={`btn btn-sm ${job.applied ? 'btn-success' : 'btn-primary'}`}
          >
            {job.applied ? <CheckCircle size={13} /> : <Send size={13} />}
            {job.applied ? 'Applied' : apply.isPending ? 'Marking…' : 'Mark Applied'}
          </button>
          <button onClick={() => toggleSave.mutate()} disabled={toggleSave.isPending} className="btn btn-sm btn-outline">
            {job.is_bookmarked ? <BookmarkMinus size={13} /> : <BookmarkCheck size={13} />}
            {job.is_bookmarked ? 'Saved' : 'Save'}
          </button>
          <button onClick={() => hide.mutate()} disabled={hide.isPending} className="btn btn-sm btn-ghost">
            <EyeOff size={13} /> Hide
          </button>
          {job.url && (
            <a href={job.url} target="_blank" rel="noreferrer" className="btn btn-sm btn-ghost" style={{ textDecoration: 'none' }}>
              <ExternalLink size={13} /> View posting
            </a>
          )}
          <button onClick={printDetail} className="btn btn-sm btn-ghost">
            <Printer size={13} /> Print
          </button>
        </div>

        {/* ── Overview ── */}
        <Section icon={<Banknote size={13} style={{ color: 'var(--accent)' }} />} title="Overview">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {salary && (
              <div className="surface-block">
                <p style={{ fontWeight: 700, fontSize: 15, color: 'var(--text)' }}>{salary.display}</p>
                {salary.note && <p style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 2 }}>{salary.note}</p>}
              </div>
            )}
            {(job.city || job.province || job.country || job.is_remote != null) && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 13, color: 'var(--text-2)' }}>
                <MapPin size={13} style={{ color: 'var(--text-3)', flexShrink: 0 }} />
                <span>
                  {[job.city, job.province, job.country].filter(Boolean).join(', ')}
                  {job.is_remote ? ' · Remote' : ''}
                </span>
              </div>
            )}
            {job.job_type && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 13, color: 'var(--text-2)' }}>
                <FileText size={13} style={{ color: 'var(--text-3)', flexShrink: 0 }} />
                <span style={{ textTransform: 'capitalize' }}>{job.job_type.replace('_', ' ')}</span>
              </div>
            )}
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 12, color: 'var(--text-3)' }}>
              <Clock size={12} style={{ flexShrink: 0 }} />
              <span>
                {job.posted_at ? `Posted ${formatAge(job.posted_at)}` : ''}
                {job.posted_at && job.scraped_at ? ' · ' : ''}
                {job.scraped_at ? `Scraped ${formatAge(job.scraped_at)}` : ''}
              </span>
            </div>
          </div>
        </Section>

        {/* ── Company ── */}
        {(job.company || extractedSections.company.length > 0) && (
          <Section icon={<Building2 size={13} style={{ color: 'var(--accent)' }} />} title="Company" defaultOpen={extractedSections.company.length > 0}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="surface-block">
                <p style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{job.company ?? 'Unknown company'}</p>
                <p style={{ fontSize: 12, color: 'var(--text-3)', marginTop: 3 }}>
                  {[job.city, job.province, job.country].filter(Boolean).join(', ') || job.location || 'Location not listed'}
                </p>
                {job.trust_source && (
                  <p style={{ fontSize: 12, color: 'var(--text-3)', marginTop: 3 }}>
                    Source trust: {job.trust_source}
                  </p>
                )}
              </div>
              {extractedSections.company.length > 0 && <DescBlocks blocks={extractedSections.company} />}
            </div>
          </Section>
        )}

        {/* ── Role Summary ── */}
        {extractedSections.summary.length > 0 && (
          <Section icon={<FileText size={13} style={{ color: 'var(--accent)' }} />} title="Role Summary">
            <DescBlocks blocks={extractedSections.summary} />
          </Section>
        )}

        {/* ── Responsibilities ── */}
        {extractedSections.responsibilities.length > 0 && (
          <Section icon={<ListChecks size={13} style={{ color: 'var(--accent)' }} />} title="Responsibilities">
            <DescBlocks blocks={extractedSections.responsibilities} />
          </Section>
        )}

        {/* ── Qualifications ── */}
        {extractedSections.requirements.length > 0 && (
          <Section icon={<ListChecks size={13} style={{ color: 'var(--accent)' }} />} title="Qualifications">
            <DescBlocks blocks={extractedSections.requirements} />
          </Section>
        )}

        {/* ── Benefits ── */}
        {extractedSections.benefits.length > 0 && (
          <Section icon={<Banknote size={13} style={{ color: 'var(--accent)' }} />} title="Benefits">
            <DescBlocks blocks={extractedSections.benefits} />
          </Section>
        )}

        {/* ── Signals (scam + relevance) ── */}
        <Section icon={<Shield size={13} style={{ color: 'var(--warning)' }} />} title="Signals" defaultOpen={!!(job.scam_flag || job.relevance_flag)}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>

            {/* Scam score */}
            <div>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
                <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Scam score</p>
                {job.scam_layer && (
                  <span className={`bdg ${
                    job.scam_layer === 'override' ? 'bdg-warning' :
                    job.scam_layer === 'llm'      ? 'bdg-accent'  :
                    job.scam_layer === 'ml'       ? 'bdg-neutral' : 'bdg-neutral'
                  }`} style={{ fontSize: 10 }}>
                    {job.scam_layer === 'override' ? 'Manual override' :
                     job.scam_layer === 'llm'      ? 'AI reviewed'     :
                     job.scam_layer === 'ml'       ? 'ML scored'       : `Rule: ${job.scam_layer}`}
                  </span>
                )}
              </div>
              <ScoreBar score={job.scam_score} flag={job.scam_flag} />
              {job.scam_reason && (
                <ul style={{ margin: '8px 0 0 0', padding: '0 0 0 16px', display: 'flex', flexDirection: 'column', gap: 3 }}>
                  {job.scam_reason.split(' | ').map((r, i) => (
                    <li key={i} style={{ fontSize: 12, color: job.scam_flag ? 'var(--danger)' : 'var(--text-3)', lineHeight: 1.5 }}>{r}</li>
                  ))}
                </ul>
              )}
            </div>

            {/* Override history */}
            {job.scam_layer === 'override' && job.prior_scam_score != null && (
              <div className="surface-block" style={{ fontSize: 12, color: 'var(--text-3)', display: 'flex', flexDirection: 'column', gap: 3 }}>
                <p style={{ fontWeight: 600, color: 'var(--text-2)' }}>Prior score (before override)</p>
                <p>Score: {Math.round((job.prior_scam_score ?? 0) * 100)}% · {job.prior_scam_flag ? 'Flagged' : 'Clean'} · Layer: {job.prior_scam_layer ?? '—'}</p>
                {job.override_at && <p>Overridden {formatAge(job.override_at)}</p>}
              </div>
            )}

            {/* Scam action buttons */}
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              <button
                className="btn btn-sm btn-ghost"
                onClick={() => rescoreScam.mutate()}
                disabled={rescoreScam.isPending || forceLlm.isPending}
                title="Re-run all scoring layers"
              >
                <RefreshCw size={11} />
                {rescoreScam.isPending ? 'Scoring…' : 'Rescore'}
              </button>
              <button
                className="btn btn-sm btn-ghost"
                onClick={() => forceLlm.mutate()}
                disabled={rescoreScam.isPending || forceLlm.isPending}
                title="Force LLM review — uses ~1 Haiku credit"
              >
                <Zap size={11} />
                {forceLlm.isPending ? 'Running…' : 'Force LLM'}
              </button>
              <button
                className="btn btn-sm btn-ghost"
                onClick={() => resetScore.mutate()}
                disabled={resetScore.isPending}
                title="Clear score — job will be re-scored on next batch run"
              >
                <RotateCcw size={11} />
                {resetScore.isPending ? 'Resetting…' : 'Reset score'}
              </button>
            </div>

            {/* Relevance */}
            <div style={{ borderTop: '1px solid var(--border)', paddingTop: 10 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
                <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Relevance</p>
                <button
                  className="btn btn-sm btn-ghost"
                  onClick={() => rescoreRelevance.mutate()}
                  disabled={rescoreRelevance.isPending}
                  title="Re-run relevance scoring against your profile"
                >
                  <TrendingUp size={11} />
                  {rescoreRelevance.isPending ? 'Scoring…' : 'Re-rank'}
                </button>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <div className="score-track" style={{ flex: 1 }}>
                  <div
                    className={job.relevance_flag === 1 ? 'score-fill-success' : 'score-fill-warning'}
                    style={{ width: `${Math.round((job.relevance_score ?? 0) * 100)}%` }}
                  />
                </div>
                <span style={{ fontSize: 12, fontFamily: 'DM Mono, monospace', color: 'var(--text-3)', minWidth: 32 }}>
                  {job.relevance_score != null ? `${Math.round(job.relevance_score * 100)}%` : '—'}
                </span>
                {job.relevance_flag === 1
                  ? <span className="bdg bdg-success"><Sparkles size={10} /> Match</span>
                  : <span className="bdg bdg-neutral">No match</span>}
              </div>
              {job.relevance_reason && (
                <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.5, marginTop: 6 }}>
                  {job.relevance_reason}
                </p>
              )}
            </div>
          </div>
        </Section>

        {/* ── Description ── */}
        <Section icon={<FileText size={13} style={{ color: 'var(--accent)' }} />} title="Full Description">
          {descBlocks.length > 0 ? (
            <>
              <DescBlocks blocks={visibleBlocks} />
              {descLong && (
                <button
                  onClick={() => setDescExpanded(v => !v)}
                  style={{ marginTop: 8, fontSize: 12, color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer', padding: 0, fontFamily: 'inherit', display: 'flex', alignItems: 'center', gap: 4 }}
                >
                  {descExpanded ? <><ChevronUp size={12} /> Show less</> : <><ChevronDown size={12} /> Show more</>}
                </button>
              )}
            </>
          ) : (
            <p style={{ fontSize: 13, color: 'var(--text-3)', fontStyle: 'italic' }}>No description available.</p>
          )}
        </Section>

        {/* ── Source links ── */}
        {job.sources && job.sources.length > 0 && (
          <Section icon={<Link2 size={13} style={{ color: 'var(--accent)' }} />} title="Source Links" defaultOpen={false}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <SourceComparison sources={job.sources} />
              {job.sources.map((src, i) => (
                <div key={i} className="surface-block" style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 10 }}>
                  <div>
                    <p style={{ fontSize: 12, fontWeight: 600, color: 'var(--text)', marginBottom: 2 }}>{src.source_board}</p>
                    {src.job_id_external && (
                      <p style={{ fontSize: 11, color: 'var(--text-3)' }}>External ID: {src.job_id_external}</p>
                    )}
                    {src.trust_source && (
                      <p style={{ fontSize: 11, color: 'var(--text-3)' }}>Trust: {src.trust_source}</p>
                    )}
                    {(src.salary_min || src.salary_max) && (
                      <p style={{ fontSize: 11, color: 'var(--text-3)' }}>
                        {normalizeSalary(src.salary_min, src.salary_max, src.salary_interval, src.salary_currency)?.display}
                      </p>
                    )}
                    {src.scraped_at && <p style={{ fontSize: 11, color: 'var(--text-3)' }}>{formatAge(src.scraped_at)}</p>}
                  </div>
                  {src.url && (
                    <a href={src.url} target="_blank" rel="noreferrer"
                      style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12, color: 'var(--accent)', textDecoration: 'none', flexShrink: 0 }}>
                      <ExternalLink size={12} /> Open
                    </a>
                  )}
                </div>
              ))}
            </div>
          </Section>
        )}

        {/* ── Resume match ── */}
        <Section icon={<BarChart2 size={13} style={{ color: 'var(--accent)' }} />} title="Resume Match" defaultOpen={false}>
          <GapPanel jobId={jobId} />
        </Section>

        {/* ── Notes ── */}
        <Section icon={<StickyNote size={13} style={{ color: 'var(--accent)' }} />} title="Job Notes" defaultOpen={false}>
          <NotesArea
            key={`job-notes-${jobId}`}
            label="Personal notes"
            placeholder="Add notes about this job — interview tips, contacts, deadlines…"
            initialValue={job.notes ?? ''}
            onSave={(text) => jobsApi.saveNotes(jobId, text)}
            onStatus={setActionMessage}
          />
        </Section>

        {/* ── Company notes ── */}
        {job.company && (
          <Section icon={<Building2 size={13} style={{ color: 'var(--accent)' }} />} title={`Notes: ${job.company}`} defaultOpen={false}>
            <NotesArea
              key={`company-notes-${jobId}-${companyNotesQ.data?.notes ?? 'loading'}`}
              label="Company notes (shared across all jobs at this company)"
              placeholder={`Add notes about ${job.company} — culture, hiring process, red flags…`}
              initialValue={companyNotesQ.data?.notes ?? ''}
              onSave={(text) => jobsApi.saveCompanyNotes(jobId, text)}
              onStatus={setActionMessage}
            />
          </Section>
        )}

        {/* ── Timeline ── */}
        <Section icon={<History size={13} style={{ color: 'var(--accent)' }} />} title="Timeline" defaultOpen={false}>
          <TimelinePanel jobId={jobId} />
        </Section>
      </div>
    </div>
  )
}
