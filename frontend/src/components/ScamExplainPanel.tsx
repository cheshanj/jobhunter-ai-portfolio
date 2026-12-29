import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, RotateCcw, Shield, ShieldOff, X, Zap } from 'lucide-react'
import { scamApi, type ScamJobSummary } from '../api/scam'
import { ErrorBanner, Spinner } from './StateViews'
import { OverrideModal } from './OverrideModal'

interface Props {
  job: ScamJobSummary
  onClose: () => void
}

const LAYER_CONFIG: Record<string, { label: string; cls: string }> = {
  rule:     { label: 'Rule filter',  cls: 'bdg-rule' },
  ml:       { label: 'ML model',     cls: 'bdg-ml' },
  llm:      { label: 'LLM (Haiku)', cls: 'bdg-llm' },
  override: { label: 'Manual override', cls: 'bdg-override' },
}

function PipelineViz({ layer }: { layer: string | null }) {
  const stages = [
    { key: 'rule', label: 'Rule Filter', desc: 'Pattern matching' },
    { key: 'ml',   label: 'ML Model',    desc: 'ONNX inference' },
    { key: 'llm',  label: 'LLM Haiku',  desc: 'Claude analysis' },
  ]

  const activeIndex = stages.findIndex(s => s.key === layer)

  return (
    <div style={{ display: 'flex', gap: 8, marginBottom: 4 }}>
      {stages.map((stage, i) => {
        const isDone   = i < activeIndex
        const isActive = i === activeIndex
        const isPending = i > activeIndex
        const cardCls = isActive ? 'pipeline-card pipeline-card-active' : isDone ? 'pipeline-card pipeline-card-done' : 'pipeline-card'
        return (
          <div key={stage.key} className={cardCls} style={{ opacity: isPending ? 0.5 : 1 }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: isActive ? 'var(--accent)' : isDone ? 'var(--success)' : 'var(--text-3)', marginBottom: 2 }}>
              {stage.label}
              {isActive && ' ←'}
            </div>
            <div style={{ fontSize: 10, color: 'var(--text-3)' }}>{stage.desc}</div>
          </div>
        )
      })}
    </div>
  )
}

