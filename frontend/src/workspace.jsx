import React, {useEffect, useState} from 'react'
import {get} from './api'
import {useLoad} from './main'
import {Heading, Load, ProjectTab} from './screens'
import {Icon} from './icons'

const projectLink = (id, section = 'work-items') => '#/projects/' + id + '?section=' + section
const shortDate = value => new Date(value + 'T00:00:00').toLocaleDateString('en', {month: 'short', day: 'numeric'})
const pinKey = user => 'projecttrack:pins:' + user.id
function readPins(user) {
  try { return JSON.parse(localStorage.getItem(pinKey(user)) || '[]').filter(id => typeof id === 'string').slice(0, 5) } catch { return [] }
}

export function PinProject({user, id}) {
  const [pinned, setPinned] = useState(() => readPins(user).includes(id))
  return <button onClick={() => {
    const pins = readPins(user).filter(value => value !== id)
    if (!pinned) pins.unshift(id)
    try { localStorage.setItem(pinKey(user), JSON.stringify(pins.slice(0, 5))); setPinned(!pinned); window.dispatchEvent(new Event('projects:pinned')) } catch { /* Browser storage may be disabled. */ }
  }} aria-pressed={pinned}>{pinned ? 'Unpin project' : 'Pin project'}</button>
}

export function PinnedProjects({user}) {
  const [projects, setProjects] = useState([])
  useEffect(() => {
    let active = true
    async function refresh() {
      const results = await Promise.allSettled(readPins(user).map(id => get('projects/' + id + '/')))
      if (active) setProjects(results.filter(result => result.status === 'fulfilled').map(result => result.value))
    }
    refresh()
    window.addEventListener('projects:pinned', refresh)
    window.addEventListener('hashchange', refresh)
    return () => { active = false; window.removeEventListener('projects:pinned', refresh); window.removeEventListener('hashchange', refresh) }
  }, [user.id])
  return <div className="pinned-projects"><p className="nav-label">PINNED PROJECTS</p>{projects.length ? projects.map(project =>
    <a key={project.id} href={'#/projects/' + project.id}><span aria-hidden="true">●</span>{project.title}</a>) : <p>Pin a project from its detail page for quick access.</p>}</div>
}

export function WorkWorkspace({timeline = false}) {
  const [filters, setFilters] = useState({})
  const [page, setPage] = useState(1)
  const query = new URLSearchParams({...filters, page}).toString()
  const state = useLoad('workspace/work/?' + query)
  const today = new Date().toISOString().slice(0, 10)
  return <><Heading tag="WORKSPACE" title={timeline ? 'See how the work lines up.' : 'Every assignment, in one place.'}
    subtitle={timeline ? 'Planned task and milestone dates across your accessible projects.' : 'Track assignments and open a project to update completion or add work.'} />
    <section className="panel"><form className="filters" onSubmit={event => {
      event.preventDefault(); setFilters(Object.fromEntries(new FormData(event.currentTarget))); setPage(1)
    }}><label>Find work<input name="search" placeholder="Search task titles…" /></label>
      <label>Status<select name="status"><option value="">All statuses</option>{['pending', 'in_progress', 'completed', 'overdue', 'inactive'].map(value =>
        <option value={value} key={value}>{value.replaceAll('_', ' ')}</option>)}</select></label>
      <button className="primary">Apply filters</button></form></section>
    <Load state={state}>{data => {
      const rows = data.results
      const first = rows.length ? Math.min(...rows.map(row => Date.parse(row.planned_start))) : 0
      const last = rows.length ? Math.max(...rows.map(row => Date.parse(row.planned_end))) : 0
      const duration = Math.max(86400000, last - first + 86400000)
      return <section className="panel"><div className="section-title"><h2>{timeline ? 'Project timeline' : 'Tasks & milestones'}</h2><span className="pill">{data.count} items</span></div>
        {!rows.length && <p className="empty">No work matches these filters.</p>}
        {timeline && rows.length > 0 ? <><p className="caption">{shortDate(new Date(first).toISOString().slice(0, 10))} – {shortDate(new Date(last).toISOString().slice(0, 10))} · Date scale for this page</p>
          <div className="timeline-list">{rows.map(row => <div className="timeline-row" key={row.id}>
            <div><a href={projectLink(row.project_id)}><strong>{row.title}</strong></a><small>{row.project_title} · {row.kind}</small><small>{shortDate(row.planned_start)} – {shortDate(row.planned_end)} · {row.percent_complete}%</small></div>
            <div className="timeline-track"><div className={'timeline-bar' + (!row.is_active ? ' inactive' : '')} style={{left: (Date.parse(row.planned_start) - first) / duration * 100 + '%', width: (Date.parse(row.planned_end) - Date.parse(row.planned_start) + 86400000) / duration * 100 + '%'}}>
              <span style={{width: row.percent_complete + '%'}} /></div></div>
          </div>)}</div></> : rows.length > 0 && <div className="table-wrap"><table><thead><tr><th>Work item</th><th>Assignee</th><th>Due date</th><th>Completion</th><th>Status</th></tr></thead><tbody>{rows.map(row => {
            const overdue = row.is_active && row.percent_complete < 100 && row.planned_end < today
            return <tr key={row.id}><td><a href={projectLink(row.project_id)}><strong>{row.title}</strong></a><small>{row.project_title} · {row.kind}</small></td><td>{row.assignee}</td><td>{row.planned_end}</td>
              <td><div className="task-completion"><progress value={row.percent_complete} max="100" aria-label={row.title + ' completion'} /><span>{row.percent_complete}%</span></div></td>
              <td><span className={'pill ' + (overdue ? 'overdue' : '')}>{!row.is_active ? 'Inactive' : row.percent_complete === 100 ? 'Completed' : overdue ? 'Overdue' : row.percent_complete ? 'In progress' : 'Pending'}</span></td></tr>
          })}</tbody></table></div>}
        <div className="actions page-controls"><button disabled={!data.previous} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page}</span><button disabled={!data.next} onClick={() => setPage(page + 1)}>Next</button></div>
      </section>
    }}</Load></>
}

