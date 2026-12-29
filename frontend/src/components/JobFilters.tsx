import { useEffect, useRef, useState } from 'react'
import { Bookmark, BriefcaseBusiness, CircleDollarSign, LocateFixed, MapPin, Pencil, RotateCcw, Save, Search, Trash2, X } from 'lucide-react'
import type { ListJobsParams } from '../api/jobs'

type JobFilterState = ListJobsParams

interface Props {
  filters: JobFilterState
  onChange: (f: JobFilterState) => void
  queueCounts?: Record<'new' | 'good_fit' | 'needs_scam_review' | 'ready_to_apply', number>
}

const BOARDS = ['indeed', 'linkedin', 'glassdoor', 'ziprecruiter', 'google', 'craigslist', 'jobbank', 'workbc']
const PROVINCES = ['BC', 'AB', 'ON', 'QC', 'MB', 'SK', 'NS', 'NB', 'NL', 'PE', 'NT', 'NU', 'YT']
const RADIUS_OPTIONS = [5, 10, 25, 50, 100, 250, 500]
const SAVED_VIEWS_KEY = 'jobhunter.jobFeed.savedViews'

type SavedView = {
  name: string
  filters: JobFilterState
}

type ViewDialog = {
  mode: 'save' | 'rename' | 'delete'
  name: string
  error: string | null
}

type ToggleFilter = {
  key: string
  label: string
  checked: boolean
  onChange: (value: boolean) => void
}

function loadSavedViews(): SavedView[] {
  try {
    return JSON.parse(window.localStorage.getItem(SAVED_VIEWS_KEY) ?? '[]')
  } catch {
    return []
  }
}

