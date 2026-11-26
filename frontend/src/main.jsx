import React, {useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {get, save} from './api'
import {Dashboard, ProjectList, ProjectDetail, Reports, Notifications, StatusContext} from './screens'
import {Icon} from './icons'
import {WorkWorkspace, TeamWorkspace, AIWorkspace, HelpWorkspace, PinnedProjects} from './workspace'
import './style.css'

const readRoute = () => location.hash.slice(1) || '/'
const initials = name => name.split(/[^a-z0-9]+/i).map(part => part[0]).join('').slice(0, 2).toUpperCase()

function Brand() {
  return <span className="brand"><span className="brand-mark"><Icon name="logo" /></span>ProjectTrack</span>
}

function roleName(user) {
  if (user.is_superuser) return 'Workspace administrator'
  if (user.is_staff) return 'Administration staff'
  if (user.permissions.includes('projects.change_project')) return 'Project manager'
  if (user.permissions.includes('projects.add_progressreview')) return 'Reviewer'
  if (user.permissions.includes('projects.view_projectauditevent')) return 'Auditor'
  return 'Project contributor'
}

export function useLoad(path, version = 0) {
  const [state, setState] = useState({loading: true})
  useEffect(() => {
    if (!path) return
    let current = true
    setState({loading: true})
    get(path).then(data => {
      if (current) setState({data})
    }).catch(error => {
      if (current) setState({error})
    })
    return () => {current = false}
  }, [path, version])
  return state
}

function SignIn({onLogin}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await save('auth/login/', Object.fromEntries(new FormData(event.currentTarget)))
      onLogin(await get('auth/me/'))
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }
  return <main className="signin">
    <section className="signin-intro">
      <Brand />
      <div className="signin-story"><p className="eyebrow">YOUR TEAM’S WORKSPACE</p><h1>Bring your team’s<br />work together.</h1>
        <p>A shared place for your team’s assignments, progress and decisions.</p></div>
      <div className="signin-preview">
        <div className="signin-preview-heading"><span className="signin-tile-icon"><Icon name="projects" /></span>
          <div><strong>Project delivery</strong><small>From assignment to handover</small></div></div>
        <div className="signin-preview-grid">
          {[['team', 'Assign', 'Give each person clear ownership.'], ['clock', 'Track', 'See tasks and milestone dates.'],
            ['check', 'Review', 'Check progress before handover.']].map(([icon, title, text]) =>
            <div key={title}><Icon name={icon} /><strong>{title}</strong><small>{text}</small></div>)}
        </div>
      </div>
      <p className="caption">ProjectTrack · Project management workspace</p>
    </section>
    <section className="signin-form">
      <form onSubmit={submit}>
        <p className="eyebrow">PROJECTTRACK WORKSPACE</p><h2>Welcome back.</h2>
        <p>Sign in with the account provided by your administrator.</p>
        <label>Username<input name="username" autoComplete="username" required /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in to your workspace'}</button>
        <p className="signin-help"><Icon name="admin" size={16} /> Need an account? Contact your company administrator.</p>
      </form>
    </section>
  </main>
}

function NotificationNav({active}) {
  const [count, setCount] = useState(0)
  useEffect(() => {
    let mounted = true
    async function refresh() {
      try {
        const data = await get('notifications/count/')
        if (mounted) setCount(data.unread_count)
      } catch {
        // The inbox shows request errors and offers a retry.
      }
    }
    refresh()
    const timer = window.setInterval(refresh, 30000)
    window.addEventListener('notifications:changed', refresh)
    return () => {
      mounted = false
      window.clearInterval(timer)
      window.removeEventListener('notifications:changed', refresh)
    }
  }, [])
  return <a href="#/notifications" aria-current={active ? 'page' : undefined}>
    <Icon name="notifications" /> Inbox
    {count > 0 && <small className="notification-count" aria-label={count + ' unread'}>{count}</small>}
  </a>
}

