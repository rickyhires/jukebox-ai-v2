import { createRoot } from 'react-dom/client'
import { useEffect } from 'react'
import {
  Bell,
  FlaskConical,
  ChartNoAxesCombined,
  ChevronRight,
  ChevronsUpDown,
  CircleHelp,
  Database,
  Folder,
  FolderOpen,
  House,
  Inbox,
  Mail,
  Menu as MenuIcon,
  PanelLeft,
  Plus,
  Search,
  Settings2,
  Sparkles,
  Unplug,
  UsersRound,
  X,
  type LucideIcon,
} from 'lucide-react'
import { Context, go, initials, roleUrl, useApp, useWorkspace } from './store'
import { IconBtn, Loader } from './ui'
import { Models } from './Models'
import { Home } from './Home'
import { Projects, ProjectPage } from './Project'
import { People, Profile } from './People'
import { Popups, Sequences } from './Popups'
import '@fontsource-variable/inter'
import './style.css'

const links: [string, string, LucideIcon][] = [
  ['home', 'Home', House],
  ['projects', 'Projects', Folder],
  ['sequences', 'Sequences', Mail],
  ['contacts', 'Contacts', UsersRound],
  ['analytics', 'Analytics', ChartNoAxesCombined],
  ['models', 'Model lab', FlaskConical],
]
function Navigation() {
  const {
    db,
    mobile,
    setMobile,
    route,
    project,
    open,
    owner,
    org,
    collapsed,
    collapse,
    metaFor,
    source,
    state,
  } = useApp()
  const pinned = db.projects.filter((p) => metaFor(p.name).pinned)
  const progress = source ? (db.projects.length ? 3 : 2) : 1
  return (
    <>
      {mobile && <div className="scrim" onClick={() => setMobile(false)} />}
      <aside className={mobile ? 'mobileOpen' : ''}>
        <div className="brand">
          <button aria-label="Jukebox home" onClick={() => go('home')}>
            <img src="/mark.svg" alt="" />
            Jukebox
          </button>
          <div className="end desktop">
            <IconBtn icon={PanelLeft} title="Toggle sidebar" onClick={() => collapse(!collapsed)} />
          </div>
          <div className="end mobile">
            <IconBtn icon={X} title="Close menu" onClick={() => setMobile(false)} />
          </div>
        </div>
        <button className="quick" onClick={() => open('quick')} title="Quick search">
          <Search />
          <span>Quick search</span>
          <kbd>Ctrl K</kbd>
        </button>
        <nav>
          {links.map(([url, name, Icon]) => (
            <a
              href={'#' + url}
              key={url}
              title={name}
              className={route[0] === url ? 'selected' : ''}
              onClick={() => setMobile(false)}
            >
              <Icon />
              <span>{name}</span>
            </a>
          ))}
        </nav>
        <div className="sideScroll">
          {project && (
            <nav className="subnav">
              <div className="eyebrow">Current project</div>
              <a href={'#' + roleUrl(project.name)}>
                <FolderOpen />
                <strong className="clip">{project.name}</strong>
              </a>
              {(
                [
                  ['agent', 'Agent', Sparkles],
                  ['search', 'New search', Search],
                  ['intake', 'Intake', Inbox],
                  ['shortlist', 'Shortlist', UsersRound],
                ] as const
              ).map(([url, name, Icon]) => (
                <a
                  key={url}
                  onClick={() => {
                    setMobile(false)
                    if (route[2] === url) window.dispatchEvent(new Event('restart-search'))
                  }}
                  className={route[2] === url ? 'selected' : ''}
                  title={name}
                  href={'#' + roleUrl(project.name, url)}
                >
                  <Icon />
                  <span>{name}</span>
                  {url === 'shortlist' && <small className="end">{project.saved.length}</small>}
                </a>
              ))}
            </nav>
          )}
          <nav className="subnav">
            <div className="eyebrow">
              Pinned projects{' '}
              <IconBtn
                title="New project"
                icon={Plus}
                onClick={() => open(source ? 'project' : 'import')}
              />
            </div>
            {pinned.map((p) => (
              <a href={'#' + roleUrl(p.name)} title={p.name} key={p.name}>
                <Folder />
                <span className="clip">{p.name}</span>
              </a>
            ))}
            {!pinned.length && (
              <button
                className="soft"
                title="Create project"
                onClick={() => open(source ? 'project' : 'import')}
              >
                <Plus />
                <span>Create project</span>
              </button>
            )}
          </nav>
        </div>
        {progress < 3 && !state.dismissed && (
          <button className="setupCard" onClick={() => open('setup')}>
            <div className="row">
              <strong>Getting started</strong>
              <small className="end">{progress}/3</small>
            </div>
            <div className="meter">
              <div style={{ width: (progress / 3) * 100 + '%' }} />
            </div>
          </button>
        )}
        <nav className="foot">
          <button title="Data sources" onClick={() => open('sources')}>
            <Database />
            <span>Data sources</span>
          </button>
          <button title="Integrations" onClick={() => open('integrations')}>
            <Unplug />
            <span>Integrations</span>
          </button>
          <button title="Help & support" onClick={() => open('help')}>
            <CircleHelp />
            <span>Help & support</span>
          </button>
        </nav>
        <button title="Workspace settings" className="account" onClick={() => open('settings')}>
          <div className="avatar">{initials(owner)}</div>
          <div className="grow clip">
            {owner}
            <small>{org}</small>
          </div>
          <ChevronsUpDown />
        </button>
      </aside>
    </>
  )
}
function Content() {
  const { route, project, open, setMobile, collapsed, collapse, modal, profile, db, loading } = useApp()
  const page = route[0]
  const heading = page === 'project' ? 'Projects' : links.find((l) => l[0] === page)?.[1] || 'Home'
  useEffect(() => {
    document.title = (project?.name || heading) + ' · Jukebox'
  }, [heading, project?.name])
  return (
    <div className={'shell ' + (collapsed ? 'collapsed' : '')}>
      <Navigation />
      <main>
        <header className="topbar">
          <div className="mobile">
            <IconBtn icon={MenuIcon} title="Open menu" onClick={() => setMobile(true)} />
            <img className="mobileBrand" src="/mark.svg" alt="Jukebox" />
          </div>
          {collapsed && (
            <div className="desktop">
              <IconBtn icon={PanelLeft} title="Expand sidebar" onClick={() => collapse(false)} />
            </div>
          )}
          {project ? (
            <>
              <a href="#projects">Projects</a>
              <ChevronRight size={14} />
              <span className="clip">{project.name}</span>
            </>
          ) : (
            <span>{heading}</span>
          )}
          <div className="row end">
            <IconBtn title="Notifications" icon={Bell} onClick={() => open('alerts')} />
            <IconBtn title="Settings" icon={Settings2} onClick={() => open('settings')} />
          </div>
        </header>
        {loading && <div className="busy" />}
        <div className={'content ' + (page === 'project' ? 'roleContent' : '')} key={db.snapshot}>
          {page === 'project' && project ? (
            <ProjectPage key={project.name + route[2]} />
          ) : page === 'projects' || page === 'project' ? (
            <Projects />
          ) : page === 'sequences' ? (
            <Sequences />
          ) : page === 'models' ? (
            <Models />
          ) : page === 'contacts' ? (
            <People />
          ) : (
            <Home analytics={page === 'analytics'} />
          )}
        </div>
      </main>
      {modal && <Popups key={modal} />}
      {profile.length > 0 && <Profile key={profile[0]} />}
    </div>
  )
}

function App() {
  const app = useWorkspace()
  return (
    <Context.Provider value={app}>
      {app.error ? (
        <div className="center loading">
          {app.error}
          <button className="primary" onClick={() => location.reload()}>
            Retry
          </button>
        </div>
      ) : app.ready ? (
        <Content />
      ) : (
        <Loader />
      )}
      {app.toast && <Toast />}
    </Context.Provider>
  )
}
function Toast() {
  const { toast } = useApp()
  useEffect(() => {
    const el = document.createElement('div')
    el.className = 'toast'
    el.setAttribute('role', 'status')
    el.innerText = toast
    ;([...document.querySelectorAll('dialog[open]')].pop() || document.body).append(el)
    return () => el.remove()
  }, [toast])
  return null
}
createRoot(document.getElementById('root')!).render(<App />)
