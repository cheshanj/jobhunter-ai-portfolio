import { useQuery } from '@tanstack/react-query'
import {
  AlertTriangle,
  Bookmark,
  Briefcase,
  CalendarClock,
  CheckCircle2,
  Clock,
  Sparkles,
  TrendingUp,
} from 'lucide-react'
import { useNavigate } from 'react-router'
import { applicationsApi, type ApplicationRecord } from '../api/applications'
import { resumeApi } from '../api/resume'
import { scamApi } from '../api/scam'
import { settingsApi } from '../api/settings'
import { ErrorBanner, Spinner } from '../components/StateViews'
import { useJobStats } from '../hooks/useJobs'
import { useActiveResume } from '../hooks/useResume'

// ── Helpers ───────────────────────────────────────────────────────────────────

function relativeTime(iso: string | null): string {
  if (!iso) return '—'
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60_000)
  if (mins < 2) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  return `${Math.floor(hrs / 24)}d ago`
}

function isOverdue(dateStr: string | null): boolean {
  if (!dateStr) return false
  return new Date(dateStr) <= new Date()
}

// ── Stat card ─────────────────────────────────────────────────────────────────

interface StatCardProps {
  label: string
  value: number | string
  sub?: string
  color?: string
  icon: React.ReactNode
  onClick?: () => void
}

function StatCard({ label, value, sub, color = 'var(--accent)', icon, onClick }: StatCardProps) {
  return (
    <button
      className="settings-card"
      onClick={onClick}
      style={{
        display: 'flex', alignItems: 'center', gap: 16, cursor: onClick ? 'pointer' : 'default',
        transition: 'box-shadow 0.15s, transform 0.15s', textAlign: 'left', width: '100%',
        border: '1px solid var(--border)',
      }}
      onMouseEnter={e => { if (onClick) { (e.currentTarget as HTMLElement).style.boxShadow = 'var(--shadow-md)'; (e.currentTarget as HTMLElement).style.transform = 'translateY(-1px)' } }}
      onMouseLeave={e => { (e.currentTarget as HTMLElement).style.boxShadow = 'var(--shadow-sm)'; (e.currentTarget as HTMLElement).style.transform = 'none' }}
    >
      <div style={{
        width: 44, height: 44, borderRadius: 12, flexShrink: 0,
        background: `color-mix(in oklch, ${color} 14%, transparent)`,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        color,
      }}>
        {icon}
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 4 }}>{label}</div>
        <div style={{ fontSize: 26, fontWeight: 800, color: 'var(--text)', lineHeight: 1, letterSpacing: '-0.03em' }}>{value}</div>
        {sub && <div style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 3 }}>{sub}</div>}
      </div>
    </button>
  )
}

// ── Pipeline strip ────────────────────────────────────────────────────────────

const STATUS_ORDER = ['applied', 'interviewing', 'offered', 'rejected', 'withdrawn']
const STATUS_COLORS: Record<string, string> = {
  applied:     'var(--accent)',
  interviewing:'var(--warning)',
  offered:     'var(--success)',
  rejected:    'var(--danger)',
  withdrawn:   'var(--text-3)',
}

