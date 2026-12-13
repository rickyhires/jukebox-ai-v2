import { useState } from 'react'
import {
  ArrowRight,
  BellPlus,
  CalendarDays,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  Circle,
  FileUp,
  Folder,
  FolderPlus,
  ListChecks,
  MailPlus,
  Plus,
  Search,
  Trash2,
  UsersRound,
  X,
} from 'lucide-react'
import { useApp, go, roleUrl, dateText, today } from './store'
import { Menu, IconBtn, Picker, Title, Info } from './ui'
import Landscape from './Landscape'

function NoData({ area = false }) {
  return (
    <div className="noData" aria-hidden="true">
      <svg viewBox="0 0 400 104" preserveAspectRatio="none">
        <defs>
          <linearGradient id="bars" x2="0" y2="1">
            <stop stopColor="#e5dcfc" />
            <stop offset="1" stopColor="#f5f1fe" />
          </linearGradient>
          <linearGradient id="area" x2="0" y2="1">
            <stop stopColor="#e9e0ff" />
            <stop offset="1" stopColor="#faf9ff" />
          </linearGradient>
        </defs>
        {[12, 42, 72].map((y) => (
          <path key={y} stroke="#eeebf3" strokeDasharray="4 4" d={`M0 ${y}H400`} />
        ))}
        {area ? (
          <>
            <path d="M0 14H90V37H185V56H290V77H400V104H0Z" fill="url(#area)" />
            <path
              d="M0 14H90V37H185V56H290V77H400"
              fill="none"
              strokeWidth="2.2"
              stroke="#d0bafc"
              strokeLinejoin="round"
            />
          </>
        ) : (
          [32, 49, 30, 62, 76, 48, 68, 55, 82, 57, 70, 92, 62, 80].map((y, i) => (
            <rect
              key={i}
              x={i * 28.75 + 1}
              y={104 - y}
              width="23.8"
              height={y + 3}
              rx="3.5"
              fill="url(#bars)"
            />
          ))
        )}
      </svg>
    </div>
  )
}

function Overview() {
  const { db } = useApp()
  const [period, periodChange] = useState('Last 7 days')
  const [project, setProject] = useState('All projects')
  const days = parseInt(period.split(' ')[1])
  const first = new Date()
  first.setHours(0, 0, 0, 0)
  first.setDate(first.getDate() - days + 1)
  const events = db.events.filter(
    (e) => new Date(e.date) >= first && (project === 'All projects' || e.project === project),
  )
  const saved = events.filter((e) => e.action === 'save')
  const total = saved.length + events.filter((e) => e.action === 'skip').length
  const bars = Array.from({ length: days }, (_, i) => {
    const dt = new Date(first)
    dt.setDate(first.getDate() + i)
    return {
      date: dt.toLocaleDateString(),
      value: saved.filter((e) => new Date(e.date).toLocaleDateString() === dt.toLocaleDateString()).length,
    }
  })
  const max = Math.max(...bars.map((b) => b.value), 1)
  return (
    <section className="panel overview">
      <div className="panelTitle">
        <h2>Overview</h2>
        <div className="row">
          <Picker
            icon={Folder}
            value={project}
            options={['All projects', ...db.projects.map((p) => p.name)]}
            onChange={setProject}
          />
          <Picker
            icon={CalendarDays}
            value={period}
            options={['Last 7 days', 'Last 14 days', 'Last 30 days', 'Last 90 days']}
            onChange={periodChange}
          />
        </div>
      </div>
      <div className="graphs">
        <section>
          <h3>
            Shortlist activity{' '}
            <Info title="Profiles added to shortlists in this period. The pale illustration appears when there is no activity." />
          </h3>
          {!saved.length ? (
            <div className="plot">
              <NoData />
              <span className="emptyLabel">
                <UsersRound />
                No shortlisted profiles yet
              </span>
            </div>
          ) : (
            <div className="realPlot">
              <b>{saved.length}</b> profiles shortlisted
              <div className="bars">
                {bars.map((b) => (
                  <i
                    key={b.date}
                    style={{ height: (b.value / max) * 100 + '%' }}
                    title={b.date + ' · ' + b.value + ' added'}
                  />
                ))}
              </div>
            </div>
          )}
        </section>
        <section>
          <h3>
            Shortlist conversion{' '}
            <Info title="Share of save and skip decisions that added a profile to the shortlist." />
          </h3>
          {!total ? (
            <div className="plot">
              <NoData area />
              <span className="emptyLabel">
                <ChartNoAxesCombined />
                No conversion data yet
              </span>
            </div>
          ) : (
            <div className="realPlot">
              <b>{Math.round((100 * saved.length) / total)}%</b> shortlisted
              <div className="meter">
                <div style={{ width: (saved.length / total) * 100 + '%' }} />
              </div>
              {saved.length} saves · {total - saved.length} skips
            </div>
          )}
        </section>
      </div>
    </section>
  )
}

