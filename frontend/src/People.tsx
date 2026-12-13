import { useEffect, useState } from 'react'
import {
  Bookmark,
  BookmarkCheck,
  BriefcaseBusiness,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Download,
  Eye,
  EyeOff,
  FileUp,
  List,
  MapPin,
  Maximize2,
  Minimize2,
  Search,
  Star,
  Table2,
  UserRoundSearch,
  UsersRound,
} from 'lucide-react'
import {
  api,
  usePeoplePage,
  type Cursor,
  dateText,
  useApp,
  years,
  type Check as RuleCheck,
  type Match,
  type Passage,
  type Person,
} from './store'
import { Avatar, Empty, IconBtn, Loader, Modal, Picker, Title } from './ui'

function Evidence({ p }: { p: Passage }) {
  return (
    <blockquote>
      {p.body}
      <small>
        {p.source} · {dateText(p.observed)} · {p.key}
      </small>
    </blockquote>
  )
}
export function Checks({ check }: { check: RuleCheck }) {
  return check.children.length ? (
    <>
      {check.children.map((c, i) => (
        <Checks key={i} check={c} />
      ))}
    </>
  ) : (
    <div className="statRow">
      <span>
        {check.rule.replace('_', ' ')} {check.detail && '· ' + check.detail}
      </span>
      <span className={'badge ' + check.state}>{check.state}</span>
    </div>
  )
}
export function Profile() {
  const { db, profile, setProfile, project, review, meta, updateMeta, run, source, loading } = useApp()
  const [key, ...keys] = profile
  const [data, setData] = useState<{
    summary: Person
    jobs: {
      key: string
      title: string
      employer: string
      started: string
      ended: string
      current: boolean
    }[]
    passages: Passage[]
  }>()
  const [err, setErr] = useState('')
  const [note, setNote] = useState(meta.notes?.[key] || '')
  const [full, setFull] = useState(false)
  const idx = keys.indexOf(key)
  const p = data?.summary
  useEffect(() => {
    api<typeof data>('person', { snapshot: db.snapshot, key })
      .then(setData)
      .catch((e) => setErr(e.message))
  }, [key, db.snapshot])
  const saved = project?.saved.includes(key)
  return (
    <Modal title="Profile" close={() => setProfile([])} side={!full} wide={full}>
      <div className="modalBody stack">
        <div className="row">
          <IconBtn
            title="Previous profile"
            icon={ChevronLeft}
            disabled={idx < 1}
            onClick={() => setProfile([keys[idx - 1], ...keys])}
          />
          <span>
            {idx + 1} of {keys.length}
          </span>
          <IconBtn
            title="Next profile"
            icon={ChevronRight}
            disabled={idx >= keys.length - 1}
            onClick={() => setProfile([keys[idx + 1], ...keys])}
          />
          <div className="end">
            <IconBtn
              title={full ? 'Side panel' : 'Full profile'}
              icon={full ? Minimize2 : Maximize2}
              onClick={() => setFull(!full)}
            />
          </div>
        </div>
        {err ? (
          <p className="error">{err || 'Profile unavailable'}</p>
        ) : !data || !p ? (
          <Loader />
        ) : (
          <>
            <div className="personTitle">
              <Avatar name={p.name} />
              <div>
                <h2>{p.name}</h2>
                {[p.title, p.employer, p.city].filter(Boolean).join(' · ')}
              </div>
            </div>
            <div className="row wrap">
              <span className="chip">{years(p)} experience</span>
              {p.contact !== true && (
                <span className="badge unknown">
                  {p.contact === false ? 'Do not contact' : 'Contact permission unknown'}
                </span>
              )}
            </div>
            {!!p.tags.length && (
              <div className="row wrap">
                {p.tags.map((t) => (
                  <span key={t} className="tag">
                    {t}
                  </span>
                ))}
              </div>
            )}
            <h3>Experience</h3>
            {data.jobs.map((j) => (
              <div className="job" key={j.key}>
                <BriefcaseBusiness />
                <div>
                  <strong>{j.title}</strong>
                  <p>{j.employer}</p>
                  <small>
                    {j.started || 'Unknown start'} – {j.current ? 'Present' : j.ended || 'Unknown end'} ·{' '}
                    {j.key}
                  </small>
                  {data.passages
                    .filter((pa) => pa.job === j.key)
                    .map((pa) => (
                      <Evidence key={pa.key} p={pa} />
                    ))}
                </div>
              </div>
            ))}
            {!data.jobs.length && <p>No job history supplied.</p>}
            {data.passages
              .filter((pa) => !pa.job)
              .map((pa) => (
                <Evidence key={pa.key} p={pa} />
              ))}
            <small>
              {source?.name} · As of {source?.date} · {key}
            </small>
            {project && (
              <>
                <h3>Project notes</h3>
                <textarea
                  rows={3}
                  placeholder="Add a private note…"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
                <button
                  className="outline"
                  disabled={loading}
                  onClick={() =>
                    run(() => updateMeta({ notes: { ...meta.notes, [key]: note } }), 'Note saved')
                  }
                >
                  Save note
                </button>
              </>
            )}
          </>
        )}
      </div>
      {project && p && data && (
        <footer>
          <button className="outline" disabled={loading} onClick={() => review([key], 'skip')}>
            Skip
          </button>
          <button
            className="primary"
            disabled={loading}
            onClick={() => review([key], saved ? 'remove' : 'save')}
          >
            {saved ? <BookmarkCheck /> : <Bookmark />}
            {saved ? 'Remove from shortlist' : 'Shortlist'}
          </button>
        </footer>
      )}
    </Modal>
  )
}