function PipelineStrip({ apps }: { apps: ApplicationRecord[] }) {
  const navigate = useNavigate()
  const counts = STATUS_ORDER.reduce<Record<string, number>>((acc, s) => {
    acc[s] = apps.filter(a => a.status === s).length
    return acc
  }, {})
  const total = apps.length

  if (total === 0) {
    return (
      <div style={{ padding: '20px 0', textAlign: 'center', color: 'var(--text-3)', fontSize: 13 }}>
        No applications yet.{' '}
        <button
          onClick={() => navigate('/jobs')}
          style={{ color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer', fontWeight: 600, fontSize: 13 }}
        >
          Browse jobs →
        </button>
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
      {STATUS_ORDER.map(s => {
        const n = counts[s] ?? 0
        const pct = total > 0 ? Math.round((n / total) * 100) : 0
        return (
          <button
            key={s}
            onClick={() => navigate('/tracker')}
            style={{
              flex: '1 1 80px', padding: '12px 14px', borderRadius: 12,
              background: 'var(--surface-alt)', border: '1px solid var(--border)',
              cursor: 'pointer', textAlign: 'left', transition: 'all 0.15s',
            }}
            onMouseEnter={e => { (e.currentTarget as HTMLElement).style.background = 'var(--border)' }}
            onMouseLeave={e => { (e.currentTarget as HTMLElement).style.background = 'var(--surface-alt)' }}
          >
            <div style={{ fontSize: 20, fontWeight: 800, color: STATUS_COLORS[s], lineHeight: 1, letterSpacing: '-0.02em' }}>{n}</div>
            <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'capitalize', marginTop: 4 }}>{s}</div>
            <div style={{ height: 3, borderRadius: 99, background: 'var(--border)', marginTop: 8, overflow: 'hidden' }}>
              <div style={{ height: '100%', width: `${pct}%`, background: STATUS_COLORS[s], borderRadius: 99, transition: 'width 0.4s' }} />
            </div>
          </button>
        )
      })}
    </div>
  )
}

// ── Follow-ups list ───────────────────────────────────────────────────────────

function FollowUpRow({ app }: { app: ApplicationRecord }) {
  const navigate = useNavigate()
  const overdue = isOverdue(app.follow_up_at)
  return (
    <button
      onClick={() => navigate('/tracker')}
      style={{
        display: 'flex', alignItems: 'center', gap: 12, padding: '10px 0',
        background: 'none', border: 'none', borderBottom: '1px solid var(--border)',
        cursor: 'pointer', width: '100%', textAlign: 'left',
      }}
    >
      <div style={{
        width: 32, height: 32, borderRadius: 8, flexShrink: 0,
        background: overdue ? 'var(--danger-subtle)' : 'var(--warning-subtle)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        color: overdue ? 'var(--danger)' : 'var(--warning)',
      }}>
        <CalendarClock size={14} />
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {app.title ?? 'Untitled'} {app.company ? `@ ${app.company}` : ''}
        </div>
        <div style={{ fontSize: 11, color: overdue ? 'var(--danger)' : 'var(--warning)', marginTop: 2, fontWeight: 500 }}>
          {overdue ? '⏰ Overdue' : '📅 Due'} · {app.follow_up_at?.slice(0, 10) ?? '—'}
        </div>
      </div>
      <span className={`bdg ${overdue ? 'bdg-danger' : 'bdg-warning'}`}>{app.status}</span>
    </button>
  )
}

// ── Board breakdown ───────────────────────────────────────────────────────────

function BoardBar({ board, count, total }: { board: string; count: number; total: number }) {
  const pct = total > 0 ? (count / total) * 100 : 0
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '5px 0' }}>
      <div style={{ width: 72, fontSize: 12, color: 'var(--text-2)', fontWeight: 500, flexShrink: 0, textTransform: 'capitalize' }}>{board}</div>
      <div style={{ flex: 1, height: 6, borderRadius: 99, background: 'var(--surface-alt)', overflow: 'hidden' }}>
        <div style={{ height: '100%', width: `${pct}%`, background: 'var(--accent)', borderRadius: 99, transition: 'width 0.4s' }} />
      </div>
      <div style={{ width: 36, fontSize: 12, fontWeight: 700, color: 'var(--text)', textAlign: 'right', flexShrink: 0 }}>{count}</div>
    </div>
  )
}