export function ScamExplainPanel({ job, onClose }: Props) {
  const qc = useQueryClient()
  const [showOverride, setShowOverride] = useState(false)
  const [showLlmWarn, setShowLlmWarn] = useState(false)

  const { data: explain, isLoading, error } = useQuery({
    queryKey: ['scam-explain', job.id],
    queryFn: () => scamApi.explain(job.id),
  })

  const forceRescore = useMutation({
    mutationFn: () => scamApi.scoreOne(job.id, true),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['scam-flagged'] })
      qc.invalidateQueries({ queryKey: ['scam-scored'] })
      qc.invalidateQueries({ queryKey: ['scam-explain', job.id] })
      qc.invalidateQueries({ queryKey: ['scam-stats'] })
      setShowLlmWarn(false)
    },
  })

  const queueRescore = useMutation({
    mutationFn: () => scamApi.queue(job.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['scam-flagged'] })
      qc.invalidateQueries({ queryKey: ['scam-scored'] })
      qc.invalidateQueries({ queryKey: ['scam-explain', job.id] })
    },
  })

  const pct = explain?.scam_score != null && explain.scam_score >= 0 ? Math.round(explain.scam_score * 100) : null
  const isFlagged = explain?.scam_flag

  return (
    <>
      <div className="detail-panel">
        {/* Header */}
        <div className="detail-panel-header">
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontWeight: 700, fontSize: 15, color: 'var(--text)', lineHeight: 1.3, marginBottom: 3, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {job.title ?? '—'}
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-2)' }}>
              {job.company ?? 'Unknown'} · {job.source_board}
            </div>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close scam details"><X size={16} /></button>
        </div>

        {isLoading && <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spinner /></div>}
        {error && <div style={{ padding: 16 }}><ErrorBanner message={(error as Error).message} /></div>}

        {explain && (
          <div className="detail-panel-body">
            {/* Override banner */}
            {explain.scam_layer === 'override' && (
              <div style={{ padding: '10px 14px', background: 'var(--accent-subtle)', borderRadius: 10, border: '1px solid oklch(0.65 0.22 50 / 0.28)', marginBottom: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
                <Shield size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                <span style={{ fontSize: 12, color: 'var(--accent)', fontWeight: 600 }}>Manual override applied</span>
              </div>
            )}

            {/* Verdict */}
            <div className="surface-block" style={{ marginBottom: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Verdict</p>
                {explain.scam_layer && (
                  <span className={`bdg ${LAYER_CONFIG[explain.scam_layer]?.cls ?? 'bdg-neutral'}`}>
                    {LAYER_CONFIG[explain.scam_layer]?.label ?? explain.scam_layer}
                  </span>
                )}
              </div>
              {pct === null && !isFlagged ? (
                <span className="bdg bdg-neutral">Unscored</span>
              ) : (
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <div className="score-track" style={{ flex: 1 }}>
                    <div
                      className={isFlagged ? 'score-fill-danger' : (explain.scam_score ?? 0) >= 0.4 ? 'score-fill-warning' : 'score-fill-success'}
                      style={{ width: `${pct ?? 0}%` }}
                    />
                  </div>
                  <span style={{ fontSize: 14, fontWeight: 800, color: isFlagged ? 'var(--danger)' : (explain.scam_score ?? 0) >= 0.4 ? 'var(--warning)' : 'var(--success)', fontFamily: 'DM Mono, monospace' }}>
                    {pct ?? '—'}%
                  </span>
                  <span className={`bdg ${isFlagged ? 'bdg-danger' : (explain.scam_score ?? 0) >= 0.4 ? 'bdg-warning' : 'bdg-success'}`}>
                    {isFlagged ? 'Flagged' : (explain.scam_score ?? 0) >= 0.4 ? 'Borderline' : 'Clean'}
                  </span>
                </div>
              )}
              {explain.live && (
                <p style={{ fontSize: 11, color: 'var(--warning)', marginTop: 8 }}>Live result — not yet written to DB.</p>
              )}
            </div>

            {/* Actions */}
            <div className="scam-detail-actions">
              <button
                onClick={() => queueRescore.mutate()}
                disabled={queueRescore.isPending}
                className="btn btn-md btn-outline"
              >
                <RotateCcw size={14} />
                {queueRescore.isPending ? 'Queuing…' : 'Queue re-score'}
              </button>

              {!showLlmWarn ? (
                <button
                  onClick={() => setShowLlmWarn(true)}
                  className="btn btn-md btn-warning"
                >
                  <Zap size={14} /> Force LLM
                </button>
              ) : (
                <div className="surface-block-warning scam-llm-confirm">
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
                    <AlertTriangle size={14} style={{ color: 'var(--warning)', flexShrink: 0 }} />
                    <p style={{ fontSize: 12, color: 'var(--text-2)' }}>Calls Claude Haiku and uses credits. Proceed?</p>
                  </div>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      onClick={() => forceRescore.mutate()}
                      disabled={forceRescore.isPending}
                      className="btn btn-sm btn-primary"
                    >
                      {forceRescore.isPending ? <><Spinner />Scoring…</> : 'Yes, re-score'}
                    </button>
                    <button onClick={() => setShowLlmWarn(false)} className="btn btn-sm btn-ghost">
                      Cancel
                    </button>
                  </div>
                  {forceRescore.error && (
                    <p style={{ fontSize: 12, color: 'var(--danger)', marginTop: 8 }}>
                      {(forceRescore.error as Error).message}
                    </p>
                  )}
                </div>
              )}

              <button
                onClick={() => setShowOverride(true)}
                className="btn btn-md btn-outline"
              >
                <ShieldOff size={14} /> Override
              </button>
            </div>

            {/* Pipeline */}
            <div style={{ marginBottom: 14 }}>
              <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Pipeline</p>
              <PipelineViz layer={explain.scam_layer ?? null} />
            </div>

            {/* Reason */}
            {explain.scam_reason && (
              <div className="surface-block" style={{ marginBottom: 14 }}>
                <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 8 }}>Reason</p>
                <ul style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                  {explain.scam_reason.split(' | ').map((r, i) => (
                    <li key={i} style={{ fontSize: 13, color: 'var(--text-2)', display: 'flex', gap: 8 }}>
                      <span style={{ color: 'var(--border)', flexShrink: 0 }}>·</span>
                      {r}
                    </li>
                  ))}
                </ul>
              </div>
            )}

          </div>
        )}
      </div>

      {showOverride && (
        <OverrideModal jobId={job.id} jobTitle={job.title} onClose={() => setShowOverride(false)} />
      )}
    </>
  )
}