function exportList(people: Person[]) {
  const rows = people.map((p) => [p.key, p.name, p.title, p.employer, p.city, p.tags.join('|')])
  const text = [['person', 'name', 'title', 'employer', 'city', 'tags'], ...rows]
    .map((row) =>
      row.map((v) => '"' + (v || '').replace(/^(?=\s*[=+@-])/, "'").replaceAll('"', '""') + '"').join(','),
    )
    .join('\r\n')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv' }))
  a.download = 'shortlist.csv'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 5000)
}

export function People() {
  const { db, project, source, open, meta, person } = useApp()
  const [group, set] = useState(project ? 'All saved' : 'All profiles')
  const [confirm, setConfirm] = useState(false)
  const keys = project
    ? group === 'Hidden'
      ? meta.hidden || []
      : project.saved.filter((k) => group !== 'Starred' || meta.stars?.includes(k))
    : db.people
        .filter((p) => group === 'All profiles' || db.projects.some((r) => r.saved.includes(p.key)))
        .map((p) => p.key)
  const visible = keys.filter((key) => person(key))
  const allowed = visible.map(person).filter((p) => p.contact === true)
  return (
    <>
      <Title title={project ? 'Shortlist' : 'Contacts'}>
        <Picker
          value={group}
          onChange={set}
          options={project ? ['All saved', 'Starred', 'Hidden'] : ['All profiles', 'Shortlisted']}
        />
        {project && group !== 'Hidden' ? (
          <button className="outline" onClick={() => setConfirm(true)} disabled={!visible.length}>
            <Download />
            Export
          </button>
        ) : (
          !project && (
            <button className="primary" onClick={() => open('import')}>
              <FileUp />
              Import
            </button>
          )
        )}
      </Title>
      {source ? (
        <Listing
          key={group}
          ids={visible}
          remote={!project && group === 'All profiles'}
          type={group === 'Hidden' ? 'hidden' : project ? 'saved' : 'contacts'}
        />
      ) : (
        <div className="panel">
          <Empty
            icon={UsersRound}
            title="Connect your directory"
            detail="Your imported profiles will appear here."
          >
            <button className="primary" onClick={() => open('import')}>
              Import directory
            </button>
          </Empty>
        </div>
      )}
      {confirm && (
        <Modal title="Export shortlist" close={() => setConfirm(false)} small>
          <div className="modalBody stack">
            <p>
              Export all {allowed.length} permitted profiles in {group.toLowerCase()} as a CSV with ID,
              name, title, employer, city and skills. {visible.length - allowed.length} excluded because
              contact permission is blocked or unknown.
            </p>
            <p className="muted">
              This includes all pages in this group. No notes or contact details are included.
            </p>
          </div>
          <footer>
            <button className="outline" onClick={() => setConfirm(false)}>
              Cancel
            </button>
            <button
              className="primary"
              disabled={!allowed.length}
              onClick={() => {
                exportList(allowed)
                setConfirm(false)
              }}
            >
              Download CSV
            </button>
          </footer>
        </Modal>
      )}
    </>
  )
}

