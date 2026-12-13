import { useEffect, useState } from 'react'
import {
  ArrowRight,
  ArrowUp,
  Bookmark,
  ChevronRight,
  Code2,
  Database,
  Ellipsis,
  FileText,
  Folder,
  FolderPlus,
  History,
  ListFilter,
  Paperclip,
  Pin,
  Plus,
  Search,
  SlidersHorizontal,
  Sparkles,
  UserRoundSearch,
} from 'lucide-react'
import {
  api,
  dateText,
  go,
  roleUrl,
  useApp,
  usePeoplePage,
  type Plan,
  type Results,
  type Rule,
} from './store'
import { Avatar, Empty, Field, IconBtn, Loader, Menu, Modal, Picker, Title } from './ui'
import { Listing, People } from './People'
import { Criteria, Filters } from './Filters'
import { booleanPlan, label, parts, proposal, type Vocabulary } from './planning'

export function Projects() {
  const { db, open, metaFor, run, updateMeta, source } = useApp()
  const [q, set] = useState(''),
    [group, filter] = useState('All projects')
  const items = db.projects.filter(
    (p) =>
      p.name.toLowerCase().includes(q.toLowerCase()) &&
      (group === 'All projects' || metaFor(p.name).pinned),
  )
  const create = () => open(source ? 'project' : 'import')
  return (
    <>
      <Title title="Projects">
        <button className="primary" onClick={create}>
          <Plus />
          New project
        </button>
      </Title>
      <div className="row spaced wrap">
        <div className="searchBox">
          <Search />
          <input placeholder="Search projects" value={q} onChange={(e) => set(e.target.value)} />
        </div>
        <Picker value={group} options={['All projects', 'Pinned']} onChange={filter} />
      </div>
      <section className="panel tableWrap">
        {items.length ? (
          <table>
            <thead>
              <tr>
                <th>Project</th>
                <th>Owner</th>
                <th>Shortlist</th>
                <th>Updated</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {items.map((p) => (
                <tr key={p.name}>
                  <td>
                    <a className="row" href={'#' + roleUrl(p.name)}>
                      <Folder className="purple" />
                      <strong>{p.name}</strong>
                    </a>
                  </td>
                  <td>You</td>
                  <td>{p.saved.length}</td>
                  <td>{dateText(p.updated)}</td>
                  <td>
                    <IconBtn
                      title="Pin project"
                      active={metaFor(p.name).pinned}
                      icon={Pin}
                      onClick={() => run(() => updateMeta({ pinned: !metaFor(p.name).pinned }, p.name))}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <Empty
            icon={FolderPlus}
            title={db.projects.length ? 'No matching projects' : 'Start your first project'}
            detail={
              source
                ? 'Organize searches, intake notes and shortlists by role.'
                : 'Import a directory to start searching for people.'
            }
          >
            <button className="primary" onClick={create}>
              {source ? 'New project' : 'Import directory'}
            </button>
          </Empty>
        )}
      </section>
    </>
  )
}
function Intake() {
  const { meta, updateMeta, project, run } = useApp()
  const [notes, set] = useState(meta.intake || '')
  return (
    <>
      <Title title="Intake" />
      <section className="panel pad stack">
        <h2>{project?.name}</h2>
        <Field
          label="Role brief and hiring notes"
          hint="Use these notes as a starting point in a new search."
        >
          <textarea
            rows={12}
            placeholder="What are the must-haves? What would make a candidate stand out?"
            value={notes}
            onChange={(e) => set(e.target.value)}
          />
        </Field>
        <div className="row">
          <button
            className="primary"
            onClick={() => run(() => updateMeta({ intake: notes }), 'Intake saved')}
          >
            Save notes
          </button>
          <button
            className="outline"
            onClick={() =>
              run(async () => {
                await updateMeta({ intake: notes })
                go(roleUrl(project!.name, 'from-intake'))
              })
            }
          >
            Use in search <ArrowRight />
          </button>
        </div>
      </section>
    </>
  )
}

function Insights({ results, refine }: { results: Results; refine: (rule: Rule) => void }) {
  const { person } = useApp()
  const people = results.results.map((m) => person(m.person)).filter(Boolean)
  return (
    <div className="stack">
      <p>
        Based on {people.length} returned profiles out of {results.counts.retrieved} matches. Select a value
        to preview a narrower search.
      </p>
      <div className="insights">
        {(['city', 'title', 'employer', 'tags'] as const).map((k) => {
          const values = new Map<string, number>()
          people.forEach((p) =>
            (k === 'tags' ? (p.tags.length ? p.tags : ['Unknown']) : [p[k] || 'Unknown']).forEach((val) =>
              values.set(val, (values.get(val) || 0) + 1),
            ),
          )
          return (
            <section className="panel pad" key={k}>
              <h3>
                {{ city: 'Locations', title: 'Current titles', employer: 'Companies', tags: 'Skills' }[k]}
              </h3>
              {[...values]
                .sort((a, b) => b[1] - a[1])
                .slice(0, 10)
                .map(([v, n]) => (
                  <button
                    key={v}
                    className="facet"
                    disabled={v === 'Unknown'}
                    onClick={() =>
                      refine(
                        k === 'tags'
                          ? { tag: v }
                          : k === 'city'
                            ? { city: [v] }
                            : { job: { when: 'current', [k === 'title' ? 'titles' : 'employers']: [v] } },
                      )
                    }
                  >
                    <span>{v}</span>
                    <div className="meter">
                      <div style={{ width: (100 * n) / people.length + '%' }} />
                    </div>
                    {n}
                  </button>
                ))}
            </section>
          )
        })}
      </div>
    </div>
  )
}

function SearchWork() {
  const {
    db,
    project: current,
    owner,
    route,
    meta,
    updateMeta,
    run,
    commit,
    source,
    loading,
    state,
    show,
    person,
    setMatches,
    notify,
  } = useApp()
  const project = current!
  const [agent, mode] = useState(route[2] === 'agent')
  const [target, setTarget] = useState(meta.target || 10)
  const [stage, setStage] = useState<'compose' | 'preview' | 'results'>(
    route[2] === 'results' ? 'results' : 'compose',
  )
  const [plan, setPlan] = useState<Plan>(project.plan)
  const [text, setText] = useState(route[2] === 'from-intake' ? meta.intake || '' : '')
  const [method, setMethod] = useState('Search')
  const [editor, setEditor] = useState('')
  const [tab, setTab] = useState('Results')
  const [data, setData] = useState<Results>()
  const [previewCounts, setPreviewCounts] = useState<Results['counts']>()
  const [err, fail] = useState('')
  const [version, setVersion] = useState(project.version)
  const [similar, setSimilar] = useState('')
  const [lookup, setLookup] = useState('')
  const seeds = usePeoplePage(method === 'Similar profile' ? db.snapshot : undefined, lookup)
  useEffect(() => {
    const restart = () => {
      setStage('compose')
      setSimilar('')
      setText('')
      setMethod('Search')
      mode(route[2] === 'agent')
    }
    addEventListener('restart-search', restart)
    return () => removeEventListener('restart-search', restart)
  }, [route])
  const url = (s: string) => roleUrl(project.name, s)
  const preview = (next: Plan) => {
    setPlan(next)
    setStage('preview')
    setEditor('')
    setTab('Results')
  }
  const changed = JSON.stringify(project.plan) !== JSON.stringify(plan)
  useEffect(() => {
    if (stage === 'compose') return
    let active = true
    setData(undefined)
    setPreviewCounts(undefined)
    fail('')
    const timer = window.setTimeout(
      () => {
        if (stage === 'preview') {
          api<Pick<Results, 'counts'>>('counts', { snapshot: db.snapshot, plan })
            .then((d) => {
              if (active) setPreviewCounts(d.counts)
            })
            .catch((e) => {
              if (active) fail(e.message)
            })
          return
        }
        api<Results>('search', {
          snapshot: db.snapshot,
          plan,
          model: state.model,
        })
          .then((d) => {
            if (active) {
              setMatches({ snapshot: db.snapshot, people: d.people })
              setData(d)
            }
          })
          .catch((e) => {
            if (active) fail(e.message)
          })
      },
      stage === 'preview' ? 300 : 0,
    )
    return () => {
      clearTimeout(timer)
      active = false
    }
  }, [stage, plan, db.snapshot, state.model, setMatches])
  const start = () =>
    run(async () => {
      if (changed) {
        await commit(project.name, plan, version)
        setVersion(version + 1)
      }
      if (agent) await updateMeta({ target })
      setStage('results')
    })
  const process = async () => {
    const brief = text.trim() || project.name
    try {
      if (method === 'Similar profile') {
        const p = seeds.data?.people.find((p) => p.key === similar)
        if (!p) throw Error('Choose a profile first.')
        const all: Rule[] = []
        if (p.title) all.push({ job: { titles: [p.title], when: 'current' } })
        if (p.city) all.push({ city: [p.city] })
        preview({
          brief: [p.title, ...p.tags].join(' ') || p.name,
          require: all.length ? { all } : undefined,
        })
      } else if (method === 'Boolean') preview(booleanPlan(brief))
      else
        await run(async () => {
          const vocab = await api<Vocabulary>('vocabulary', { snapshot: db.snapshot, brief })
          preview(proposal(brief, vocab))
        })
    } catch (e) {
      notify((e as Error).message)
    }
  }
  const update = (p: Plan) => {
    preview(p)
  }
  const rules = parts(plan),
    prefs = plan.preferences || []
  const ids =
    data?.results.map((m) => m.person).filter((k) => k !== similar && !meta.hidden?.includes(k)) || []
  const queue = ids
    .filter((k) => !project.saved.includes(k) && !project.skipped.includes(k))
    .slice(0, target)
  const access = agent ? queue : ids
  return (
    <>
      <div className="pageTitle">
        <div className="row">
          <h1>{project.name}</h1>
          <Menu title="Project actions" style="iconBtn" side="left" label={<Ellipsis />}>
            <button onClick={() => run(() => updateMeta({ pinned: !meta.pinned }))}>
              <Pin />
              {meta.pinned ? 'Unpin' : 'Pin'} project
            </button>
            <button onClick={() => setEditor('history')}>
              <History />
              Search history
            </button>
            <button onClick={() => go(url('intake'))}>
              <FileText />
              Intake notes
            </button>
          </Menu>
        </div>
        <button className="outline" onClick={() => go(url('shortlist'))}>
          <Bookmark />
          Shortlist <span className="pill">{project.saved.length}</span>
        </button>
      </div>
      {stage === 'compose' ? (
        <div className="projectGrid">
          <div className="stack">
            <div className="composer">
              <div className="composition">
                {method === 'Similar profile' ? (
                  <Field label="Find people similar to">
                    <input
                      value={lookup}
                      placeholder="Search by name, ID, skill or company"
                      onChange={(e) => {
                        setLookup(e.target.value)
                        setSimilar('')
                      }}
                    />
                    {seeds.error && <span className="error">{seeds.error}</span>}
                    <select value={similar} onChange={(e) => setSimilar(e.target.value)}>
                      <option value="">Choose a profile</option>
                      {seeds.data?.people.map((p) => (
                        <option key={p.key} value={p.key}>
                          {p.name} · {p.title || p.key}
                        </option>
                      ))}
                    </select>
                  </Field>
                ) : (
                  <textarea
                    value={text}
                    rows={5}
                    aria-label="Search brief"
                    placeholder={
                      method === 'Boolean'
                        ? 'Skills, e.g. Python AND (Go OR SQL)'
                        : method === 'Job description'
                          ? 'Paste a job description…'
                          : agent
                            ? 'Describe the role for your sourcing agent…'
                            : 'Describe who you’re looking for…'
                    }
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) process()
                    }}
                  />
                )}
                <div className="row">
                  <div className="segment">
                    <button
                      className={agent ? 'active' : ''}
                      onClick={() => {
                        mode(true)
                        setMethod('Search')
                        setSimilar('')
                      }}
                    >
                      <Sparkles />
                      Agent
                    </button>
                    <button className={!agent ? 'active' : ''} onClick={() => mode(false)}>
                      <Search />
                      Search
                    </button>
                  </div>
                  <label className="attach end" title="Attach a text brief">
                    <Paperclip />
                    <input
                      type="file"
                      accept=".txt,.md"
                      onChange={async (e) => {
                        const f = e.target.files?.[0]
                        if (f) {
                          setMethod('Job description')
                          setSimilar('')
                          setText(await f.text())
                        }
                      }}
                    />
                  </label>
                  <button
                    aria-label="Preview search"
                    className="primary submit"
                    disabled={loading || (method === 'Similar profile' ? !similar : !text.trim())}
                    onClick={process}
                  >
                    <ArrowUp />
                  </button>
                </div>
              </div>
              <div className="methods">
                {agent ? (
                  <>
                    <Database />
                    Local directory · On-demand batches only
                  </>
                ) : (
                  <>
                    {(
                      [
                        ['Similar profile', UserRoundSearch],
                        ['Job description', FileText],
                        ['Boolean', Code2],
                      ] as const
                    ).map(([name, Icon]) => (
                      <button
                        className={method === name ? 'purple' : ''}
                        key={name}
                        onClick={() => {
                          setMethod(name === method ? 'Search' : name)
                          setSimilar('')
                        }}
                      >
                        <Icon />
                        {name}
                      </button>
                    ))}
                    <button
                      onClick={() => {
                        setPlan({ brief: text || project.name })
                        setEditor('filters')
                      }}
                    >
                      <SlidersHorizontal />
                      Manual
                    </button>
                  </>
                )}
              </div>
            </div>
            {agent && (
              <Field
                label="Maximum new leads per batch"
                hint="Each run omits saved, skipped and hidden profiles. No automatic outreach."
              >
                <input
                  type="number"
                  min={1}
                  max={200}
                  value={target}
                  onChange={(e) => setTarget(Math.min(200, Math.max(1, Number(e.target.value))))}
                />
              </Field>
            )}
            <h3>Continue searching</h3>
            <button className="suggestion" onClick={() => preview(project.plan)}>
              <History />
              <span className="clip">{project.plan.brief}</span>
              <small className="end">v{project.version}</small>
              <ArrowRight />
            </button>
            {meta.intake && (
              <button className="suggestion" onClick={() => setText(meta.intake!)}>
                <FileText />
                Use intake notes
                <ArrowRight className="end" />
              </button>
            )}
            <h3>Try a search</h3>
            {Array.from(
              new Set(
                db.people
                  .map((p) => [p.title || p.tags[0], p.city].filter(Boolean).join(' in '))
                  .filter(Boolean),
              ),
            )
              .slice(0, 3)
              .map((s) => (
                <button
                  className="suggestion"
                  key={s}
                  onClick={() => {
                    setMethod('Search')
                    setSimilar('')
                    setText(s)
                  }}
                >
                  <Search />
                  {s}
                  <ArrowUp className="end" />
                </button>
              ))}
          </div>
          <div className="stack">
            <section className="panel pad projectConfig">
              <h3>Project details</h3>
              <div className="statRow">
                Owner{' '}
                <span className="row">
                  <Avatar name={owner} />
                  {owner}
                </span>
              </div>
              <div className="statRow">
                Visibility <span>Private</span>
              </div>
              <div className="statRow">
                Directory <strong>{source?.name}</strong>
              </div>
              <div className="statRow">
                As of <span>{source?.date}</span>
              </div>
              <div className="statRow">
                Intake{' '}
                <button className="link" onClick={() => go(url('intake'))}>
                  {meta.intake ? 'View notes' : 'Add notes'}
                </button>
              </div>
            </section>
            <section className="panel pad">
              <button className="row full" onClick={() => go(url('shortlist'))}>
                <h3>Shortlist · {project.saved.length}</h3>
                <ChevronRight className="end" />
              </button>
              {!project.saved.length ? (
                <p className="muted">Saved profiles will appear here.</p>
              ) : (
                project.saved.slice(0, 4).map((k) => (
                  <button className="recent" key={k} onClick={() => show(k)}>
                    <Avatar name={person(k).name} />
                    {person(k).name}
                  </button>
                ))
              )}
            </section>
          </div>
        </div>
      ) : stage === 'preview' ? (
        <section className="preview stack">
          <textarea
            aria-label="Edit brief"
            value={plan.brief}
            rows={3}
            onChange={(e) => setPlan({ ...plan, brief: e.target.value })}
          />
          <p>
            Check the proposed filters and criteria before running. Editing the brief changes keyword
            retrieval only.
          </p>
          <div className="previewBlock">
            <div className="row">
              <ListFilter />
              <strong>Filters</strong>
              <small>
                {previewCounts
                  ? previewCounts.retrieved.toLocaleString() +
                    ' matches · ' +
                    previewCounts.unverified.toLocaleString() +
                    ' unverified'
                  : 'Checking…'}
              </small>
              <button className="link end" onClick={() => setEditor('filters')}>
                Edit filters
              </button>
            </div>
            <div className="row wrap">
              {rules.length ? (
                rules.map((r, i) => (
                  <span className="chip" key={i}>
                    {label(r)}
                  </span>
                ))
              ) : (
                <small>Keyword search only</small>
              )}
            </div>
          </div>
          <div className="previewBlock">
            <div className="row">
              <Sparkles />
              <strong>Criteria</strong>
              <button className="link end" onClick={() => setEditor('criteria')}>
                Edit criteria
              </button>
            </div>
            <div className="row wrap">
              {prefs.length ? (
                prefs.map((p, i) => (
                  <span className="chip" key={i}>
                    {i + 1}. {p.name}
                  </span>
                ))
              ) : (
                <small>Add preferences to rank your matches</small>
              )}
            </div>
          </div>
          {err && <p className="error">{err}</p>}
          <div className="row right">
            <button
              className="plain"
              onClick={() => {
                setStage('compose')
                setSimilar('')
                setMethod('Search')
              }}
            >
              Reset search
            </button>
            <button className="primary" onClick={start} disabled={loading || !previewCounts || !!err}>
              {agent ? 'Run batch' : 'Run search'}
            </button>
          </div>
        </section>
      ) : (
        <>
          <div className="searchBar">
            <button onClick={() => preview(plan)}>
              <Search />
              <span className="clip">{plan.brief}</span>
            </button>
            <button onClick={() => setEditor('filters')}>
              <ListFilter />
              Filters <span className="pill">{rules.length}</span>
            </button>
            <button onClick={() => setEditor('criteria')}>
              <Sparkles />
              Criteria <span className="pill">{prefs.length}</span>
            </button>
            <button
              onClick={() => {
                setStage('compose')
                setSimilar('')
                setMethod('Search')
              }}
            >
              <Plus />
              New search
            </button>
          </div>
          {err ? (
            <p className="error">{err}</p>
          ) : !data ? (
            <Loader />
          ) : (
            <>
              <div className="tabs">
                {['Results', 'Insights', 'Unverified'].map((t) => (
                  <button key={t} onClick={() => setTab(t)} className={tab === t ? 'chosen' : ''}>
                    {t}
                    {t === 'Unverified' ? ' · ' + data.counts.unverified : ''}
                  </button>
                ))}
                <small className="end">
                  {data.counts.retrieved.toLocaleString()} matches · v{project.version}
                </small>
              </div>
              {agent && (
                <p className="subtle">
                  Agent batch · {queue.length} new profiles · maximum {target}
                </p>
              )}
              {data.counts.retrieved > data.counts.pooled && (
                <p>
                  Showing the first {data.counts.pooled} matches. Refine your filters to narrow the pool.
                </p>
              )}
              {tab === 'Unverified' && data.counts.unverified > Object.keys(data.unverified).length && (
                <p>
                  Showing {Object.keys(data.unverified).length} unverified profiles. Refine your filters to
                  narrow the list.
                </p>
              )}
              {state.model && (
                <p>
                  {db.benchmark?.studies.flatMap((s) => s.models).find((m) => m.key === state.model)
                    ?.label || 'Passage model'}{' '}
                  · {data.model_status.replaceAll('_', ' ')} · {data.counts.model_assessed} profiles
                  assessed
                </p>
              )}
              {tab === 'Insights' ? (
                <Insights
                  results={data}
                  refine={(r) => preview({ ...plan, require: { all: [...rules, r] } })}
                />
              ) : tab === 'Results' ? (
                <Listing key="matches" type="confirmed" ids={access} matches={data.results} />
              ) : (
                <Listing
                  key="unknown"
                  type="unknown"
                  ids={Object.keys(data.unverified)}
                  missing={data.unverified}
                />
              )}
            </>
          )}
        </>
      )}
      {editor === 'filters' && <Filters plan={plan} update={update} close={() => setEditor('')} />}
      {editor === 'criteria' && <Criteria plan={plan} update={update} close={() => setEditor('')} />}
      {editor === 'history' && (
        <Modal title="Search history" close={() => setEditor('')}>
          <div className="modalBody">
            {project.history.map((v) => (
              <button className="recent" key={v.version} onClick={() => preview(v.plan)}>
                <span className="chip">v{v.version}</span>
                <span className="grow clip">{v.plan.brief}</span>
                <small>{dateText(v.date)}</small>
                <ChevronRight />
              </button>
            ))}
            <p>Select a version to preview it. Running a changed plan creates a new version.</p>
          </div>
        </Modal>
      )}
    </>
  )
}
export function ProjectPage() {
  const { route } = useApp()
  return route[2] === 'shortlist' ? <People /> : route[2] === 'intake' ? <Intake /> : <SearchWork />
}
