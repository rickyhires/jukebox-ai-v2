import { useState } from 'react'
import {
  Bell,
  Check,
  ChevronRight,
  Circle,
  CircleCheck,
  Database,
  FileUp,
  Folder,
  Mail,
  Plus,
  Search,
  Trash2,
} from 'lucide-react'
import { usePeoplePage, useApp, dateText, go, roleUrl, today, type Sequence } from './store'
import { Field, Modal, Title, Empty, IconBtn, Avatar } from './ui'
import Import, { Requirements } from './Import'

export function Popups() {
  const { modal, open, db, state, source, save, run, commit, refresh, owner, org, show, loading } = useApp()
  const [name, setName] = useState(modal === 'settings' ? owner : '')
  const [orgName, setOrg] = useState(org)
  const [model, setModel] = useState(state.model || '')
  const [date, setDate] = useState(today())
  const [q, setQ] = useState('')
  const lookup = usePeoplePage(modal === 'quick' ? db.snapshot : undefined, q)
  const close = () => open(null)
  const navigate = (url: string) => {
    close()
    go(url)
  }
  const match = (s: string) => s.toLowerCase().includes(q.toLowerCase())
  if (modal === 'import') return <Import />
  if (modal === 'sequence') return <SequenceEditor close={close} />
  if (modal === 'quick') {
    const people = lookup.data?.people.slice(0, 10) || []
    const projects = db.projects.filter((p) => match(p.name))
    const paths = ['Home', 'Projects', 'Sequences', 'Contacts', 'Analytics', 'Model lab'].filter(match)
    return (
      <Modal title="Quick search" close={close}>
        <div className="modalBody quickList">
          <div className="searchBox">
            <Search />
            <input
              autoFocus
              placeholder="Search projects, people, and pages…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          {projects.map((p) => (
            <button key={p.name} onClick={() => navigate(roleUrl(p.name))}>
              <Folder />
              {p.name}
              <small className="end">Project</small>
            </button>
          ))}
          {people.map((p) => (
            <button
              key={p.key}
              onClick={() => {
                close()
                show(p.key)
              }}
            >
              <Avatar name={p.name} />
              {p.name}
              <small className="end">{p.title}</small>
            </button>
          ))}
          {paths.map((s) => (
            <button key={s} onClick={() => navigate(s === 'Model lab' ? 'models' : s.toLowerCase())}>
              {s}
              <ChevronRight className="end" />
            </button>
          ))}
          {lookup.error && <p className="error">{lookup.error}</p>}
          {db.snapshot && !lookup.error && !lookup.data && <p>Searching…</p>}
          {(!db.snapshot || lookup.data) && !people.length && !projects.length && !paths.length && (
            <p>No results for “{q}”</p>
          )}
        </div>
      </Modal>
    )
  }
  if (modal === 'alerts') {
    const tasks = (state.tasks || []).filter((t) => t.due && t.due <= today() && !t.done)
    return (
      <Modal title="Notifications" close={close} small>
        <div className="modalBody">
          {tasks.length ? (
            tasks.map((t) => (
              <div className="statRow" key={t.id}>
                <Bell />
                {t.name}
                <small>{dateText(t.due)}</small>
              </div>
            ))
          ) : (
            <Empty icon={Bell} title="You’re up to date" detail="Task reminders will appear here." />
          )}
        </div>
      </Modal>
    )
  }
  if (modal === 'setup')
    return (
      <Modal title="Getting started" close={close} small>
        <div className="modalBody quickList">
          <button onClick={() => open('settings')}>
            <CircleCheck className="purple" />
            Set up your workspace
            <ChevronRight className="end" />
          </button>
          <button onClick={() => open(source ? 'sources' : 'import')}>
            {source ? <CircleCheck className="purple" /> : <Circle />}Import your directory
            <ChevronRight className="end" />
          </button>
          <button onClick={() => open(source ? 'project' : 'import')}>
            {db.projects.length ? <CircleCheck className="purple" /> : <Circle />}Create your first project
            <ChevronRight className="end" />
          </button>
        </div>
      </Modal>
    )
  if (modal === 'help')
    return (
      <Modal title="Help & support" close={close}>
        <div className="modalBody prose">
          <h3>Getting started</h3>
          <p>
            Import your directory, create a project, then describe the people you want to find. Review the
            suggested filters before running a search.
          </p>
          <h3>Finding people</h3>
          <p>
            Filters decide who qualifies. Criteria sort your matches using words in dated excerpts. Missing
            information is listed separately. Open a profile to see the underlying records.
          </p>
          <h3>Keyboard shortcuts</h3>
          <p>
            Ctrl or ⌘ + K opens quick search. Escape closes a dialog. Use the arrow buttons in a profile to
            review the next person.
          </p>
          <h3>Private workspace</h3>
          <p>
            Your projects, reviews and tasks are on this computer. Agent batches run on request. Sequences
            are drafts and cannot send messages.
          </p>
          <button className="outline" onClick={() => open('sources')}>
            Manage data sources
          </button>
        </div>
      </Modal>
    )
  if (modal === 'sources' || modal === 'integrations')
    return (
      <Modal title={modal === 'sources' ? 'Data sources' : 'Integrations'} close={close}>
        <div className="modalBody">
          <h3 className="row">
            <Database />
            Local directory
          </h3>
          <p>
            {source
              ? 'Switch between published snapshots. Each one has separate projects and shortlists.'
              : 'Connect your first directory to start searching.'}
          </p>
          {db.sources.map((s) => (
            <button
              key={s.id}
              className="statRow full"
              onClick={() =>
                run(async () => {
                  await refresh(s.id)
                  navigate('home')
                })
              }
            >
              <span>
                {s.name} · {s.revision}
              </span>
              <small>{s.date}</small>
              {s.id === source?.id && <Check className="purple" />}
            </button>
          ))}
          {modal === 'integrations' ? (
            <div className="prose">
              <h3>External services</h3>
              <p>
                Mailbox, calendar, ATS and hosted AI connections are unavailable in this local build. No
                credentials are required.
              </p>
            </div>
          ) : (
            <Requirements />
          )}
        </div>
        <footer>
          <button className="outline" onClick={close}>
            Close
          </button>
          <button className="primary" onClick={() => open('import')}>
            <FileUp />
            Import directory
          </button>
        </footer>
      </Modal>
    )

  const settings = modal === 'settings',
    task = modal === 'task'
  const title = settings ? 'Workspace settings' : task ? 'Add task' : 'New project'
  const submit = () =>
    run(
      async () => {
        if (!name.trim()) throw Error('Enter a name first.')
        if (settings) await save({ name: name.trim(), org: orgName.trim(), model })
        else if (task)
          await save({
            tasks: [
              { name: name.trim(), due: date, id: crypto.randomUUID(), done: false },
              ...(state.tasks || []),
            ],
          })
        else {
          await commit(name.trim(), { brief: name.trim() }, 0)
          go(roleUrl(name.trim()))
        }
        close()
      },
      settings ? 'Settings saved' : task ? 'Task created' : 'Project created',
    )
  return (
    <Modal title={title} close={close} small>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <div className="modalBody stack">
          <Field label={settings ? 'Your name' : task ? 'Task' : 'Project name'}>
            <input
              autoFocus
              required
              maxLength={120}
              placeholder={
                settings ? 'Full name' : task ? 'What needs to be done?' : 'e.g. Platform Engineer'
              }
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          {settings ? (
            <>
              <Field label="Workspace">
                <input required value={orgName} onChange={(e) => setOrg(e.target.value)} />
              </Field>
              <Field
                label="Passage ranking"
                hint="Local CPU models are optional. They only reorder ties within the same criteria."
              >
                <select value={model} onChange={(e) => setModel(e.target.value)}>
                  <option value="">Keyword matching</option>
                  {db.benchmark?.models
                    .filter((m) => m.key !== 'lexical' && db.benchmark?.available.includes(m.key))
                    .map((m) => (
                      <option key={m.key} value={m.key}>
                        {m.label} · local
                      </option>
                    ))}
                  {db.benchmark && (
                    <>
                      <option value="checked">Clause + attribution · local</option>
                      <option value="hybrid">Vocabulary hybrid · local</option>
                    </>
                  )}
                  {db.models.map((m) => (
                    <option value={m.id} key={m.id}>
                      {dateText(m.created)} · {m.id.slice(0, 8)} · nDCG{' '}
                      {m.metrics.learned_ndcg10.toFixed(3)}
                    </option>
                  ))}
                </select>
              </Field>
              <button className="outline" type="button" onClick={() => open('sources')}>
                <Database />
                Manage data sources
              </button>
            </>
          ) : task ? (
            <Field label="Reminder date">
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </Field>
          ) : (
            <div className="subtle">
              <Database /> {source?.name} · {db.total.toLocaleString()} profiles
            </div>
          )}
        </div>
        <footer>
          <button className="outline" type="button" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={!name.trim() || loading}>
            {settings ? 'Save changes' : task ? 'Add task' : 'Create project'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}

function SequenceEditor({ draft, close }: { draft?: Sequence; close: () => void }) {
  const { state, save, run, loading } = useApp()
  const [name, setName] = useState(draft?.name || '')
  const [steps, setSteps] = useState(draft?.steps || [{ subject: '', body: '', delay: 0 }])
  const update = (i: number, fields: Partial<Sequence['steps'][0]>) =>
    setSteps(steps.map((step, j) => (i === j ? { ...step, ...fields } : step)))
  function submit() {
    run(async () => {
      const item = { id: draft?.id || crypto.randomUUID(), name: name.trim(), steps }
      await save({ sequences: [item, ...(state.sequences || []).filter((s) => s.id !== item.id)] })
      close()
      go('sequences')
    }, 'Draft saved')
  }
  return (
    <Modal title={draft ? 'Edit sequence' : 'New sequence'} close={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <div className="modalBody stack">
          <Field label="Sequence name">
            <input
              required
              placeholder="e.g. Engineering outreach"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          {steps.map((s, i) => (
            <div className="panel pad stack" key={i}>
              <div className="row">
                <h3>Email {i + 1}</h3>
                {i > 0 && (
                  <>
                    <input
                      className="number"
                      type="number"
                      aria-label="Delay in days"
                      value={s.delay}
                      min={1}
                      onChange={(e) => update(i, { delay: Number(e.target.value) })}
                    />{' '}
                    days later
                    <div className="end">
                      <IconBtn
                        title="Remove step"
                        icon={Trash2}
                        onClick={() => setSteps(steps.filter((_, j) => j !== i))}
                      />
                    </div>
                  </>
                )}
              </div>
              <input
                required
                placeholder="Subject"
                aria-label="Subject"
                value={s.subject}
                onChange={(e) => update(i, { subject: e.target.value })}
              />
              <textarea
                rows={4}
                required
                placeholder="Write your message…"
                aria-label="Email body"
                value={s.body}
                onChange={(e) => update(i, { body: e.target.value })}
              />
            </div>
          ))}
          <button
            type="button"
            className="outline"
            onClick={() => setSteps([...steps, { subject: '', body: '', delay: 3 }])}
          >
            <Plus />
            Add follow-up
          </button>
          <small>Draft only. Saving does not schedule or send any messages.</small>
        </div>
        <footer>
          <button className="outline" type="button" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={loading || !name.trim()}>
            Save draft
          </button>
        </footer>
      </form>
    </Modal>
  )
}
export function Sequences() {
  const { state, open } = useApp()
  const [draft, edit] = useState<Sequence>()
  return (
    <>
      <Title title="Sequences">
        <button className="primary" onClick={() => open('sequence')}>
          <Plus />
          New sequence
        </button>
      </Title>
      <div className="panel">
        {state.sequences?.length ? (
          state.sequences.map((s) => (
            <button key={s.id} className="recent large" onClick={() => edit(s)}>
              <Mail />
              {s.name}
              <small>{s.steps.length} steps</small>
              <span className="chip end">Draft</span>
              <ChevronRight />
            </button>
          ))
        ) : (
          <Empty
            icon={Mail}
            title="Create your first sequence"
            detail="Write a series of outreach drafts and plan the timing between emails."
          >
            <button className="outline" onClick={() => open('sequence')}>
              Create sequence
            </button>
          </Empty>
        )}
      </div>
      {draft && <SequenceEditor draft={draft} close={() => edit(undefined)} />}
    </>
  )
}