function FirstRunChecklist({
  hasResume,
  hasProfile,
  hasSearchProfile,
  hasScrape,
  hasReviewed,
}: {
  hasResume: boolean
  hasProfile: boolean
  hasSearchProfile: boolean
  hasScrape: boolean
  hasReviewed: boolean
}) {
  const navigate = useNavigate()
  const items = [
    { label: 'Import resume', done: hasResume, to: '/profile' },
    { label: 'Create profile', done: hasProfile, to: '/profile' },
    { label: 'Create search profile', done: hasSearchProfile, to: '/settings?newSearchProfile=1#search-profiles' },
    { label: 'Run scrape', done: hasScrape, to: '/settings#search-profiles' },
    { label: 'Review jobs', done: hasReviewed, to: '/jobs' },
  ]
  const complete = items.filter(i => i.done).length
  if (complete === items.length) return null
  return (
    <div className="settings-card" style={{ padding: 20 }}>
      <div className="settings-card-header" style={{ marginBottom: 14 }}>
        <div>
          <span className="settings-card-title">First-run checklist</span>
          <p style={{ fontSize: 12, color: 'var(--text-3)', marginTop: 2 }}>Set up the loop from resume to reviewed jobs.</p>
        </div>
        <span className="bdg bdg-accent">{complete}/{items.length}</span>
      </div>
      <div style={{ display: 'grid', gap: 8 }}>
        {items.map(item => (
          <button
            key={item.label}
            className="btn btn-sm btn-outline"
            onClick={() => navigate(item.to)}
            style={{ justifyContent: 'space-between', minHeight: 38 }}
          >
            <span>{item.label}</span>
            <span className={`bdg ${item.done ? 'bdg-success' : 'bdg-neutral'}`}>{item.done ? 'Done' : 'Next'}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────

export function Dashboard() {
  const navigate = useNavigate()

  const jobStats = useJobStats()
  const scamStats = useQuery({ queryKey: ['scam-stats'], queryFn: scamApi.stats })
  const pipeline = useQuery({ queryKey: ['applications'], queryFn: applicationsApi.pipeline })
  const followUps = useQuery({ queryKey: ['follow-ups'], queryFn: applicationsApi.followUps })
  const activeResume = useActiveResume()
  const profileValidation = useQuery({ queryKey: ['profile-validation'], queryFn: resumeApi.validateProfile, retry: false })
  const searchProfiles = useQuery({
    queryKey: ['settings-profiles'],
    queryFn: () => settingsApi.profiles().catch(() => []),
    retry: false,
  })

  const loading = jobStats.isLoading || scamStats.isLoading || pipeline.isLoading
  const err = jobStats.error || scamStats.error || pipeline.error

  if (loading) return <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}><Spinner /></div>
  if (err) return <div style={{ padding: 24 }}><ErrorBanner message={(err as Error).message} /></div>

  const js = jobStats.data!
  const ss = scamStats.data!
  const apps = pipeline.data ?? []
  const due = followUps.data ?? []
  const totalBoard = js.boards.reduce((s, b) => s + b.n, 0)

  return (
    <div className="scroll-page page-fade">
      {/* Header */}
      <div className="page-header">
        <div>
          <h1 className="page-title">Dashboard</h1>
          <p className="page-subtitle">
            {js.latest_scrape ? `Last scrape ${relativeTime(js.latest_scrape)}` : 'No scrapes yet'}
            {' · '}{js.total_runs} run{js.total_runs !== 1 ? 's' : ''}
          </p>
        </div>
        <button
          className="btn btn-primary btn-sm"
          onClick={() => navigate('/jobs')}
          style={{ flexShrink: 0 }}
        >
          <Sparkles size={13} />
          Browse Jobs
        </button>
      </div>

      <div className="page-content page-content-dashboard">

        <FirstRunChecklist
          hasResume={Boolean(activeResume.data)}
          hasProfile={Boolean(profileValidation.data?.complete)}
          hasSearchProfile={Boolean(searchProfiles.data?.length)}
          hasScrape={js.total_runs > 0}
          hasReviewed={js.saved_jobs > 0 || apps.length > 0}
        />

        {/* Stat cards row */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
          <StatCard
            label="New today"
            value={js.new_jobs_today}
            sub={`${js.total_jobs.toLocaleString()} total`}
            color="var(--accent)"
            icon={<TrendingUp size={20} />}
            onClick={() => navigate('/jobs')}
          />
          <StatCard
            label="Saved jobs"
            value={js.saved_jobs}
            sub="bookmarked"
            color="oklch(0.55 0.20 250)"
            icon={<Bookmark size={20} />}
            onClick={() => navigate('/jobs')}
          />
          <StatCard
            label="Scams blocked"
            value={ss.flagged}
            sub={`${ss.scored} scored · ${ss.total} total`}
            color="var(--danger)"
            icon={<AlertTriangle size={20} />}
            onClick={() => navigate('/scam')}
          />
          <StatCard
            label="Applications"
            value={apps.length}
            sub={`${apps.filter(a => a.status === 'interviewing').length} interviewing`}
            color="var(--success)"
            icon={<CheckCircle2 size={20} />}
            onClick={() => navigate('/tracker')}
          />
          {due.length > 0 && (
            <StatCard
              label="Follow-ups due"
              value={due.length}
              sub="need attention"
              color="var(--warning)"
              icon={<CalendarClock size={20} />}
              onClick={() => navigate('/tracker')}
            />
          )}
        </div>

        {/* Pipeline + Follow-ups */}
        <div style={{ display: 'grid', gridTemplateColumns: due.length > 0 ? '1fr 320px' : '1fr', gap: 16 }}>
          {/* Pipeline */}
          <div className="settings-card" style={{ padding: 20 }}>
            <div className="settings-card-header" style={{ marginBottom: 16 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Briefcase size={15} style={{ color: 'var(--accent)' }} />
                <span className="settings-card-title">Application Pipeline</span>
              </div>
              {apps.length > 0 && (
                <span className="bdg bdg-neutral">{apps.length} total</span>
              )}
            </div>
            <PipelineStrip apps={apps} />
          </div>

          {/* Follow-ups */}
          {due.length > 0 && (
            <div className="settings-card" style={{ padding: 20 }}>
              <div className="settings-card-header" style={{ marginBottom: 4 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <Clock size={15} style={{ color: 'var(--warning)' }} />
                  <span className="settings-card-title">Follow-ups Due</span>
                </div>
                <span className="bdg bdg-warning">{due.length}</span>
              </div>
              <div>
                {due.slice(0, 6).map(a => <FollowUpRow key={a.job_id} app={a} />)}
                {due.length > 6 && (
                  <button
                    onClick={() => navigate('/tracker')}
                    style={{ padding: '10px 0', fontSize: 12, color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer', fontWeight: 600 }}
                  >
                    +{due.length - 6} more →
                  </button>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Board breakdown */}
        {js.boards.length > 0 && (
          <div className="settings-card" style={{ padding: 20 }}>
            <div className="settings-card-header" style={{ marginBottom: 16 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <TrendingUp size={15} style={{ color: 'var(--accent)' }} />
                <span className="settings-card-title">Jobs by Board</span>
              </div>
              <span className="bdg bdg-neutral">{js.boards.length} boards</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              {js.boards.map(b => (
                <BoardBar key={b.source_board} board={b.source_board} count={b.n} total={totalBoard} />
              ))}
            </div>
          </div>
        )}

      </div>
    </div>
  )
}
