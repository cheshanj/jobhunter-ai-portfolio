import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, BarChart3, CheckSquare, ChevronDown, Info, Play, Zap } from 'lucide-react'
import { scamApi, type ScamJobSummary } from '../api/scam'
import { settingsApi } from '../api/settings'
import { ScamExplainPanel } from '../components/ScamExplainPanel'
import { Empty, ErrorBanner, Spinner } from '../components/StateViews'

type Tab = 'unscored' | 'flagged' | 'borderline' | 'all'

const TABS: { key: Tab; label: string }[] = [
  { key: 'unscored',  label: 'Unscored' },
  { key: 'flagged',    label: 'Flagged' },
  { key: 'borderline', label: 'Borderline' },
  { key: 'all',        label: 'All Scored' },
]

const LAYER_CLS: Record<string, string> = {
  rule:     'bdg-rule',
  ml:       'bdg-ml',
  llm:      'bdg-llm',
  override: 'bdg-override',
}

const LAYER_COPY: Record<string, string> = {
  rule: 'Rule filter: fast deterministic checks for missing company info, risky phrases, salary anomalies, and contact/payment red flags.',
  ml: 'ML model: Random Forest/ONNX score from job text and metadata after rules did not make a final call.',
  llm: 'LLM review: Claude Haiku is used only for borderline or explicitly forced cases and costs API credits.',
  override: 'Manual override: an admin/user correction replaced the automated verdict and preserved the prior score.',
}

function ScoreChip({ score, flag }: { score: number | null; flag: number | null }) {
  if (score == null) return <span style={{ fontSize: 12, color: 'var(--text-3)' }}>—</span>
  const pct = Math.round(score * 100)
  const cls = flag ? 'bdg-danger' : score >= 0.4 ? 'bdg-warning' : 'bdg-success'
  return <span className={`bdg ${cls}`} style={{ fontFamily: 'DM Mono, monospace', minWidth: 40, justifyContent: 'center' }}>{pct}%</span>
}

function JobRow({
  job, selected, checked, onToggleChecked, onClick,
}: {
  job: ScamJobSummary
  selected: boolean
  checked: boolean
  onToggleChecked: () => void
  onClick: () => void
}) {
  return (
    <div
      className={`job-row${selected ? ' job-row-selected' : ''}`}
      style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}
    >
      <input
        type="checkbox"
        checked={checked}
        onChange={onToggleChecked}
        aria-label={`Select ${job.title ?? 'job'}`}
        style={{ marginTop: 3, accentColor: 'var(--accent)', flexShrink: 0 }}
      />
      <button
        type="button"
        onClick={onClick}
        aria-pressed={selected}
        style={{ appearance: 'none', border: 0, padding: 0, background: 'transparent', color: 'inherit', font: 'inherit', textAlign: 'left', minWidth: 0, flex: 1, cursor: 'pointer' }}
      >
        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 8, marginBottom: 4 }}>
          <div style={{ minWidth: 0, flex: 1 }}>
          <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--text)', lineHeight: 1.3, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>
            {job.title ?? '—'}
          </div>
        </div>
        <ScoreChip score={job.scam_score} flag={job.scam_flag} />
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 12, color: 'var(--text-2)' }}>{job.company ?? 'Unknown'}</span>
        {job.location && <span style={{ fontSize: 12, color: 'var(--text-3)' }}>· {job.location}</span>}
        {job.scam_layer && <span className={`bdg ${LAYER_CLS[job.scam_layer] ?? 'bdg-neutral'}`}>{job.scam_layer}</span>}
      </div>
      {job.scam_reason && (
        <p style={{ fontSize: 11, color: 'var(--danger)', lineHeight: 1.5, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
          {job.scam_reason.split(' | ')[0]}
        </p>
      )}
      </button>
    </div>
  )
}

