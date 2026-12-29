import { useEffect, useMemo, useRef, useState } from 'react'
import type { WheelEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { Bookmark, BookmarkMinus, CheckCircle, ChevronLeft, ChevronRight, Eye, EyeOff, HelpCircle, RefreshCw, Send, ShieldCheck } from 'lucide-react'
import { applicationsApi } from '../api/applications'
import { jobsApi, type JobSummary, type ListJobsParams } from '../api/jobs'
import { settingsApi } from '../api/settings'
import { JobFilters } from '../components/JobFilters'
import { JobDetailPanel } from '../components/JobDetail'
import { Empty, ErrorBanner, Spinner } from '../components/StateViews'
import { jobKeys, useJobQueueCounts, useJobs } from '../hooks/useJobs'

const PAGE_SIZE = 150
const VIRTUALIZE_THRESHOLD = 80
const ROW_HEIGHT_ESTIMATE = 132

function ScamBadge({ score, flag }: Readonly<{ score: number | null; flag: number | null }>) {
  if (flag) return <span className="bdg bdg-danger">Scam</span>
  if (score != null && score >= 0.4) return <span className="bdg bdg-warning">Borderline</span>
  return null
}

function SalaryText({ job }: Readonly<{ job: JobSummary }>) {
  if (job.salary_min == null && job.salary_max == null) return null
  const lo = job.salary_min == null ? '' : `$${Math.round(job.salary_min / 1000)}k`
  const hi = job.salary_max == null ? '' : `$${Math.round(job.salary_max / 1000)}k`
  const range = [lo, hi].filter(Boolean).join('–')
  return (
    <span style={{ fontSize: 12, color: 'var(--text-3)' }}>
      {range}{job.salary_interval ? `/${job.salary_interval[0]}` : ''}
    </span>
  )
}

interface RowProps {
  readonly job: JobSummary
  readonly selected: boolean
  readonly checked: boolean
  readonly onToggleChecked: () => void
  readonly onOpen: () => void
  readonly openButtonRef: (node: HTMLButtonElement | null) => void
  readonly onSave: () => void
  readonly onHide: () => void
  readonly onApply: () => void
  readonly feedback?: string
}

function JobRow({ job, selected, checked, onToggleChecked, onOpen, openButtonRef, onSave, onHide, onApply, feedback }: Readonly<RowProps>) {
  return (
    <div
      className={`job-row${selected ? ' job-row-selected' : ''}`}
      data-selected={selected || undefined}
    >
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 8, marginBottom: 5 }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8, minWidth: 0 }}>
          <input
            type="checkbox"
            checked={checked}
            onChange={onToggleChecked}
            aria-label={`Select ${job.title ?? 'job'}`}
            style={{ marginTop: 2, accentColor: 'var(--accent)' }}
          />
          <button
            ref={openButtonRef}
            className="job-row-open"
            type="button"
            onClick={onOpen}
            aria-label={`Open details for ${job.title ?? 'job'}${job.company ? ` at ${job.company}` : ''}`}
            aria-expanded={selected}
          >
            {job.title ?? '—'}
          </button>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
          {job.is_bookmarked ? <Bookmark size={13} style={{ color: 'var(--accent)', fill: 'var(--accent)' }} /> : null}
          {job.applied ? <CheckCircle size={13} style={{ color: 'var(--success)' }} /> : null}
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 5, marginBottom: 6, flexWrap: 'wrap' }}>
        <ScamBadge score={job.scam_score} flag={job.scam_flag} />
        {job.relevance_flag === 1 && <span className="bdg bdg-accent">Relevant</span>}
        {job.viewed_at && <span className="bdg bdg-neutral">Viewed</span>}
        {job.is_remote ? <span className="bdg bdg-accent">Remote</span> : null}
      </div>

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ fontSize: 12, color: 'var(--text-2)', display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <span style={{ fontWeight: 500 }}>{job.company ?? 'Unknown'}</span>
          {(job.location ?? job.city) && (
            <><span style={{ color: 'var(--border)' }}>·</span><span>{job.location ?? job.city}</span></>
          )}
          <SalaryText job={job} />
        </div>
        <div style={{ fontSize: 11, color: 'var(--text-3)', flexShrink: 0 }}>
          {job.scraped_at ? job.scraped_at.slice(0, 10) : ''}
        </div>
      </div>

      <div style={{ marginTop: 6 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <span className="bdg bdg-neutral">{job.source_board}</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
            {feedback && <span style={{ fontSize: 11, color: feedback === 'Failed' ? 'var(--danger)' : 'var(--success)', fontWeight: 700 }}>{feedback}</span>}
            <button className="btn btn-sm btn-outline" type="button" onClick={onSave} aria-label={job.is_bookmarked ? 'Unsave job' : 'Save job'}>
              {job.is_bookmarked ? <BookmarkMinus size={12} /> : <Bookmark size={12} />}
            </button>
            <button className="btn btn-sm btn-outline" type="button" onClick={onApply} disabled={!!job.applied} aria-label="Mark applied">
              <Send size={12} />
            </button>
            <button className="btn btn-sm btn-ghost" type="button" onClick={onHide} aria-label="Hide job">
              <EyeOff size={12} />
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

export function JobFeed() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [filters, setFilters] = useState<ListJobsParams>({
    limit: PAGE_SIZE,
    offset: 0,
  })
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [checkedIds, setCheckedIds] = useState<Set<number>>(new Set())
  const [toast, setToast] = useState<{ kind: 'success' | 'error'; message: string } | null>(null)
  const [rowFeedback, setRowFeedback] = useState<Record<number, string>>({})
  const [helpOpen, setHelpOpen] = useState(false)
  const [scrollTop, setScrollTop] = useState(0)
  const [listHeight, setListHeight] = useState(700)
  const listRef = useRef<HTMLDivElement | null>(null)
  const pageRef = useRef<HTMLDivElement | null>(null)
  const openButtonsRef = useRef(new Map<number, HTMLButtonElement>())
  const restoreFocusIdRef = useRef<number | null>(null)
  const helpTriggerRef = useRef<HTMLButtonElement | null>(null)
  const helpDialogRef = useRef<HTMLDivElement | null>(null)

  const { data, isLoading, error, refetch } = useJobs(filters)

  const queueFilters = useMemo(() => ({ ...filters, review_queue: undefined, limit: undefined, offset: undefined }), [filters])
  const queueCountsQ = useJobQueueCounts(queueFilters)

  const items = useMemo(() => data?.items ?? [], [data?.items])
  const itemIds = useMemo(() => items.map(j => j.id), [items])
  const total = data?.total ?? 0
  const offset = filters.offset ?? 0
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1
  const refreshJobs = useMutation({
    mutationFn: async () => {
      let task = await settingsApi.scrapeActiveProfiles()
      qc.invalidateQueries({ queryKey: ['settings-tasks'] })
      while (task.status === 'queued' || task.status === 'running') {
        await new Promise(resolve => window.setTimeout(resolve, 2000))
        task = await settingsApi.task(task.id)
      }
      return task
    },
    onMutate: () => setToast({ kind: 'success', message: 'Job refresh started.' }),
    onSuccess: task => {
      if (task.status !== 'succeeded') {
        setToast({ kind: 'error', message: task.error ?? task.message ?? 'Job refresh failed.' })
        qc.invalidateQueries({ queryKey: ['settings-tasks'] })
        return
      }
      const result = (task.result ?? {}) as { jobs_new?: number; profiles_run?: number; profiles_failed?: number }
      const newJobs = result.jobs_new ?? 0
      const profileText = result.profiles_run == null ? '' : ` across ${result.profiles_run} profile${result.profiles_run === 1 ? '' : 's'}`
      const failureText = result.profiles_failed ? `; ${result.profiles_failed} profile${result.profiles_failed === 1 ? '' : 's'} failed` : ''
      setToast({ kind: result.profiles_failed ? 'error' : 'success', message: `Refresh complete: ${newJobs} new job${newJobs === 1 ? '' : 's'}${profileText}${failureText}.` })
      setFilters(current => ({ ...current, offset: 0 }))
      setSelectedId(null)
      setCheckedIds(new Set())
      qc.invalidateQueries({ queryKey: jobKeys.all })
      qc.invalidateQueries({ queryKey: jobKeys.stats })
      qc.invalidateQueries({ queryKey: ['settings-tasks'] })
    },
    onError: err => setToast({ kind: 'error', message: (err as Error).message }),
  })
  const refreshInProgress = refreshJobs.isPending

  const bulk = useMutation({
    mutationFn: ({ action, ids }: { action: 'save' | 'unsave' | 'hide' | 'mark_viewed' | 'score' | 'apply'; ids: number[] }) =>
      jobsApi.bulk(ids, action),
    onSuccess: (result, vars) => {
      setToast({ kind: result.failed.length ? 'error' : 'success', message: `${vars.action.replace('_', ' ')} updated ${result.updated} job${result.updated === 1 ? '' : 's'}.` })
      setCheckedIds(new Set())
      qc.invalidateQueries({ queryKey: jobKeys.all })
    },
    onError: (err) => setToast({ kind: 'error', message: (err as Error).message }),
  })

  const rowAction = useMutation({
    mutationFn: async ({ job, action }: { job: JobSummary; action: 'save' | 'hide' | 'apply' }) => {
      if (action === 'hide') return jobsApi.hide(job.id)
      if (action === 'apply') {
        await applicationsApi.apply(job.id)
        return { ok: true }
      }
      return job.is_bookmarked ? jobsApi.unsave(job.id) : jobsApi.save(job.id)
    },
    onMutate: ({ job, action }) => {
      setRowFeedback(prev => ({ ...prev, [job.id]: action === 'apply' ? 'Applying...' : action === 'hide' ? 'Hiding...' : 'Saving...' }))
    },
    onSuccess: (_, { job, action }) => {
      setRowFeedback(prev => ({ ...prev, [job.id]: action === 'apply' ? 'Applied' : action === 'hide' ? 'Hidden' : job.is_bookmarked ? 'Unsaved' : 'Saved' }))
      qc.invalidateQueries({ queryKey: jobKeys.all })
      window.setTimeout(() => setRowFeedback(prev => {
        const next = { ...prev }
        delete next[job.id]
        return next
      }), 1800)
    },
    onError: (_, { job }) => {
      setRowFeedback(prev => ({ ...prev, [job.id]: 'Failed' }))
    },
  })

  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(null), 3200)
    return () => window.clearTimeout(timer)
  }, [toast])

  useEffect(() => {
    const node = listRef.current
    if (!node) return
    const updateHeight = () => setListHeight(node.clientHeight || 700)
    updateHeight()
    const observer = new ResizeObserver(updateHeight)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (!items.length) return
      const active = document.activeElement as HTMLElement | null
      if (active && active !== document.body && !pageRef.current?.contains(active)) return
      if (e.key !== 'Escape' && active?.closest('button, a, input, select, textarea, [contenteditable="true"], [role="button"], [role="link"]')) return
      const listScoped = active === document.body || (!!active && !!listRef.current?.contains(active))
      if (e.key !== 'Escape' && !listScoped) return
      const currentIndex = selectedId == null ? -1 : items.findIndex(j => j.id === selectedId)
      if (e.key === 'ArrowDown') {
        e.preventDefault()
        setSelectedId(items[Math.min(items.length - 1, currentIndex + 1)]?.id ?? items[0].id)
      } else if (e.key === 'ArrowUp') {
        e.preventDefault()
        setSelectedId(items[Math.max(0, currentIndex - 1)]?.id ?? items[0].id)
      } else if (e.key === ' ' && selectedId != null) {
        e.preventDefault()
        setCheckedIds(prev => {
          const next = new Set(prev)
          if (next.has(selectedId)) next.delete(selectedId)
          else next.add(selectedId)
          return next
        })
      } else if (e.key === 'Escape') {
        setSelectedId(null)
        setCheckedIds(new Set())
        setHelpOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [items, selectedId])

  useEffect(() => {
    if (selectedId == null || !window.matchMedia('(max-width: 860px)').matches) return
    const frame = window.requestAnimationFrame(() => {
      document.querySelector<HTMLElement>('.job-detail-wrap')?.focus()
    })
    return () => window.cancelAnimationFrame(frame)
  }, [selectedId])

  useEffect(() => {
    if (!helpOpen) return
    const dialog = helpDialogRef.current
    const closeButton = dialog?.querySelector<HTMLElement>('[aria-label="Close keyboard shortcuts"]')
    closeButton?.focus()

    function handleDialogKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        setHelpOpen(false)
        window.requestAnimationFrame(() => helpTriggerRef.current?.focus())
        return
      }
      if (e.key !== 'Tab' || !dialog) return
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>('button:not(:disabled), [href], [tabindex]:not([tabindex="-1"])'))
      if (!focusable.length) return
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', handleDialogKeyDown)
    return () => document.removeEventListener('keydown', handleDialogKeyDown)
  }, [helpOpen])

  function closeHelp() {
    setHelpOpen(false)
    window.requestAnimationFrame(() => helpTriggerRef.current?.focus())
  }

  function closeDetail() {
    const restoreId = selectedId ?? restoreFocusIdRef.current
    setSelectedId(null)
    window.requestAnimationFrame(() => openButtonsRef.current.get(restoreId ?? -1)?.focus())
  }

  function goToPage(page: number) {
    setFilters(f => ({ ...f, offset: (page - 1) * PAGE_SIZE }))
    setSelectedId(null)
    setCheckedIds(new Set())
  }

  function handleFiltersChange(next: ListJobsParams) {
    setFilters({ ...next, limit: PAGE_SIZE, offset: 0 })
    setSelectedId(null)
    setCheckedIds(new Set())
  }

  function toggleAll(checked: boolean) {
    setCheckedIds(checked ? new Set(itemIds) : new Set())
  }

  function runBulk(action: 'save' | 'unsave' | 'hide' | 'mark_viewed' | 'score' | 'apply') {
    const ids = Array.from(checkedIds)
    if (!ids.length) {
      setToast({ kind: 'error', message: 'Select at least one job first.' })
      return
    }
    bulk.mutate({ action, ids })
  }

  function handlePageWheel(e: WheelEvent<HTMLDivElement>) {
    const target = e.target as HTMLElement
    const directScroll = target.closest('.job-list-scroll, .detail-panel-body')
    if (directScroll) return

    const filtersEl = target.closest('.filters-bar') as HTMLElement | null
    if (filtersEl && filtersEl.scrollHeight > filtersEl.clientHeight) {
      const movingDown = e.deltaY > 0
      const canScrollDown = filtersEl.scrollTop + filtersEl.clientHeight < filtersEl.scrollHeight
      const canScrollUp = filtersEl.scrollTop > 0
      if ((movingDown && canScrollDown) || (!movingDown && canScrollUp)) return
    }

    const fallback = selectedId == null
      ? listRef.current
      : document.querySelector<HTMLElement>('.detail-panel-body')
    if (!fallback) return
    fallback.scrollBy({ top: e.deltaY, behavior: 'auto' })
  }

  const useVirtualRows = items.length > VIRTUALIZE_THRESHOLD
  const visibleRange = useMemo(() => {
    if (!useVirtualRows) return { start: 0, end: items.length, before: 0, after: 0 }
    const start = Math.max(0, Math.floor(scrollTop / ROW_HEIGHT_ESTIMATE) - 4)
    const visibleCount = Math.ceil(listHeight / ROW_HEIGHT_ESTIMATE) + 8
    const end = Math.min(items.length, start + visibleCount)
    return {
      start,
      end,
      before: start * ROW_HEIGHT_ESTIMATE,
      after: Math.max(0, (items.length - end) * ROW_HEIGHT_ESTIMATE),
    }
  }, [items.length, listHeight, scrollTop, useVirtualRows])
  const visibleItems = items.slice(visibleRange.start, visibleRange.end)

  return (
    <div ref={pageRef} className="job-feed-page" onWheel={handlePageWheel}>
      {/* Header */}
      <div className="page-header">
        <div>
          <h1 className="page-title">Job Feed</h1>
          <p className="page-subtitle">{total} {total === 1 ? 'listing' : 'listings'}</p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <button ref={helpTriggerRef} className="btn btn-sm btn-outline" onClick={() => setHelpOpen(true)} type="button">
            <HelpCircle size={13} /> Help
          </button>
          <button className="btn btn-sm btn-outline" onClick={() => refreshJobs.mutate()} disabled={isLoading || refreshInProgress}>
            <RefreshCw size={13} style={{ animation: refreshInProgress ? 'spin 0.9s linear infinite' : undefined }} /> {refreshInProgress ? 'Refreshing…' : 'Refresh jobs'}
          </button>
        </div>
      </div>

      <JobFilters filters={filters} onChange={handleFiltersChange} queueCounts={queueCountsQ.data} />
      {toast && (
        <div className={`toast toast-${toast.kind}`} role="status">
          {toast.message}
        </div>
      )}

      {/* Two-pane */}
      <div className={`job-feed-layout${selectedId == null ? '' : ' job-feed-layout-detail-open'}`}>
        {/* List pane */}
        <div className="job-list-pane">
          <div className="bulk-bar">
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--text-2)' }}>
              <input
                type="checkbox"
                checked={items.length > 0 && itemIds.every(id => checkedIds.has(id))}
                onChange={e => toggleAll(e.target.checked)}
                style={{ accentColor: 'var(--accent)' }}
              />
              {checkedIds.size} selected
            </label>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              <button className="btn btn-sm btn-outline" disabled={bulk.isPending} onClick={() => runBulk('save')}><Bookmark size={12} /> Save</button>
              <button className="btn btn-sm btn-outline" disabled={bulk.isPending} onClick={() => runBulk('unsave')}><BookmarkMinus size={12} /> Unsave</button>
              <button className="btn btn-sm btn-outline" disabled={bulk.isPending} onClick={() => runBulk('apply')}><Send size={12} /> Apply</button>
              <button className="btn btn-sm btn-outline" disabled={bulk.isPending} onClick={() => runBulk('mark_viewed')}><Eye size={12} /> Viewed</button>
              <button className="btn btn-sm btn-outline" disabled={bulk.isPending} onClick={() => runBulk('score')}><ShieldCheck size={12} /> Score</button>
              <button className="btn btn-sm btn-ghost" disabled={bulk.isPending} onClick={() => runBulk('hide')}><EyeOff size={12} /> Hide</button>
            </div>
          </div>
          <div
            ref={listRef}
            className="job-list-scroll"
            tabIndex={0}
            aria-label="Job listings"
            onScroll={e => setScrollTop(e.currentTarget.scrollTop)}
          >
            {isLoading && <Spinner />}
            {error && <div style={{ padding: 16 }}><ErrorBanner message={error.message} /></div>}
            {!isLoading && !error && items.length === 0 && (
              <Empty
                message={data?.total === 0 ? 'No jobs yet.' : 'No jobs match the current filters.'}
                detail={data?.total === 0 ? 'Create a search profile and run a scrape from Settings to fill the feed.' : 'Clear filters or switch queues to widen the result set.'}
                action={<button className="btn btn-sm btn-primary" onClick={() => navigate(data?.total === 0 ? '/settings' : '/jobs')}>{data?.total === 0 ? 'Open Settings' : 'Review filters'}</button>}
              />
            )}
            {useVirtualRows && <div style={{ height: visibleRange.before }} aria-hidden="true" />}
            {visibleItems.map(job => (
              <JobRow
                key={job.id}
                job={job}
                selected={job.id === selectedId}
                checked={checkedIds.has(job.id)}
                onToggleChecked={() => {
                  setCheckedIds(prev => {
                    const next = new Set(prev)
                    if (next.has(job.id)) next.delete(job.id)
                    else next.add(job.id)
                    return next
                  })
                }}
                openButtonRef={node => {
                  if (node) openButtonsRef.current.set(job.id, node)
                  else openButtonsRef.current.delete(job.id)
                }}
                onOpen={() => {
                  const nextId = job.id === selectedId ? null : job.id
                  restoreFocusIdRef.current = job.id
                  setSelectedId(nextId)
                  if (nextId != null && !job.viewed_at) jobsApi.view(job.id).then(() => refetch()).catch(() => undefined)
                }}
                onSave={() => rowAction.mutate({ job, action: 'save' })}
                onHide={() => rowAction.mutate({ job, action: 'hide' })}
                onApply={() => rowAction.mutate({ job, action: 'apply' })}
                feedback={rowFeedback[job.id]}
              />
            ))}
            {useVirtualRows && <div style={{ height: visibleRange.after }} aria-hidden="true" />}
          </div>

          {/* Pagination */}
          {totalPages > 1 && (
            <div style={{ borderTop: '1px solid var(--border)', padding: '8px 12px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexShrink: 0 }}>
              <button
                className="btn btn-sm btn-outline"
                aria-label="Previous page"
                onClick={() => goToPage(currentPage - 1)}
                disabled={currentPage <= 1 || isLoading}
              >
                <ChevronLeft size={13} />
              </button>
              <span style={{ fontSize: 12, color: 'var(--text-2)' }}>
                {currentPage} / {totalPages}
              </span>
              <button
                className="btn btn-sm btn-outline"
                aria-label="Next page"
                onClick={() => goToPage(currentPage + 1)}
                disabled={currentPage >= totalPages || isLoading}
              >
                <ChevronRight size={13} />
              </button>
            </div>
          )}
        </div>

        {/* Detail pane */}
        {selectedId == null ? (
          <div className="job-empty-pane">
            <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25">
              <rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/>
            </svg>
            <span style={{ fontSize: 14 }}>Select a job to view details</span>
          </div>
        ) : (
          <div className="job-detail-wrap" tabIndex={-1} aria-label="Job details">
            <JobDetailPanel jobId={selectedId} onClose={closeDetail} />
          </div>
        )}
      </div>

      {helpOpen && (
        <div className="modal-overlay" role="presentation" onClick={closeHelp}>
          <div
            ref={helpDialogRef}
            className="modal-box"
            role="dialog"
            aria-modal="true"
            aria-labelledby="job-feed-help-title"
            style={{ width: 'min(460px, calc(100vw - 24px))' }}
            onClick={e => e.stopPropagation()}
          >
            <div className="modal-header">
              <h2 className="modal-title" id="job-feed-help-title">Keyboard Shortcuts</h2>
              <button className="icon-btn" onClick={closeHelp} aria-label="Close keyboard shortcuts" type="button">x</button>
            </div>
            <div className="modal-body" style={{ padding: 18, display: 'grid', gap: 10 }}>
              {[
                ['Arrow Down', 'Move to next listing'],
                ['Arrow Up', 'Move to previous listing'],
                ['Space', 'Select or clear the focused listing'],
                ['Enter', 'Activate the focused Open details button'],
                ['Escape', 'Clear selection and close detail'],
              ].map(([key, label]) => (
                <div key={key} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
                  <kbd style={{ border: '1px solid var(--border)', borderRadius: 6, padding: '3px 7px', background: 'var(--surface-alt)', color: 'var(--text)', fontSize: 12 }}>{key}</kbd>
                  <span style={{ color: 'var(--text-2)', fontSize: 13 }}>{label}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