export function JobFilters({ filters, onChange, queueCounts }: Props) {
  const [savedViews, setSavedViews] = useState<SavedView[]>(loadSavedViews)
  const [selectedView, setSelectedView] = useState('')
  const [viewDialog, setViewDialog] = useState<ViewDialog | null>(null)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [locationStatus, setLocationStatus] = useState<'idle' | 'locating' | 'ready' | 'error' | 'unsupported'>('idle')
  const dialogRef = useRef<HTMLDivElement>(null)
  const dialogTriggerRef = useRef<HTMLElement | null>(null)
  const dialogMode = viewDialog?.mode

  useEffect(() => {
    if (!dialogMode) return
    const dialog = dialogRef.current
    const focusable = () => Array.from(dialog?.querySelectorAll<HTMLElement>(
      'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href]',
    ) ?? [])
    focusable()[0]?.focus()
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        setViewDialog(null)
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
      dialogTriggerRef.current?.focus()
    }
  }, [dialogMode])

  function openViewDialog(dialog: ViewDialog) {
    dialogTriggerRef.current = document.activeElement as HTMLElement | null
    setViewDialog(dialog)
  }

  function set(patch: Partial<JobFilterState>) {
    onChange({ ...filters, ...patch })
  }

  function clearFilters() {
    onChange({ limit: filters.limit, offset: 0 })
    setSelectedView('')
  }

  function setPreset(name: string) {
    const presets: Record<string, Partial<JobFilterState>> = {
      saved: { saved_only: true, hidden_only: undefined, review_queue: undefined },
      unviewed: { viewed_state: 'unviewed', hidden_only: undefined, review_queue: undefined },
      clean: { include_flagged: false, hidden_only: undefined, review_queue: undefined },
      applied: { applied_state: 'applied', review_queue: undefined },
    }
    set(presets[name] ?? {})
  }

  function persistSavedViews(next: SavedView[], selected = selectedView) {
    const sorted = next.sort((a, b) => a.name.localeCompare(b.name))
    window.localStorage.setItem(SAVED_VIEWS_KEY, JSON.stringify(sorted))
    setSavedViews(sorted)
    setSelectedView(selected)
  }

  function saveCurrentView() {
    openViewDialog({ mode: 'save', name: selectedView, error: null })
  }

  function renameSelectedView() {
    const current = savedViews.find(v => v.name === selectedView)
    if (!current) return
    openViewDialog({ mode: 'rename', name: current.name, error: null })
  }

  function deleteSelectedView() {
    const current = savedViews.find(v => v.name === selectedView)
    if (!current) return
    openViewDialog({ mode: 'delete', name: current.name, error: null })
  }

  function commitViewDialog() {
    if (!viewDialog) return
    const current = savedViews.find(v => v.name === selectedView)
    if (viewDialog.mode === 'delete') {
      persistSavedViews(savedViews.filter(v => v.name !== selectedView), '')
      setViewDialog(null)
      return
    }

    const name = viewDialog.name.trim()
    if (!name) {
      setViewDialog({ ...viewDialog, error: 'Enter a view name.' })
      return
    }

    if (viewDialog.mode === 'save') {
      const next = [
        ...savedViews.filter(v => v.name.toLowerCase() !== name.toLowerCase()),
        { name, filters: { ...filters, offset: 0 } },
      ]
      persistSavedViews(next, name)
      setViewDialog(null)
      return
    }

    if (!current) return
    const duplicate = savedViews.some(v => v.name !== current.name && v.name.toLowerCase() === name.toLowerCase())
    if (duplicate) {
      setViewDialog({ ...viewDialog, error: 'A saved view with this name already exists.' })
      return
    }
    persistSavedViews(savedViews.filter(v => v.name !== current.name).concat({ name, filters: current.filters }), name)
    setViewDialog(null)
  }

  function useCurrentLocation() {
    if (!navigator.geolocation) {
      setLocationStatus('unsupported')
      return
    }
    setLocationStatus('locating')
    navigator.geolocation.getCurrentPosition(
      position => {
        const lat = Number(position.coords.latitude.toFixed(5))
        const lng = Number(position.coords.longitude.toFixed(5))
        set({
          location_query: filters.location_query || 'Current location',
          location_lat: lat,
          location_lng: lng,
          radius_km: filters.radius_km ?? 25,
        })
        setLocationStatus('ready')
      },
      () => setLocationStatus('error'),
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 },
    )
  }

  const quickPresets = [
    { key: 'saved', label: 'Saved', icon: Bookmark, active: !!filters.saved_only },
    { key: 'unviewed', label: 'Unviewed', icon: Search, active: filters.viewed_state === 'unviewed' },
    { key: 'clean', label: 'Clean', icon: CircleDollarSign, active: filters.include_flagged === false },
    { key: 'applied', label: 'Applied', icon: BriefcaseBusiness, active: filters.applied_state === 'applied' },
  ]

  const toggleFilters: ToggleFilter[] = [
    { key: 'relevant_only', label: 'Relevant', checked: !!filters.relevant_only, onChange: (v: boolean) => set({ relevant_only: v || undefined }) },
    { key: 'include_flagged', label: 'Flagged', checked: filters.include_flagged !== false, onChange: (v: boolean) => set({ include_flagged: v ? undefined : false }) },
    { key: 'saved_only', label: 'Saved', checked: !!filters.saved_only, onChange: (v: boolean) => set({ saved_only: v || undefined }) },
    { key: 'hidden_only', label: 'Hidden', checked: !!filters.hidden_only, onChange: (v: boolean) => set({ hidden_only: v || undefined }) },
  ]
  const hasAdvancedFilters = Boolean(
    filters.board ||
    filters.job_type ||
    filters.trust_source ||
    filters.salary_interval ||
    filters.posting_age ||
    filters.province ||
    filters.location_query ||
    filters.radius_km ||
    filters.location_lat != null ||
    filters.location_lng != null ||
    (filters.remote_state && filters.remote_state !== 'all') ||
    (filters.applied_state && filters.applied_state !== 'all') ||
    filters.relevant_only ||
    filters.saved_only ||
    filters.hidden_only ||
    filters.include_flagged === false ||
    (filters.viewed_state && filters.viewed_state !== 'all') ||
    filters.date_from ||
    filters.date_to ||
    filters.salary_min ||
    filters.salary_max ||
    filters.sort ||
    filters.sort_dir
  )
  const advancedOpen = showAdvanced || hasAdvancedFilters

  return (
    <div className="filters-bar">
      <div className="filters-topline">
        <div className="filter-search-grid">
          <label className="filter-search-field">
            <Search size={14} />
            <span className="sr-only">Search jobs</span>
            <input
              className="filter-input"
              type="text"
              placeholder="Search jobs..."
              value={filters.keywords ?? ''}
              onChange={e => set({ keywords: e.target.value || undefined })}
            />
          </label>

          <label className="filter-search-field">
            <BriefcaseBusiness size={14} />
            <span className="sr-only">Company</span>
            <input
              className="filter-input"
              type="text"
              placeholder="Company"
              value={filters.company ?? ''}
              onChange={e => set({ company: e.target.value || undefined })}
            />
          </label>
        </div>

        <div className="filter-preset-group" aria-label="Quick filters">
          {quickPresets.map(item => {
            const Icon = item.icon
            return (
              <button
                key={item.key}
                className={`filter-chip${item.active ? ' filter-chip-active' : ''}`}
                onClick={() => setPreset(item.key)}
                type="button"
              >
                <Icon size={13} /> {item.label}
              </button>
            )
          })}
        </div>

        <div className="filter-view-tools">
          <select
            className="filter-select filter-select-queue"
            value={filters.review_queue ?? ''}
            onChange={e => set({ review_queue: (e.target.value || undefined) as JobFilterState['review_queue'] })}
            aria-label="Review queue"
          >
            <option value="">All queues</option>
            <option value="new">New{queueCounts ? ` (${queueCounts.new})` : ''}</option>
            <option value="good_fit">Good fit{queueCounts ? ` (${queueCounts.good_fit})` : ''}</option>
            <option value="needs_scam_review">Needs scam review{queueCounts ? ` (${queueCounts.needs_scam_review})` : ''}</option>
            <option value="ready_to_apply">Ready to apply{queueCounts ? ` (${queueCounts.ready_to_apply})` : ''}</option>
          </select>

          <select
            className="filter-select filter-select-view"
            value={selectedView}
            onChange={e => {
              setSelectedView(e.target.value)
              const view = savedViews.find(v => v.name === e.target.value)
              if (view) onChange({ ...view.filters, limit: filters.limit, offset: 0 })
            }}
            aria-label="Saved views"
          >
            <option value="">Saved views</option>
            {savedViews.map(view => <option key={view.name} value={view.name}>{view.name}</option>)}
          </select>

          <button className="btn btn-sm btn-outline" onClick={saveCurrentView} type="button">
            <Save size={12} /> Save view
          </button>
          <button className="icon-btn" onClick={renameSelectedView} disabled={!selectedView} type="button" title="Rename saved view" aria-label="Rename saved view">
            <Pencil size={13} />
          </button>
          <button className="icon-btn" onClick={deleteSelectedView} disabled={!selectedView} type="button" title="Delete saved view" aria-label="Delete saved view">
            <Trash2 size={13} />
          </button>
          <button
            className={`filter-clear-btn${advancedOpen ? ' filter-more-active' : ''}`}
            onClick={() => setShowAdvanced(v => !v)}
            type="button"
            aria-expanded={advancedOpen}
            aria-controls="advanced-job-filters"
          >
            {advancedOpen ? 'Less filters' : 'More filters'}
          </button>
          <button className="filter-clear-btn" onClick={clearFilters} type="button">
            <RotateCcw size={13} /> Clear
          </button>
        </div>
      </div>

      {advancedOpen && (
      <div className="filter-section-row" id="advanced-job-filters">
        <div className="filter-control-group filter-control-group-main" aria-label="Filter options">
          <div className="filter-location-group" aria-label="Location filters">
            <label className="filter-search-field filter-location-field">
              <MapPin size={14} />
              <span className="sr-only">Location</span>
              <input
                className="filter-input"
                type="text"
                placeholder="City, province, postal/ZIP"
                value={filters.location_query ?? ''}
                onChange={e => {
                  setLocationStatus('idle')
                  set({
                    location_query: e.target.value || undefined,
                    location_lat: undefined,
                    location_lng: undefined,
                  })
                }}
              />
            </label>
            <select
              className="filter-select filter-select-radius"
              value={filters.radius_km ?? ''}
              onChange={e => set({ radius_km: e.target.value ? Number(e.target.value) : undefined })}
              aria-label="Distance from selected location"
            >
              <option value="">Any km</option>
              {RADIUS_OPTIONS.map(km => <option key={km} value={km}>Within {km} km</option>)}
            </select>
            <button
              className={`icon-btn filter-location-detect${locationStatus === 'ready' ? ' filter-location-detect-active' : ''}`}
              onClick={useCurrentLocation}
              type="button"
              title={
                locationStatus === 'locating'
                  ? 'Detecting current location'
                  : locationStatus === 'error'
                    ? 'Location access failed'
                    : locationStatus === 'unsupported'
                      ? 'Current location is not supported'
                      : 'Use current location'
              }
              aria-label="Use current location"
              disabled={locationStatus === 'locating'}
            >
              <LocateFixed size={13} />
            </button>
          </div>

          <select
            className="filter-select"
            aria-label="Job board"
            value={filters.board ?? ''}
            onChange={e => set({ board: e.target.value || undefined })}
          >
            <option value="">All boards</option>
            {BOARDS.map(b => <option key={b} value={b}>{b}</option>)}
          </select>

          <select
            className="filter-select"
            aria-label="Job type"
            value={filters.job_type ?? ''}
            onChange={e => set({ job_type: (e.target.value || undefined) as JobFilterState['job_type'] })}
          >
            <option value="">All job types</option>
            <option value="fulltime">Full-time</option>
            <option value="parttime">Part-time</option>
            <option value="contract">Contract</option>
            <option value="internship">Internship</option>
          </select>

          <select
            className="filter-select"
            aria-label="Source trust"
            value={filters.trust_source ?? ''}
            onChange={e => set({ trust_source: (e.target.value || undefined) as JobFilterState['trust_source'] })}
          >
            <option value="">All source trust</option>
            <option value="government">Government</option>
            <option value="commercial">Commercial</option>
          </select>

          <select
            className="filter-select"
            aria-label="Salary interval"
            value={filters.salary_interval ?? ''}
            onChange={e => set({ salary_interval: (e.target.value || undefined) as JobFilterState['salary_interval'] })}
          >
            <option value="">All pay intervals</option>
            <option value="hourly">Hourly</option>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
            <option value="yearly">Yearly</option>
          </select>

          <select
            className="filter-select"
            aria-label="Posting age"
            value={filters.posting_age ?? ''}
            onChange={e => set({ posting_age: (e.target.value || undefined) as JobFilterState['posting_age'] })}
          >
            <option value="">Any posting age</option>
            <option value="today">Today</option>
            <option value="week">Last 7 days</option>
            <option value="month">Last 30 days</option>
          </select>

          <select
            className="filter-select"
            aria-label="Province"
            value={filters.province ?? ''}
            onChange={e => set({ province: e.target.value || undefined })}
          >
            <option value="">All provinces</option>
            {PROVINCES.map(p => <option key={p} value={p}>{p}</option>)}
          </select>

          <select
            className="filter-select"
            aria-label="Work mode"
            value={filters.remote_state ?? 'all'}
            onChange={e => set({ remote_state: e.target.value as JobFilterState['remote_state'] })}
          >
            <option value="all">All work modes</option>
            <option value="remote">Remote</option>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">On-site</option>
          </select>

          <select
            className="filter-select"
            aria-label="Application state"
            value={filters.applied_state ?? 'all'}
            onChange={e => set({ applied_state: e.target.value as JobFilterState['applied_state'] })}
          >
            <option value="all">All application states</option>
            <option value="not_applied">Not applied</option>
            <option value="applied">Applied</option>
          </select>
        </div>

        <div className="filter-control-group filter-status-group" aria-label="Status filters">
          {toggleFilters.map(({ key, label, checked, onChange: onChg }) => (
            <label key={key} className={`filter-toggle${checked ? ' filter-toggle-active' : ''}`}>
              <input
                type="checkbox"
                checked={checked}
                onChange={e => onChg(e.target.checked)}
              />
              <span>{label}</span>
            </label>
          ))}

          <select
            className="filter-select filter-select-compact"
            aria-label="Viewed state"
            value={filters.viewed_state ?? 'all'}
            onChange={e => set({ viewed_state: e.target.value as JobFilterState['viewed_state'] })}
          >
            <option value="all">All viewed</option>
            <option value="unviewed">Unviewed</option>
            <option value="viewed">Viewed</option>
          </select>
        </div>
      </div>
      )}

      {advancedOpen && (
        <div className="filter-section-row filter-section-row-bottom">
          <div className="filter-control-group filter-date-salary-group" aria-label="Date and salary filters">
            <input className="filter-input" type="date" value={filters.date_from ?? ''} onChange={e => set({ date_from: e.target.value || undefined })} title="Posted from" aria-label="Posted from" />
            <input className="filter-input" type="date" value={filters.date_to ?? ''} onChange={e => set({ date_to: e.target.value || undefined })} title="Posted to" aria-label="Posted to" />
            <input
              className="filter-input"
              type="number"
              min={0}
              placeholder="Min salary"
              aria-label="Minimum salary"
              value={filters.salary_min ?? ''}
              onChange={e => set({ salary_min: e.target.value ? Number(e.target.value) : undefined })}
            />
            <input
              className="filter-input"
              type="number"
              min={0}
              placeholder="Max salary"
              aria-label="Maximum salary"
              value={filters.salary_max ?? ''}
              onChange={e => set({ salary_max: e.target.value ? Number(e.target.value) : undefined })}
            />
          </div>

          <div className="filter-control-group filter-sort-group" aria-label="Sorting">
            <select
              className="filter-select"
              aria-label="Sort jobs by"
              value={filters.sort ?? 'scraped_at'}
              onChange={e => set({ sort: e.target.value as JobFilterState['sort'] })}
            >
              <option value="scraped_at">Sort: newest scraped</option>
              <option value="posted_at">Sort: posted date</option>
              <option value="relevance_score">Sort: relevance</option>
              <option value="salary">Sort: salary</option>
              <option value="scam_score">Sort: scam score</option>
              <option value="company">Sort: company</option>
            </select>

            <select
              className="filter-select filter-select-compact"
              aria-label="Sort direction"
              value={filters.sort_dir ?? 'desc'}
              onChange={e => set({ sort_dir: e.target.value as JobFilterState['sort_dir'] })}
            >
              <option value="desc">High/new first</option>
              <option value="asc">Low/old first</option>
            </select>
          </div>
        </div>
      )}

      {viewDialog && (
        <div className="modal-overlay" role="presentation" onClick={() => setViewDialog(null)}>
          <div
            ref={dialogRef}
            className="modal-box"
            role="dialog"
            aria-modal="true"
            aria-labelledby="saved-view-dialog-title"
            style={{ width: 'min(420px, calc(100vw - 32px))' }}
            onClick={e => e.stopPropagation()}
          >
            <div className="modal-header">
              <h2 className="modal-title" id="saved-view-dialog-title">
                {viewDialog.mode === 'save' ? 'Save View' : viewDialog.mode === 'rename' ? 'Rename View' : 'Delete View'}
              </h2>
              <button className="icon-btn" onClick={() => setViewDialog(null)} type="button" aria-label="Close saved view dialog">
                <X size={14} />
              </button>
            </div>
            <div className="modal-body" style={{ padding: 18, display: 'grid', gap: 14 }}>
              {viewDialog.mode === 'delete' ? (
                <div className="surface-block-warning">
                  <p style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)', marginBottom: 4 }}>
                    Delete {selectedView}?
                  </p>
                  <p style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.5 }}>
                    This removes the saved filter view from this browser.
                  </p>
                </div>
              ) : (
                <label style={{ display: 'grid', gap: 6 }}>
                  <span className="form-label" style={{ marginBottom: 0 }}>View name</span>
                  <input
                    className="input"
                    aria-label="View name"
                    value={viewDialog.name}
                    onChange={e => setViewDialog({ ...viewDialog, name: e.target.value, error: null })}
                  />
                </label>
              )}
              {viewDialog.error && <p style={{ color: 'var(--danger)', fontSize: 12, margin: 0 }}>{viewDialog.error}</p>}
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button className="btn btn-sm btn-outline" onClick={() => setViewDialog(null)} type="button">
                  Cancel
                </button>
                <button className={viewDialog.mode === 'delete' ? 'btn btn-sm btn-danger' : 'btn btn-sm btn-primary'} onClick={commitViewDialog} type="button">
                  {viewDialog.mode === 'save' ? 'Save view' : viewDialog.mode === 'rename' ? 'Rename view' : 'Delete view'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