export function ScamInspector() {
  const [tab, setTab] = useState<Tab>('unscored')
  const [selectedJob, setSelectedJob] = useState<ScamJobSummary | null>(null)
  const [checkedIds, setCheckedIds] = useState<Set<number>>(new Set())
  const [scoreAllMsg, setScoreAllMsg] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)
  const [forceConfirm, setForceConfirm] = useState('')
  const [expandedFailure, setExpandedFailure] = useState<number | null>(null)
  const tabRefs = useRef<Record<Tab, HTMLButtonElement | null>>({ unscored: null, flagged: null, borderline: null, all: null })
  const qc = useQueryClient()

  const stats = useQuery({ queryKey: ['scam-stats'], queryFn: scamApi.stats })

  const boardHealth = useQuery({ queryKey: ['board-health'], queryFn: settingsApi.boardHealth })
  const audit = useQuery({ queryKey: ['scam-action-audit'], queryFn: () => scamApi.audit(30) })

  const scoreAll = useMutation({
    mutationFn: () => scamApi.scoreAll(100, true),
    onSuccess: () => {
      setScoreAllMsg({ kind: 'success', text: 'Queued — scoring will run in the background.' })
      qc.invalidateQueries({ queryKey: ['scam-stats'] })
      qc.invalidateQueries({ queryKey: ['scam-unscored'] })
    },
    onError: (err) => setScoreAllMsg({ kind: 'error', text: (err as Error).message }),
  })

  const scoreSelected = useMutation({
    mutationFn: ({ forceLlm }: { forceLlm: boolean }) =>
      scamApi.scoreSelected(Array.from(checkedIds), forceLlm, forceLlm ? forceConfirm : undefined),
    onSuccess: (result) => {
      setScoreAllMsg({ kind: 'success', text: `Scored ${result.total} selected · ${result.flagged} flagged · ${result.failed} failed.` })
      setCheckedIds(new Set())
      setForceConfirm('')
      qc.invalidateQueries({ queryKey: ['scam-stats'] })
      qc.invalidateQueries({ queryKey: ['scam-unscored'] })
      qc.invalidateQueries({ queryKey: ['scam-flagged'] })
      qc.invalidateQueries({ queryKey: ['scam-scored'] })
      qc.invalidateQueries({ queryKey: ['scam-action-audit'] })
    },
    onError: (err) => setScoreAllMsg({ kind: 'error', text: (err as Error).message }),
  })

  const flagged = useQuery({
    queryKey: ['scam-flagged'],
    queryFn: () => scamApi.flagged(200),
    enabled: tab === 'flagged',
  })

  const unscored = useQuery({
    queryKey: ['scam-unscored'],
    queryFn: () => scamApi.unscored(300),
    enabled: tab === 'unscored',
  })

  const scored = useQuery({
    queryKey: ['scam-scored'],
    queryFn: () => scamApi.scored(300),
    enabled: tab === 'borderline' || tab === 'all',
  })

  const jobs: ScamJobSummary[] = (() => {
    if (tab === 'unscored') return unscored.data ?? []
    if (tab === 'flagged') return flagged.data ?? []
    const all = scored.data ?? []
    if (tab === 'borderline') return all.filter(j => !j.scam_flag && (j.scam_score ?? 0) >= 0.3)
    return all
  })()

  const isLoading = tab === 'unscored' ? unscored.isLoading : tab === 'flagged' ? flagged.isLoading : scored.isLoading
  const error     = tab === 'unscored' ? unscored.error     : tab === 'flagged' ? flagged.error     : scored.error

  const emptyMsg =
    tab === 'unscored'  ? 'No unscored jobs. New scraped jobs will appear here before scam review.' :
    tab === 'flagged'    ? 'No flagged jobs. Run a scam score batch first.' :
    tab === 'borderline' ? 'No borderline jobs (score 0.3–0.6, not flagged).' :
                           'No scored jobs yet.'

  const s = stats.data
  const allVisibleSelected = jobs.length > 0 && jobs.every(job => checkedIds.has(job.id))
  const boardWarningCount = boardHealth.data?.boards.filter(b => b.warnings.length > 0).length ?? 0
  const failedRunCount = boardHealth.data?.failed_runs.length ?? 0

  return (
    <div className="fixed-page">
      {/* Header */}
      <div className="page-header scam-page-header">
        <div className="scam-topbar">
          <div>
            <h1 className="page-title">Scam Inspector</h1>
            <p className="page-subtitle">Three-layer hybrid pipeline</p>
          </div>
          <div className="scam-primary-actions">
            {scoreAllMsg && <span style={{ fontSize: 12, color: scoreAllMsg.kind === 'error' ? 'var(--danger)' : 'var(--success)' }}>{scoreAllMsg.text}</span>}
            <button
              className="btn btn-sm btn-outline"
              onClick={() => { setScoreAllMsg(null); scoreAll.mutate() }}
              disabled={scoreAll.isPending}
              title="Queue a background scam score batch for all unscored jobs."
            >
              <Play size={12} />
              {scoreAll.isPending ? 'Queuing…' : 'Score All Unscored'}
            </button>
          </div>
        </div>

        <div className="scam-command-bar" aria-label="Scam scoring actions">
          <label className="scam-select-all">
            <input
              type="checkbox"
              checked={allVisibleSelected}
              onChange={e => setCheckedIds(e.target.checked ? new Set(jobs.map(job => job.id)) : new Set())}
              style={{ accentColor: 'var(--accent)' }}
            />
            {checkedIds.size} selected
          </label>
          <button
            className="btn btn-sm btn-outline"
            disabled={scoreSelected.isPending || checkedIds.size === 0}
            onClick={() => scoreSelected.mutate({ forceLlm: false })}
          >
            <CheckSquare size={12} /> Score selected with pipeline
          </button>
          <div className="scam-force-group">
            <input
              className="filter-input scam-force-input"
              value={forceConfirm}
              onChange={e => setForceConfirm(e.target.value)}
              placeholder="FORCE LLM"
              aria-label="Force LLM confirmation"
            />
            <button
              className="btn btn-sm btn-warning"
              disabled={scoreSelected.isPending || checkedIds.size === 0 || forceConfirm !== 'FORCE LLM'}
              onClick={() => scoreSelected.mutate({ forceLlm: true })}
              title="Uses Claude Haiku credits and rate limits. Type FORCE LLM first."
            >
              <Zap size={12} /> Force LLM
            </button>
          </div>
        </div>

        {/* Stats strip */}
        {s && (
          <div className="scam-status-strip">
            <div className="scam-status-item">
              <span>Total</span>
              <strong>{s.total}</strong>
            </div>
            <div className="scam-status-item">
              <span>Scored</span>
              <strong>{s.scored}</strong>
            </div>
            <div className="scam-status-item">
              <span>Unscored</span>
              <strong>{s.total - s.scored}</strong>
            </div>
            <div className="scam-status-item scam-status-danger">
              <span>Flagged</span>
              <strong>{s.flagged}</strong>
            </div>
            {s.by_layer.slice(0, 4).map(l => (
              <div key={l.scam_layer} className="scam-status-item">
                <span>{l.scam_layer}</span>
                <strong>{l.n}</strong>
              </div>
            ))}
          </div>
        )}

        <details className="scam-diagnostics">
          <summary>
            <span><BarChart3 size={13} /> Diagnostics</span>
            {(boardWarningCount > 0 || failedRunCount > 0) && (
              <span className="bdg bdg-warning">{boardWarningCount + failedRunCount}</span>
            )}
            <ChevronDown size={14} className="scam-diagnostics-chevron" />
          </summary>
          <div className="scam-diagnostics-grid">
            <div className="surface-block">
              <p className="scam-section-label">Scoring layers</p>
              <div className="scam-layer-list">
                {Object.entries(LAYER_COPY).map(([layer, copy]) => (
                  <div key={layer} className="scam-layer-row">
                    <span className={`bdg ${LAYER_CLS[layer] ?? 'bdg-neutral'}`}>{layer}</span>
                    <span>{copy}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="surface-block">
              <p className="scam-section-label">Source health</p>
              <div className="scam-health-list">
                {boardHealth.data?.boards.filter(b => b.warnings.length > 0).map(b => (
                  <div key={b.source_board} className="scam-health-warning">
                    <AlertTriangle size={13} />
                    <div>
                      <p>{b.source_board}</p>
                      {b.warnings.map((w, i) => <span key={i}>{w}</span>)}
                    </div>
                  </div>
                ))}
                {boardHealth.data?.failed_runs.map((r, i) => (
                  <button key={`${r.profile_name}-${i}`} type="button" onClick={() => setExpandedFailure(expandedFailure === i ? null : i)} className="scam-failed-run">
                    {r.profile_name}{r.error_msg ? ` - ${expandedFailure === i ? r.error_msg : r.error_msg.slice(0, 90)}` : ''}
                    {expandedFailure === i && r.finished_at ? ` (${r.finished_at})` : ''}
                  </button>
                ))}
                {!boardWarningCount && !failedRunCount && <span className="scam-muted">No source warnings.</span>}
              </div>
              {boardHealth.data?.trends?.length ? (
                <div className="scam-trend-bars">
                  {boardHealth.data.trends.slice().reverse().map((run, i) => {
                    const total = Math.max(run.jobs_found + run.jobs_failed, 1)
                    const height = Math.max(8, Math.min(42, total * 2))
                    const color = run.status === 'failed' || run.jobs_failed > 0 ? 'var(--danger)' : 'var(--success)'
                    return (
                      <div key={`${run.profile_name}-${run.finished_at}-${i}`} title={`${run.profile_name}: ${run.status}, ${run.jobs_found} found, ${run.jobs_failed} failed`} style={{ height, background: color }} />
                    )
                  })}
                </div>
              ) : null}
            </div>
          </div>
        </details>
      </div>

      {/* Tabs */}
      <div className="tab-nav" role="tablist" aria-label="Scam job categories">
        {TABS.map((t, index) => (
          <button
            key={t.key}
            ref={element => { tabRefs.current[t.key] = element }}
            type="button"
            role="tab"
            id={`scam-tab-${t.key}`}
            aria-controls="scam-tab-panel"
            aria-selected={tab === t.key}
            tabIndex={tab === t.key ? 0 : -1}
            onClick={() => { setTab(t.key); setSelectedJob(null); setCheckedIds(new Set()) }}
            onKeyDown={event => {
              let nextIndex: number | null = null
              if (event.key === 'ArrowRight') nextIndex = (index + 1) % TABS.length
              if (event.key === 'ArrowLeft') nextIndex = (index - 1 + TABS.length) % TABS.length
              if (event.key === 'Home') nextIndex = 0
              if (event.key === 'End') nextIndex = TABS.length - 1
              if (nextIndex == null) return
              event.preventDefault()
              const next = TABS[nextIndex].key
              setTab(next)
              setSelectedJob(null)
              setCheckedIds(new Set())
              tabRefs.current[next]?.focus()
            }}
            className={`tab-btn${tab === t.key ? ' active' : ''}`}
          >
            {t.label}
            {t.key === 'unscored' && s && (
              <span className="tab-count">{Math.max(0, s.total - s.scored)}</span>
            )}
            {t.key === 'flagged' && s && (
              <span className="tab-count">{s.flagged}</span>
            )}
            {t.key === 'borderline' && s && (
              <span className="tab-count">{s.scored - s.flagged}</span>
            )}
          </button>
        ))}
      </div>

      {/* Body: two-pane */}
      <div className="scam-body" id="scam-tab-panel" role="tabpanel" aria-labelledby={`scam-tab-${tab}`} tabIndex={0}>
        <div className="pane-body scam-list">
          {isLoading && <Spinner />}
          {error && <div style={{ padding: 16 }}><ErrorBanner message={(error as Error).message} /></div>}
          {!isLoading && !error && jobs.length === 0 && <Empty message={emptyMsg} />}
          {jobs.map(job => (
            <JobRow
              key={job.id}
              job={job}
              selected={selectedJob?.id === job.id}
              checked={checkedIds.has(job.id)}
              onToggleChecked={() => setCheckedIds(prev => {
                const next = new Set(prev)
                if (next.has(job.id)) next.delete(job.id)
                else next.add(job.id)
                return next
              })}
              onClick={() => setSelectedJob(prev => prev?.id === job.id ? null : job)}
            />
          ))}
        </div>

        {selectedJob && (
          <ScamExplainPanel
            job={selectedJob}
            onClose={() => setSelectedJob(null)}
          />
        )}
      </div>

      {audit.data?.length ? (
        <div style={{ borderTop: '1px solid var(--border)', background: 'var(--surface)', padding: '8px 16px', maxHeight: 150, overflowY: 'auto' }}>
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>
            Scam/Relevance audit
          </p>
          <div style={{ display: 'grid', gap: 4 }}>
            {audit.data.slice(0, 8).map(event => (
              <div key={event.id} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: 'var(--text-2)' }}>
                <Info size={12} style={{ color: 'var(--text-3)', flexShrink: 0 }} />
                <span style={{ fontWeight: 700 }}>{event.event_type}</span>
                <span>{event.summary ?? event.entity_id ?? ''}</span>
                <span style={{ color: 'var(--text-3)', marginLeft: 'auto' }}>{event.created_at?.slice(0, 16)}</span>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  )
}