function Administration({user}) {
  if (!user.is_staff) return <section className="panel"><h1>Administration</h1><p>This area requires a staff account.</p></section>
  const allowed = permission => user.is_superuser || user.permissions.includes('auth.' + permission)
  const actions = [
    ...(allowed('view_user') || allowed('change_user') ? [
      ['team', 'People', 'Open user accounts and manage staff details.', '/admin/auth/user/', 'Manage users'],
    ] : []),
    ...(allowed('add_user') ? [
      ['team', 'New employee', 'Create a sign-in account for someone joining the company.', '/admin/auth/user/add/', 'Add employee'],
    ] : []),
    ...(allowed('view_group') || allowed('change_group') ? [
      ['admin', 'Roles & permissions', 'Manage the groups that determine what each employee can do.', '/admin/auth/group/', 'Manage roles'],
    ] : []),
    ...(user.is_superuser ? [
      ['projects', 'Project managers', 'Open the project register to appoint a manager or change ownership.', '#/projects', 'Open projects'],
    ] : []),
  ]
  return <>
    <div className="heading"><div><p className="eyebrow">WORKSPACE SETTINGS</p><h1>Administration</h1>
      <p>Manage employee accounts, roles and project ownership.</p></div>
      <a className="button primary" href="/admin/">Open admin console</a></div>
    <section className="admin-profile panel">
      <span className="avatar">{initials(user.username)}</span>
      <div><strong>{user.username}</strong><small>{roleName(user)}</small></div>
      <span className="pill"><Icon name="admin" size={13} /> Admin access</span>
    </section>
    <div className="project-grid admin-grid">{actions.map(([icon, title, text, link, action]) =>
      <article key={title} className="panel admin-action">
        <span className="tile-icon"><Icon name={icon} /></span><h2>{title}</h2><p>{text}</p>
        <a className="button" href={link}>{action}</a>
      </article>)}</div>
    <section className="panel onboarding"><h2>Set up your team</h2><ol>
      <li><strong>Create employee accounts</strong><span>Give each person their own sign-in.</span></li>
      <li><strong>Assign roles</strong><span>Choose Manager, Officer, Reviewer or Auditor.</span></li>
      <li><strong>Appoint project managers</strong><span>Managers add members and assign the work.</span></li>
    </ol></section>
  </>
}

