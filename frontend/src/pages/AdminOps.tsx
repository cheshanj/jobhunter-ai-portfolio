import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Activity, AlertTriangle, BarChart3, Database, Key, ListChecks, ServerCog, ShieldCheck } from 'lucide-react'
import { settingsApi, type OpsScrapeRun, type TaskRecord } from '../api/settings'
import { ErrorBanner, Spinner } from '../components/StateViews'

function StatCard({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="settings-card" style={{ padding: 16 }}>
      <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>{label}</div>
      <div style={{ fontSize: 24, fontWeight: 800, color: 'var(--text)', lineHeight: 1 }}>{value}</div>
      {sub && <div style={{ fontSize: 12, color: 'var(--text-3)', marginTop: 6 }}>{sub}</div>}
    </div>
  )
}

function Section({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return (
    <div className="settings-card">
      <div className="settings-card-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {icon}
          <span className="settings-card-title">{title}</span>
        </div>
      </div>
      {children}
    </div>
  )
}

function RunRow({ run }: { run: OpsScrapeRun }) {
  const bad = run.status === 'failed' || run.jobs_failed > 0
  return (
    <tr style={{ borderBottom: '1px solid var(--border)' }}>
      <td style={{ padding: '9px 10px', fontWeight: 700, color: 'var(--text)' }}>{run.profile_name}</td>
      <td style={{ padding: '9px 10px' }}><span className={`bdg ${bad ? 'bdg-danger' : run.status === 'running' ? 'bdg-warning' : 'bdg-success'}`}>{run.status}</span></td>
      <td style={{ padding: '9px 10px', color: 'var(--text-2)' }}>{run.jobs_found}</td>
      <td style={{ padding: '9px 10px', color: 'var(--text-2)' }}>{run.jobs_new ?? 0}</td>
      <td style={{ padding: '9px 10px', color: bad ? 'var(--danger)' : 'var(--text-2)' }}>{run.jobs_failed}</td>
      <td style={{ padding: '9px 10px', color: 'var(--text-3)', fontSize: 12 }}>{run.finished_at?.slice(0, 16) ?? run.started_at?.slice(0, 16) ?? '—'}</td>
    </tr>
  )
}

function TaskRow({ task }: { task: TaskRecord }) {
  const bad = task.status === 'failed'
  return (
    <div style={{ padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8, display: 'grid', gap: 4 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
        <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{task.label ?? task.kind}</span>
        <span className={`bdg ${bad ? 'bdg-danger' : task.status === 'running' || task.status === 'queued' ? 'bdg-warning' : 'bdg-success'}`}>{task.status}</span>
      </div>
      <div style={{ fontSize: 12, color: 'var(--text-3)' }}>{task.message ?? task.error ?? task.id}</div>
    </div>
  )
}

export function AdminOps() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['ops-dashboard'],
    queryFn: settingsApi.opsDashboard,
    refetchInterval: 15_000,
  })

  if (isLoading) return <div style={{ padding: 24 }}><Spinner /></div>
  if (error) return <div style={{ padding: 24 }}><ErrorBanner message={(error as Error).message} /></div>
  if (!data) return null

  const taskCounts = data.tasks.reduce<Record<string, number>>((acc, task) => {
    acc[task.status] = (acc[task.status] ?? 0) + 1
    return acc
  }, {})
  const maxTrend = Math.max(...data.result_trends.map(t => t.jobs_found), 1)
  const apiReady = data.api_status.anthropic_key_set
  const modelReady = data.model_health.available && data.model_health.metadata_ok

  return (
    <div className="scroll-page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Admin Ops</h1>
          <p className="page-subtitle">Scrapes, queues, model health, source status, and local data operations</p>
        </div>
      </div>

      <div className="page-content page-content-grid admin-ops-content">
        <div className="admin-ops-stats">
          <StatCard label="Jobs" value={data.db_stats.total_jobs} sub={`${data.db_stats.saved_jobs} saved`} />
          <StatCard label="Scrape runs" value={data.db_stats.total_runs} sub={data.db_stats.latest_scrape?.slice(0, 16) ?? 'No scrape yet'} />
          <StatCard label="Failed runs" value={data.failed_runs.length} sub={`${data.llm_failures.length} scoring failures`} />
          <StatCard label="Tasks" value={data.tasks.length} sub={`${taskCounts.running ?? 0} running · ${taskCounts.queued ?? 0} queued`} />
        </div>

        <div className="admin-ops-grid admin-ops-grid-wide">
          <Section title="API Key Status" icon={<Key size={15} style={{ color: 'var(--accent)' }} />}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              <span className={`bdg ${apiReady ? 'bdg-success' : 'bdg-danger'}`}>Anthropic {apiReady ? 'set' : 'missing'}</span>
              <span className="bdg bdg-neutral">{data.api_status.haiku_model}</span>
              <span className="bdg bdg-neutral">{data.api_status.sonnet_model}</span>
            </div>
          </Section>

          <Section title="Model/Hash Status" icon={<ShieldCheck size={15} style={{ color: 'var(--accent)' }} />}>
            <div style={{ display: 'grid', gap: 8 }}>
              <span className={`bdg ${modelReady ? 'bdg-success' : 'bdg-warning'}`}>{modelReady ? 'Healthy' : 'Needs attention'}</span>
              {data.model_health.artifacts.map(a => (
                <div key={a.name} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 12, color: 'var(--text-2)' }}>
                  <span>{a.name}</span>
                  <span>{!a.exists ? 'missing' : a.hash_ok === false ? 'hash mismatch' : 'present'}</span>
                </div>
              ))}
            </div>
          </Section>
        </div>

        <Section title="Scrape Run Dashboard" icon={<Activity size={15} style={{ color: 'var(--accent)' }} />}>
          <div className="admin-ops-table-wrap">
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ background: 'var(--surface-alt)' }}>
                  {['Profile', 'Status', 'Found', 'New', 'Failed', 'Finished'].map(h => (
                    <th key={h} style={{ padding: '8px 10px', textAlign: 'left', fontSize: 11, color: 'var(--text-3)', textTransform: 'uppercase' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>{data.scrape_runs.slice(0, 12).map(run => <RunRow key={run.id} run={run} />)}</tbody>
            </table>
          </div>
        </Section>

        <div className="admin-ops-grid">
          <Section title="Failed Scrapes" icon={<AlertTriangle size={15} style={{ color: 'var(--danger)' }} />}>
            <div style={{ display: 'grid', gap: 8 }}>
              {data.failed_runs.slice(0, 8).map(run => (
                <div key={run.id} style={{ padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8 }}>
                  <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{run.profile_name}</div>
                  <div style={{ fontSize: 12, color: 'var(--danger)', marginTop: 3 }}>{run.error_msg ?? `${run.jobs_failed} failed jobs`}</div>
                </div>
              ))}
              {data.failed_runs.length === 0 && <p style={{ fontSize: 13, color: 'var(--text-3)' }}>No failed scrape runs.</p>}
            </div>
          </Section>

          <Section title="Background Task Queue" icon={<ListChecks size={15} style={{ color: 'var(--accent)' }} />}>
            <div style={{ display: 'grid', gap: 8 }}>
              {data.tasks.slice(0, 8).map(task => <TaskRow key={task.id} task={task} />)}
              {data.tasks.length === 0 && <p style={{ fontSize: 13, color: 'var(--text-3)' }}>No background tasks in memory.</p>}
            </div>
          </Section>
        </div>

        <div className="admin-ops-grid">
          <Section title="Source Health Per Board" icon={<ServerCog size={15} style={{ color: 'var(--accent)' }} />}>
            <div style={{ display: 'grid', gap: 8 }}>
              {data.board_health.boards.map(board => (
                <div key={board.source_board} style={{ display: 'grid', gap: 4, padding: '9px 10px', border: '1px solid var(--border)', borderRadius: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{board.source_board}</span>
                    <span className={`bdg ${board.warnings.length ? 'bdg-warning' : 'bdg-success'}`}>{board.total} jobs</span>
                  </div>
                  <span style={{ fontSize: 12, color: 'var(--text-3)' }}>{Math.round(board.null_desc_pct * 100)}% missing descriptions · {board.last_scraped?.slice(0, 16) ?? 'never'}</span>
                </div>
              ))}
            </div>
          </Section>

          <Section title="Result Count Trend" icon={<BarChart3 size={15} style={{ color: 'var(--accent)' }} />}>
            <div style={{ display: 'grid', gap: 8 }}>
              {data.result_trends.map(trend => {
                const pct = Math.max(6, Math.round((trend.jobs_found / maxTrend) * 100))
                return (
                  <div key={trend.source}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: 'var(--text-2)', marginBottom: 3 }}>
                      <span>{trend.source}</span><span>{trend.jobs_found} found · {trend.jobs_failed} failed</span>
                    </div>
                    <div style={{ height: 8, borderRadius: 999, background: 'var(--surface-alt)', overflow: 'hidden' }}>
                      <div style={{ width: `${pct}%`, height: '100%', background: trend.jobs_failed ? 'var(--warning)' : 'var(--accent)' }} />
                    </div>
                  </div>
                )
              })}
            </div>
          </Section>
        </div>

        <div className="admin-ops-grid">
          <Section title="LLM Failures / Rate Limits" icon={<AlertTriangle size={15} style={{ color: 'var(--warning)' }} />}>
            <div style={{ display: 'grid', gap: 8 }}>
              {data.llm_failures.slice(0, 8).map(job => (
                <div key={job.id} style={{ padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8 }}>
                  <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{job.title ?? `Job #${job.id}`}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-3)' }}>{job.source_board ?? 'unknown'} · {job.scam_reason ?? job.scam_layer ?? 'scoring error'}</div>
                </div>
              ))}
              {data.llm_failures.length === 0 && <p style={{ fontSize: 13, color: 'var(--text-3)' }}>No persisted LLM/scoring failures.</p>}
            </div>
          </Section>

          <Section title="Error Logs" icon={<Database size={15} style={{ color: 'var(--accent)' }} />}>
            <div style={{ display: 'grid', gap: 8 }}>
              {data.error_events.slice(0, 8).map(event => (
                <div key={event.id} style={{ padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{event.event_type}</span>
                    <span style={{ fontSize: 11, color: 'var(--text-3)' }}>{event.created_at.slice(0, 16)}</span>
                  </div>
                  {event.summary && <div style={{ fontSize: 12, color: 'var(--text-3)', marginTop: 3 }}>{event.summary}</div>}
                </div>
              ))}
              {data.error_events.length === 0 && <p style={{ fontSize: 13, color: 'var(--text-3)' }}>No recent error audit events.</p>}
            </div>
          </Section>
        </div>
      </div>
    </div>
  )
}