export function TeamWorkspace({user}) {
  const state = useLoad('workspace/team/')
  return <><Heading tag="PEOPLE" title="Good work starts with a team." subtitle="Project managers and members across your project portfolio."
    action={user.is_staff && <a className="button primary" href="#/administration">Manage employee accounts</a>} />
    <Load state={state}>{rows => rows.length ? <div className="project-grid">{rows.map(project => <article className="panel team-card" key={project.id}>
      <span className="tile-icon"><Icon name="team" /></span><h2>{project.title}</h2><p><strong>Manager</strong><br />{project.manager}</p>
      <h3>Project members · {project.members.length}</h3><ul className="team-members">{project.members.map(member => <li key={member.id}><span className="avatar">{member.name.slice(0, 2).toUpperCase()}</span>{member.name}</li>)}</ul>
      {!project.members.length && <p>No members assigned yet.</p>}
      <a className="button" href={projectLink(project.id, project.can_manage ? 'team' : 'overview')}>{project.can_manage ? 'Manage project access' : 'Open project'}</a>
    </article>)}</div> : <section className="panel empty">No project teams available for your role.</section>}</Load></>
}

export function AIWorkspace({user}) {
  const state = useLoad('reports/')
  const [selected, setSelected] = useState('')
  return <><Heading tag="DECISION SUPPORT" title="Plan ahead, with perspective." subtitle="Explore project forecasts, risk indicators and what-if scenarios." />
    <section className="insight-note"><Icon name="sparkles" /><div><strong>Understand the forecast before acting.</strong><p>Results depend on recorded progress and spending. Review the model method, data coverage and limitations shown with each result.</p></div></section>
    <Load state={state}>{data => {
      const project = data.results.find(row => row.id === selected) ?? data.results[0]
      return project ? <><section className="panel"><label>Choose a project<select value={project.id} onChange={event => setSelected(event.target.value)}>{data.results.map(row => <option key={row.id} value={row.id}>{row.title}</option>)}</select></label>
        {data.count > data.results.length && <p>Showing the first 200 projects. Open other projects from the project register.</p>}</section>
        <ProjectTab key={project.id} tab="analytics" project={project} user={user} /></> : <section className="panel empty">No projects available for analysis.</section>
    }}</Load></>
}