function App() {
  const [route, setRoute] = useState(readRoute)
  const [user, setUser] = useState(undefined)
  const statuses = useLoad(user ? 'project-statuses/' : null)
  const [error, setError] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  useEffect(() => {
    const onHash = () => {setRoute(readRoute()); setMenuOpen(false)}
    window.addEventListener('hashchange', onHash)
    get('auth/me/').then(setUser).catch(error => {
      if (![401, 403].includes(error.status)) setError(error.message)
      setUser(null)
    })
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  if (user === undefined) return <main className="startup">Opening ProjectTrack…</main>
  if (!user) return <>{error && <div className="error banner" role="alert">{error}</div>}<SignIn onLogin={value => {setUser(value); setError('')}} /></>

  const detail = route.split('?')[0].match(/^\/projects\/([a-f0-9-]+)$/i)
  const initialSection = new URLSearchParams(route.split('?')[1]).get('section') ?? 'overview'
  const portfolioAccess = user.is_superuser || user.permissions.some(permission =>
    ['projects.change_project', 'projects.view_projectauditevent'].includes(permission))
  const projects = route.startsWith('/projects')
  const archived = route.split('?')[0] === '/projects/archived'
  const search = new URLSearchParams(route.split('?')[1]).get('search') ?? ''
  const section = detail ? 'Project details' : projects ? 'Projects' : ({
    '/reports': 'Reports', '/notifications': 'Notifications', '/administration': 'Administration',
    '/tasks': 'Tasks', '/timeline': 'Timeline', '/team': 'Team', '/ai': 'AI workspace', '/help': 'Help & settings',
  }[route] ?? 'Overview')
  async function signOut() {
    try {
      await save('auth/logout/', {})
      setUser(null)
      setError('')
    } catch (error) {
      setError(error.message)
    }
  }
  return <div className={'shell' + (menuOpen ? ' menu-open' : '')}>
    <aside className="sidebar">
      <a className="brand-link" href="#/"><Brand /></a>
      <div className="workspace-card"><span className="workspace-symbol"><Icon name="projects" size={16} /></span>
        <div><strong>Company workspace</strong><small>Team project management</small></div></div>
      <p className="nav-label">YOUR WORKSPACE</p>
      <nav aria-label="Main navigation">
        <a href="#/" aria-current={route === '/' ? 'page' : undefined}><Icon name="dashboard" /> Dashboard</a>
        <a href="#/projects" aria-current={projects ? 'page' : undefined}><Icon name="projects" /> Projects</a>
        <a href="#/tasks" aria-current={route === '/tasks' ? 'page' : undefined}><Icon name="tasks" /> Tasks</a>
        <a href="#/timeline" aria-current={route === '/timeline' ? 'page' : undefined}><Icon name="timeline" /> Timeline</a>
        {portfolioAccess && <><a href="#/team" aria-current={route === '/team' ? 'page' : undefined}><Icon name="team" /> Team</a>
          <a href="#/ai" aria-current={route === '/ai' ? 'page' : undefined}><Icon name="sparkles" /> AI workspace</a></>}
        {(user.is_superuser || user.permissions.some(permission =>
          ['projects.change_project', 'projects.view_projectauditevent'].includes(permission))) &&
          <a href="#/reports" aria-current={route === '/reports' ? 'page' : undefined}><Icon name="reports" /> Reports</a>}
        <NotificationNav active={route === '/notifications'} />
        {user.is_staff && <a href="#/administration" aria-current={route === '/administration' ? 'page' : undefined}><Icon name="admin" /> Administration</a>}
        <a href="#/help" aria-current={route === '/help' ? 'page' : undefined}><Icon name="help" /> Help & settings</a>
      </nav>
      <PinnedProjects key={user.id} user={user} />
      <div className="sidebar-guide"><Icon name="check" size={20} /><strong>Built around your role</strong>
        <p>{roleName(user)} access keeps your work and team actions in one place.</p></div>
      <div className="sidebar-foot">
        <span className="avatar">{initials(user.username)}</span>
        <div><strong>{user.username}</strong><small>{roleName(user)}</small></div>
        <button type="button" className="icon-button" onClick={signOut} aria-label="Sign out" title="Sign out"><Icon name="logout" size={16} /></button>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar"><button className="icon-button menu-toggle" aria-label="Toggle navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}><Icon name="menu" /></button>
        <div className="breadcrumbs"><strong>{section === 'Overview' ? 'Dashboard' : section}</strong><span className="role-badge">{roleName(user)}</span></div>
        <div className="topbar-tools">
          <form key={route} className="quick-search" onSubmit={event => {
            event.preventDefault()
            const query = new FormData(event.currentTarget).get('search').trim()
            location.hash = '/projects' + (query ? '?search=' + encodeURIComponent(query) : '')
          }}>
            <Icon name="search" size={16} /><input name="search" aria-label="Quick project search" placeholder="Search projects…" defaultValue={search} />
          </form>
          {user.is_staff ? <a className="avatar" href="#/administration" title={roleName(user)} aria-label={roleName(user)}>{initials(user.username)}</a> :
            <span className="avatar" title={roleName(user)}>{initials(user.username)}</span>}
          <button type="button" className="icon-button mobile-signout" onClick={signOut} aria-label="Sign out"><Icon name="logout" size={17} /></button>
        </div>
      </header>
      <main className="content" id="main-content"><StatusContext.Provider value={statuses.data ?? []}>
        {error && <p className="error" role="alert">{error}</p>}
        {detail ? <ProjectDetail key={detail[1] + initialSection} id={detail[1]} user={user} initialSection={initialSection} /> :
          projects ? <ProjectList key={route} user={user} archived={archived} initialSearch={search} /> :
          route === '/tasks' ? <WorkWorkspace key="tasks" /> :
          route === '/timeline' ? <WorkWorkspace key="timeline" timeline /> :
          route === '/team' && portfolioAccess ? <TeamWorkspace user={user} /> :
          route === '/ai' && portfolioAccess ? <AIWorkspace user={user} /> :
          route === '/help' ? <HelpWorkspace user={user} /> :
          route === '/administration' ? <Administration user={user} /> :
          route === '/reports' ? <Reports /> :
          route === '/notifications' ? <Notifications /> : <Dashboard user={user} />}
      </StatusContext.Provider></main>
    </div>
  </div>
}

createRoot(document.getElementById('root')).render(<App />)

