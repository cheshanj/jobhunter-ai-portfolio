import { useEffect, useState } from 'react'
import { NavLink } from 'react-router'
import { Briefcase, CheckSquare, ChevronsLeft, ChevronsRight, FileText, LayoutDashboard, Moon, Settings, ShieldAlert, Sun, UserCircle, ServerCog } from 'lucide-react'
import type { AuthUser } from '../api/auth'

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard',     Icon: LayoutDashboard },
  { to: '/jobs',      label: 'Job Feed',      Icon: Briefcase },
  { to: '/scam',      label: 'Scam Inspector',Icon: ShieldAlert },
  { to: '/resume',    label: 'Resume Tailor', Icon: FileText },
  { to: '/profile',   label: 'Profile',       Icon: UserCircle },
  { to: '/tracker',   label: 'Tracker',       Icon: CheckSquare },
  { to: '/settings',  label: 'Settings',      Icon: Settings },
]

interface Props {
  dark: boolean
  setDark: (updater: (prev: boolean) => boolean) => void
  userRole?: string | null
  user?: AuthUser | null
}

const SIDEBAR_COLLAPSED_KEY = 'jobhunter.sidebar.collapsed'

function userInitial(user?: AuthUser | null) {
  const source = user?.display_name || user?.email || 'U'
  return source.trim().charAt(0).toUpperCase()
}

function userLabel(user?: AuthUser | null) {
  return user?.display_name || user?.email || 'Local user'
}

export function Sidebar({ dark, setDark, userRole, user }: Props) {
  const [collapsed, setCollapsed] = useState(() => window.localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === '1')
  useEffect(() => {
    window.localStorage.setItem(SIDEBAR_COLLAPSED_KEY, collapsed ? '1' : '0')
  }, [collapsed])

  const items = userRole === 'admin'
    ? [...NAV_ITEMS.slice(0, -1), { to: '/admin', label: 'Admin Ops', Icon: ServerCog }, NAV_ITEMS[NAV_ITEMS.length - 1]]
    : NAV_ITEMS
  return (
    <aside className={`sidebar${collapsed ? ' sidebar-collapsed' : ''}`}>
      <div className="sidebar-logo">
        <div className="sidebar-logo-icon">
          <Briefcase size={14} color="white" strokeWidth={2.5} />
        </div>
        <div className="sidebar-logo-copy">
          <div className="sidebar-logo-name">JobHunter</div>
          <div className="sidebar-logo-sub">AI · localhost</div>
        </div>
        <button
          className="sidebar-collapse-btn"
          onClick={() => setCollapsed(value => !value)}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          type="button"
        >
          {collapsed ? <ChevronsRight size={15} /> : <ChevronsLeft size={15} />}
        </button>
      </div>

      <nav className="sidebar-nav">
        {items.map(({ to, label, Icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
          >
            <span className="nav-icon">
              <Icon size={15} />
            </span>
            <span className="nav-label">{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-footer">
        <NavLink
          to="/profile"
          className={({ isActive }) => `sidebar-user-card${isActive ? ' active' : ''}`}
          data-testid="sidebar-user"
          title={userLabel(user)}
        >
          {user?.avatar_url ? (
            <img src={user.avatar_url} alt="" className="sidebar-user-avatar" />
          ) : (
            <span className="sidebar-user-avatar">{userInitial(user)}</span>
          )}
          <span className="sidebar-user-copy">
            <span>{userLabel(user)}</span>
            <small>{user?.role === 'admin' ? 'Admin account' : 'Profile'}</small>
          </span>
        </NavLink>
        <button
          className="nav-item"
          style={{ width: '100%' }}
          onClick={() => setDark(d => !d)}
          title={dark ? 'Switch to light mode' : 'Switch to dark mode'}
        >
          <span className="nav-icon">
            {dark ? <Sun size={15} /> : <Moon size={15} />}
          </span>
          <span className="nav-label">{dark ? 'Light mode' : 'Dark mode'}</span>
        </button>
      </div>
    </aside>
  )
}