export function Tasks() {
  const { state, save, run, open } = useApp()
  const [find, setFind] = useState('')
  const [filter, setFilter] = useState('Open')
  const tasks = state.tasks || []
  const visible = tasks.filter(
    (t) =>
      (filter === 'All' || (filter === 'Completed') === t.done) &&
      t.name.toLowerCase().includes(find.toLowerCase()),
  )
  return (
    <div className="panel tasks">
      <div className="panelTitle">
        <h2>My tasks</h2>
        <div className="row">
          <Picker options={['Open', 'Completed', 'All']} value={filter} onChange={setFilter} />
          <button className="outline compact" onClick={() => open('task')}>
            <Plus />
            Add task
          </button>
        </div>
      </div>
      {!!tasks.length && (
        <div className="searchBox">
          <Search />
          <input
            aria-label="Search tasks"
            placeholder="Search tasks"
            value={find}
            onChange={(e) => setFind(e.target.value)}
          />
        </div>
      )}
      {visible.length ? (
        visible.map((t) => (
          <div className="task" key={t.id}>
            <IconBtn
              title={t.done ? 'Reopen task' : 'Complete task'}
              icon={t.done ? Check : Circle}
              onClick={() =>
                run(() => save({ tasks: tasks.map((v) => (v.id === t.id ? { ...v, done: !v.done } : v)) }))
              }
            />
            <span className={'grow ' + (t.done ? 'strike' : '')}>{t.name}</span>
            {t.due && <small className={t.due < today() && !t.done ? 'warn' : ''}>{dateText(t.due)}</small>}
            <IconBtn
              title="Delete task"
              icon={Trash2}
              onClick={() => run(() => save({ tasks: tasks.filter((v) => v.id !== t.id) }))}
            />
          </div>
        ))
      ) : (
        <div className="homeEmpty">
          <div className="paperIcon">
            <ListChecks />
          </div>
          <strong>{tasks.length ? 'No matching tasks' : 'You’re all caught up'}</strong>
          <p>{tasks.length ? 'Try a different filter.' : 'Add a task to keep track of your next steps.'}</p>
        </div>
      )}
    </div>
  )
}

export function Home({ analytics = false }: { analytics?: boolean }) {
  const { db, open, owner, source, save, run, state, metaFor } = useApp()
  const hr = new Date().getHours()
  const greeting = hr < 12 ? 'Good morning' : hr < 18 ? 'Good afternoon' : 'Good evening'
  const create = () => open(source ? 'project' : 'import')
  if (analytics)
    return (
      <>
        <Title title="Analytics" />
        <Overview />
        <section className="panel">
          <div className="panelTitle">
            <h2>Project activity</h2>
          </div>
          <div className="tableWrap">
            <table>
              <thead>
                <tr>
                  <th>Project</th>
                  <th>Search versions</th>
                  <th>Saved</th>
                  <th>Skipped</th>
                </tr>
              </thead>
              <tbody>
                {db.projects.map((p) => (
                  <tr key={p.name} onClick={() => go(roleUrl(p.name))}>
                    <td>{p.name}</td>
                    <td>{p.version}</td>
                    <td>{p.saved.length}</td>
                    <td>{new Set(p.skipped).size}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!db.projects.length && (
            <p className="pad muted">Activity will appear here when you create a project.</p>
          )}
        </section>
      </>
    )
  return (
    <>
      <Title title={greeting + ', ' + owner.split(' ')[0]}>
        <Menu
          style="primary create"
          label={
            <>
              <Plus />
              Create
              <ChevronDown size={15} />
            </>
          }
        >
          <button onClick={create}>
            <FolderPlus />
            New project
          </button>
          <button onClick={() => open('sequence')}>
            <MailPlus />
            New sequence
          </button>
          <button onClick={() => open('task')}>
            <BellPlus />
            New task
          </button>
        </Menu>
      </Title>
      {!source && !state.dismissed && (
        <section className="welcome">
          <Landscape />
          <div className="welcomeText">
            <h2>Connect your people directory</h2>
            <p>Import a CSV to start searching for candidates.</p>
            <div className="row">
              <button className="primary" onClick={() => open('import')}>
                <FileUp />
                Import directory
              </button>
              <button className="plain" onClick={() => open('sources')}>
                View requirements <ArrowRight size={15} />
              </button>
            </div>
          </div>
          <IconBtn icon={X} title="Dismiss banner" onClick={() => run(() => save({ dismissed: true }))} />
        </section>
      )}
      <Overview />
      <div className="lower">
        <section className="panel recents">
          <div className="panelTitle">
            <h2>Recent projects</h2>
            <button className="link" onClick={() => go('projects')}>
              View all <ArrowRight size={14} />
            </button>
          </div>
          {db.projects.length ? (
            db.projects.slice(0, 5).map((p) => (
              <button className="recent" key={p.name} onClick={() => go(roleUrl(p.name))}>
                <Folder />
                <div className="grow clip">
                  {p.name}
                  <small>
                    {p.saved.length} shortlisted {metaFor(p.name).pinned ? ' · Pinned' : ''}
                  </small>
                </div>
                <ArrowRight />
              </button>
            ))
          ) : (
            <div className="homeEmpty">
              <div className="paperIcon folder">
                <Folder />
              </div>
              <strong>No recent projects</strong>
              <button className="link" onClick={create}>
                <Plus size={15} />
                Create a project
              </button>
            </div>
          )}
        </section>
        <Tasks />
      </div>
    </>
  )
}
