import { lazy, Suspense, useEffect, useState } from 'react'
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router'
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query'
import { Sidebar } from './components/Sidebar'
import { Login } from './pages/Login'
import { authApi } from './api/auth'
import { Spinner } from './components/StateViews'
import { GlobalTaskCenter } from './components/GlobalTaskCenter'

const Dashboard = lazy(() => import('./pages/Dashboard').then(module => ({ default: module.Dashboard })))
const JobFeed = lazy(() => import('./pages/JobFeed').then(module => ({ default: module.JobFeed })))
const ScamInspector = lazy(() => import('./pages/ScamInspector').then(module => ({ default: module.ScamInspector })))
const ResumeTailor = lazy(() => import('./pages/ResumeTailor').then(module => ({ default: module.ResumeTailor })))
const Profile = lazy(() => import('./pages/Profile').then(module => ({ default: module.Profile })))
const Tracker = lazy(() => import('./pages/Tracker').then(module => ({ default: module.Tracker })))
const Settings = lazy(() => import('./pages/Settings').then(module => ({ default: module.Settings })))
const AdminOps = lazy(() => import('./pages/AdminOps').then(module => ({ default: module.AdminOps })))

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 30_000 } },
})
const THEME_STORAGE_KEY = 'jobhunter.theme'

const ROUTE_TITLES: Record<string, string> = {
  '/dashboard': 'Dashboard',
  '/jobs': 'Job Feed',
  '/scam': 'Scam Inspector',
  '/resume': 'Resume Tailor',
  '/profile': 'Profile',
  '/tracker': 'Application Tracker',
  '/admin': 'Admin Ops',
  '/settings': 'Settings',
}

function RouteFocusManager() {
  const { pathname } = useLocation()
  useEffect(() => {
    document.title = `${ROUTE_TITLES[pathname] ?? 'Page not found'} | JobHunter AI`
    const frame = window.requestAnimationFrame(() => document.getElementById('main-content')?.focus())
    return () => window.cancelAnimationFrame(frame)
  }, [pathname])
  return null
}

function SkipLink() {
  const [focused, setFocused] = useState(false)
  return (
    <a
      href="#main-content"
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      style={{
        position: 'fixed', left: 8, top: focused ? 8 : -80, zIndex: 2000,
        padding: '8px 12px', borderRadius: 6, background: 'var(--surface)',
        color: 'var(--text)', border: '1px solid var(--accent)',
      }}
    >
      Skip to main content
    </a>
  )
}

function NotFound() {
  return (
    <div className="scroll-page">
      <div className="page-content">
        <h1 className="page-title">Page not found</h1>
        <p className="page-subtitle">The page you requested does not exist.</p>
        <Link className="btn btn-sm btn-primary" to="/dashboard">Return to dashboard</Link>
      </div>
    </div>
  )
}

function prefersDarkTheme(): boolean {
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false
}

function loadDarkPreference(): boolean {
  const saved = window.localStorage.getItem(THEME_STORAGE_KEY)
  if (saved === 'dark') return true
  if (saved === 'light') return false
  return prefersDarkTheme()
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthenticatedApp />
    </QueryClientProvider>
  )
}

function AuthenticatedApp() {
  const [dark, setDark] = useState(loadDarkPreference)
  const qc = useQueryClient()
  const { data: user, isLoading, refetch } = useQuery({
    queryKey: ['auth-me'],
    queryFn: authApi.current,
    retry: false,
  })

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    window.localStorage.setItem(THEME_STORAGE_KEY, dark ? 'dark' : 'light')
  }, [dark])

  if (isLoading) {
    return <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center' }}><Spinner /></div>
  }

  if (!user) {
    return <Login onAuth={(nextUser) => {
      qc.setQueryData(['auth-me'], nextUser)
      refetch()
    }} />
  }

  return (
    <BrowserRouter>
      <div className="app-shell">
        <SkipLink />
        <Sidebar dark={dark} setDark={setDark} userRole={user.role} user={user} />
        <main id="main-content" className="main-content" tabIndex={-1}>
          <RouteFocusManager />
          <Suspense fallback={<div style={{ minHeight: '50vh', display: 'grid', placeItems: 'center' }}><Spinner /></div>}>
            <Routes>
              <Route path="/" element={<Navigate to="/dashboard" replace />} />
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/jobs" element={<JobFeed />} />
              <Route path="/scam" element={<ScamInspector />} />
              <Route path="/resume" element={<ResumeTailor />} />
              <Route path="/profile" element={<Profile />} />
              <Route path="/tracker" element={<Tracker />} />
              <Route path="/admin" element={user.role === 'admin' ? <AdminOps /> : <Navigate to="/dashboard" replace />} />
              <Route path="/settings" element={<Settings user={user} />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense>
        </main>
        <GlobalTaskCenter />
      </div>
    </BrowserRouter>
  )
}