export function HelpWorkspace({user}) {
  return <><Heading tag="WORKSPACE GUIDE" title="A clear path from assignment to delivery." subtitle="Use your account permissions to keep project work moving." />
    <div className="project-grid">{[
      ['admin', 'Set up the company', 'Administrators create employee accounts, assign roles and appoint project managers.'],
      ['team', 'Build the project team', 'Managers grant project access and assign tasks and milestones to members.'],
      ['check', 'Complete assigned work', 'Contributors update their own task completion and submit progress with evidence.'],
      ['reports', 'Review and monitor', 'Reviewers approve submissions or request corrections. Managers use reports and forecasts to follow delivery.'],
    ].map(([icon, title, text]) => <section className="panel" key={title}><span className="tile-icon"><Icon name={icon} /></span><h2>{title}</h2><p>{text}</p></section>)}</div>
    <section className="panel"><h2>Account & settings</h2><p>Signed in as <strong>{user.username}</strong>. Contact your administrator to change your role or reset your password.</p>
      {user.is_staff && <a className="button" href="#/administration">Open administration</a>}</section></>
}

export function DeliveryCharts({data}) {
  const completion = data.total ? Math.round(data.completed / data.total * 100) : null
  const max = Math.max(1, ...data.weeks.map(week => week.completed))
  const dated = data.weeks.map((week, index) => ({...week, index})).filter(week => week.on_time_percent != null)
  return <>
    <div className="metrics delivery-metrics">{[
      ['Task completion', completion == null ? '—' : completion + '%', data.completed + ' of ' + data.total + ' active tasks complete'],
      ['Weekly throughput', data.weekly_throughput + ' tasks', 'Completed this calendar week'],
      ['On-time delivery', data.on_time_percent == null ? '—' : data.on_time_percent + '%', 'Dated completions · last four weeks'],
      ['Projects at risk', data.at_risk, 'Current delivery and budget flags'],
    ].map(([title, value, caption]) => <section className="panel" key={title}><small>{title}</small><strong>{value}</strong><small>{caption}</small></section>)}</div>
    <div className="delivery-chart-grid">
      <section className="panel"><div className="section-title"><h2>A little more momentum, every week</h2><span className="caption">Tasks completed</span></div>
        <div className="weekly-bars" role="img" aria-label={'Weekly tasks completed: ' + data.weeks.map(week => shortDate(week.start) + ': ' + week.completed).join(', ')}>{data.weeks.map((week, index) =>
          <div className="weekly-column" key={week.start}><strong>{week.completed}</strong><div className="weekly-bar-space"><div className={'weekly-bar ' + (index === 3 ? 'current' : '')} style={{height: week.completed / max * 100 + '%'}} /></div><small>{shortDate(week.start)}</small></div>)}</div>
      </section>
      <section className="panel"><div className="section-title"><h2>On-time delivery</h2><span className="caption">Weekly percentage</span></div>
        <svg className="delivery-line" viewBox="0 0 480 215" role="img" aria-label={'Weekly on-time delivery: ' + data.weeks.map(week => shortDate(week.start) + ': ' + (week.on_time_percent == null ? 'No dated completions' : week.on_time_percent + '%')).join(', ')}>
          {[0, 50, 100].map(value => <g key={value}><line x1="40" x2="460" y1={175 - value * 1.4} y2={175 - value * 1.4} stroke="#e8e6f0" /><text x="0" y={180 - value * 1.4}>{value}%</text></g>)}
          {data.weeks.slice(1).map((week, index) => week.on_time_percent != null && data.weeks[index].on_time_percent != null && <line key={week.start} x1={55 + index * 130} x2={55 + (index + 1) * 130} y1={175 - data.weeks[index].on_time_percent * 1.4} y2={175 - week.on_time_percent * 1.4} stroke="#6552d9" strokeWidth="3" />)}
          {dated.map(week => <g key={week.start}><circle cx={55 + week.index * 130} cy={175 - week.on_time_percent * 1.4} r="4" fill="#6552d9" /><text textAnchor="middle" x={55 + week.index * 130} y={165 - week.on_time_percent * 1.4}>{week.on_time_percent}%</text></g>)}
          {data.weeks.map((week, index) => <text key={week.start} textAnchor="middle" x={55 + index * 130} y="207">{shortDate(week.start)}</text>)}
        </svg>
        {!dated.length && <p className="caption">The line appears when tasks have recorded completion dates.</p>}
      </section>
    </div>
    <p className="caption">Active projects and active tasks only. On-time compares the completion date with the due date saved at completion. Weeks start on Monday.{data.undated_completions > 0 && ' ' + data.undated_completions + ' older completions have no recorded date and are excluded from weekly charts.'}</p>
  </>
}