type Props = {
  ids: string[]
  remote?: boolean
  matches?: Match[]
  missing?: Record<string, RuleCheck>
  type: 'confirmed' | 'unknown' | 'hidden' | 'saved' | 'contacts'
}
export function Listing({ ids, matches, missing, type, remote }: Props) {
  const { db, project, person: cached, show, review, meta, updateMeta, run, loading } = useApp()
  const [q, setQ] = useState(''),
    [page, setPage] = useState(0),
    [table, setTable] = useState(type !== 'confirmed' && window.innerWidth > 670)
  const [selected, set] = useState<string[]>([])
  const [order, sort] = useState(matches ? 'Best match' : 'Name')
  const [cursors, setCursors] = useState<Cursor[]>([])
  const remotePage = usePeoplePage(remote ? db.snapshot : undefined, q, order, cursors[page - 1])
  const people = new Map(remotePage.data?.people.map((p) => [p.key, p]))
  const person = (key: string) => (remote ? people.get(key)! : cached(key))
  const keys = remote
    ? [...people.keys()]
    : ids.filter((k) => {
        const p = person(k)
        return (
          p &&
          [p.name, p.key, p.title, p.city, p.employer, ...p.tags]
            .join(' ')
            .toLowerCase()
            .includes(q.toLowerCase())
        )
      })
  if (!remote && order === 'Name') keys.sort((a, b) => person(a).name.localeCompare(person(b).name))
  if (!remote && order === 'Experience') keys.sort((a, b) => person(b).months - person(a).months)
  const current = remote ? page : Math.min(page, Math.max(0, Math.ceil(keys.length / 15) - 1))
  const slice = remote ? keys : keys.slice(current * 15, (current + 1) * 15)
  const checked = selected.filter((k) => (remote ? keys : ids).includes(k)),
    all = slice.length > 0 && slice.every((k) => checked.includes(k))
  const toggle = (list: string[], v: string) =>
    list.includes(v) ? list.filter((k) => k !== v) : [...list, v]
  const allowed = type === 'confirmed' || type === 'saved'
  const selectAll = () =>
    set(all ? checked.filter((k) => !slice.includes(k)) : [...new Set([...checked, ...slice])])
  const action = (p: Person) => {
    const saved = project?.saved.includes(p.key)
    return (
      <div className="row actions">
        {type === 'saved' && (
          <IconBtn
            title="Star profile"
            icon={Star}
            active={meta.stars?.includes(p.key)}
            onClick={() => run(() => updateMeta({ stars: toggle(meta.stars || [], p.key) }))}
          />
        )}
        {(type === 'confirmed' || type === 'hidden') && (
          <IconBtn
            title={type === 'hidden' ? 'Unhide profile' : 'Hide in this project'}
            icon={type === 'hidden' ? Eye : EyeOff}
            onClick={() => run(() => updateMeta({ hidden: toggle(meta.hidden || [], p.key) }))}
          />
        )}
        {allowed && (
          <IconBtn
            title={saved ? 'Remove from shortlist' : 'Shortlist'}
            icon={saved ? BookmarkCheck : Bookmark}
            active={saved}
            disabled={loading}
            onClick={() => review([p.key], saved ? 'remove' : 'save')}
          />
        )}
        <IconBtn title="Open profile" icon={ChevronRight} onClick={() => show(p.key, keys)} />
      </div>
    )
  }
  const identity = (p: Person) => (
    <button className="identity" onClick={() => show(p.key, keys)}>
      <Avatar name={p.name} />
      <span>
        <strong>{p.name}</strong>
        <small>{[p.title, p.employer].filter(Boolean).join(' · ') || p.key}</small>
        {p.contact === false && <small className="warn">Do not contact</small>}
      </span>
    </button>
  )
  const checkbox = (key: string) => (
    <input
      type="checkbox"
      checked={checked.includes(key)}
      aria-label={'Select ' + person(key).name}
      onChange={() => set(toggle(checked, key))}
    />
  )
  const signals = (m?: Match) => (
    <div className="row wrap">
      {m?.preferences.map((s) => (
        <span className={'badge ' + s.strength} key={s.name} title={s.citation?.body}>
          {s.name} · {s.strength}
        </span>
      ))}
    </div>
  )
  return (
    <div className="panel results">
      <div className="toolbar">
        <input
          aria-label="Select this page"
          type="checkbox"
          onChange={selectAll}
          checked={all}
          disabled={!slice.length}
        />
        <strong>
          {checked.length
            ? checked.length + ' selected'
            : remote && q
              ? 'Matches'
              : (remote ? db.total : keys.length).toLocaleString() + ' profiles'}
        </strong>
        <div className="segment">
          <IconBtn title="Card view" icon={List} active={!table} onClick={() => setTable(false)} />
          <IconBtn title="Table view" icon={Table2} active={table} onClick={() => setTable(true)} />
        </div>
        <button
          className="plain"
          disabled={!keys.length}
          onClick={() => {
            const reviewKeys = checked.length ? checked : keys
            show(reviewKeys[0], reviewKeys)
          }}
        >
          Review
        </button>
        {!!checked.length && allowed && (
          <button
            className="primary compact"
            disabled={loading}
            onClick={() => {
              review(checked, type === 'saved' ? 'remove' : 'save')
              set([])
            }}
          >
            {type === 'saved' ? 'Remove' : 'Shortlist'}
          </button>
        )}
        <div className="grow" />
        <div className="searchBox">
          <Search />
          <input
            placeholder="Find profile"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setCursors([])
              setPage(0)
            }}
          />
        </div>
        <Picker
          value={order}
          options={matches ? ['Best match', 'Name', 'Experience'] : ['Name', 'Experience']}
          onChange={(s) => {
            sort(s)
            setCursors([])
            setPage(0)
          }}
        />
        <div className="row">
          <IconBtn
            icon={ChevronLeft}
            title="Previous page"
            disabled={!current}
            onClick={() => setPage(current - 1)}
          />
          <small>
            {keys.length
              ? (current * 15 + 1).toLocaleString() + '–' + (current * 15 + slice.length).toLocaleString()
              : '0'}
            {(!remote || !q) && ' of ' + (remote ? db.total : keys.length).toLocaleString()}
          </small>
          <IconBtn
            icon={ChevronRight}
            title="Next page"
            disabled={remote ? !remotePage.data?.next : (current + 1) * 15 >= keys.length}
            onClick={() => {
              if (remote && remotePage.data?.next)
                setCursors([...cursors.slice(0, page), remotePage.data.next])
              setPage(current + 1)
            }}
          />
        </div>
      </div>
      {remote && remotePage.error ? (
        <p className="error">{remotePage.error}</p>
      ) : remote && !remotePage.data ? (
        <Loader />
      ) : !keys.length ? (
        <Empty
          icon={UserRoundSearch}
          title={type === 'saved' ? 'No saved profiles here' : 'No profiles found'}
          detail={
            type === 'saved'
              ? 'Shortlist people from your search to review them here.'
              : 'Try changing your search or filters.'
          }
        />
      ) : table ? (
        <div className="tableWrap">
          <table>
            <thead>
              <tr>
                <th />
                <th>Profile</th>
                <th>Location</th>
                <th>Experience</th>
                <th>{missing ? 'Needs review' : matches ? 'Criteria' : 'Skills'}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {slice.map((k) => {
                const p = person(k)
                return (
                  <tr key={k}>
                    <td>{checkbox(k)}</td>
                    <td>{identity(p)}</td>
                    <td>{p.city || '—'}</td>
                    <td>{years(p)}</td>
                    <td>
                      {missing ? (
                        <Checks check={missing[k]} />
                      ) : matches ? (
                        signals(matches.find((m) => m.person === k))
                      ) : (
                        p.tags.join(', ')
                      )}
                    </td>
                    <td>{action(p)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : (
        slice.map((k) => {
          const p = person(k),
            m = matches?.find((m) => m.person === k)
          return (
            <article key={k} className="candidate">
              <div className="row">
                {checkbox(k)}
                {identity(p)}
                <div className="end">{action(p)}</div>
              </div>
              <div className="stack">
                <div className="row wrap muted">
                  <MapPin />
                  {p.city || 'Unknown location'}
                  <CalendarDays />
                  {years(p)}{' '}
                  {p.tags.map((t) => (
                    <span key={t} className="tag">
                      {t}
                    </span>
                  ))}
                </div>
                {signals(m)}
                {m?.excerpt && <Evidence p={m.excerpt} />}
                {m && (
                  <details>
                    <summary>Why this match?</summary>
                    <Checks check={m.checks} />
                    {m.preferences.map(
                      (s) =>
                        s.citation && (
                          <div key={s.name}>
                            <strong>{s.name}</strong>
                            <Evidence p={s.citation} />
                          </div>
                        ),
                    )}
                  </details>
                )}
                {missing && <Checks check={missing[k]} />}
              </div>
            </article>
          )
        })
      )}
    </div>
  )
}
