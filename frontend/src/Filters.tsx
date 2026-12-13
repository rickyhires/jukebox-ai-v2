import { useEffect, useState } from 'react'
import {
  ArrowDown,
  ArrowUp,
  BriefcaseBusiness,
  Building2,
  ChevronDown,
  Code2,
  GripVertical,
  MapPin,
  Plus,
  Search,
  Settings2,
  Tags,
  Trash2,
} from 'lucide-react'
import { api, split, useApp, type Plan, type Preference, type Rule, type Results } from './store'
import { Field, IconBtn, Menu, Modal } from './ui'

import { parts } from './planning'

const sections = [
  ['General', Settings2],
  ['Locations', MapPin],
  ['Job', BriefcaseBusiness],
  ['Company', Building2],
  ['Skills or keywords', Tags],
  ['Advanced', Code2],
] as const
type EditorProps = { plan: Plan; update: (p: Plan) => void; close: () => void }
export function Filters({ plan, update, close }: EditorProps) {
  const { db } = useApp()
  const rules = parts(plan)
  const [months, min] = useState(String(rules.find((r) => 'min_months' in r)?.min_months ?? ''))
  const [city, setCity] = useState(rules.find((r) => 'city' in r)?.city.join(', ') || '')
  const job = rules.find((r) => 'job' in r)?.job
  const [title, setTitle] = useState(job?.titles?.join(', ') || ''),
    [company, setCompany] = useState(job?.employers?.join(', ') || '')
  const [when, setWhen] = useState(job?.when || (job ? 'any' : 'current'))
  const [skills, setSkills] = useState(
    rules
      .filter((r) => 'tag' in r)
      .map((r) => r.tag)
      .join(', '),
  )
  const [contact, setContact] = useState(
    String(rules.find((r) => 'contact_allowed' in r)?.contact_allowed ?? ''),
  )
  // Preserve additional clauses, including repeated job, city or tenure constraints.
  const simple = ['city', 'job', 'min_months', 'contact_allowed']
  const extra = rules.filter((r, i) => {
    const key = Object.keys(r)[0]
    return key !== 'tag' && (!simple.includes(key) || rules.findIndex((v) => key in v) !== i)
  })
  const [advanced, setAdvanced] = useState(JSON.stringify(extra, null, 2))
  const [q, find] = useState('')
  const [active, setActive] = useState(0)
  const [count, setCount] = useState<string>('Checking…')
  const [valid, setValid] = useState(false)
  function build(): Plan {
    const rest = JSON.parse(advanced)
    if (!Array.isArray(rest)) throw Error('Use a JSON list for additional conditions.')
    const all: Rule[] = []
    if (months !== '') all.push({ min_months: Number(months) })
    if (contact) all.push({ contact_allowed: contact === 'true' })
    if (city.trim()) all.push({ city: split(city) })
    if (title.trim() || company.trim() || (job && !job.titles && !job.employers))
      all.push({
        job: {
          when,
          ...(title.trim() ? { titles: split(title) } : {}),
          ...(company.trim() ? { employers: split(company) } : {}),
        },
      })
    all.push(...split(skills).map((tag) => ({ tag })), ...rest)
    return { ...plan, require: all.length ? { all } : undefined }
  }
  useEffect(() => {
    let live = true
    setValid(false)
    setCount('Checking…')
    const timer = setTimeout(async () => {
      try {
        const data = await api<Pick<Results, 'counts'>>('counts', { snapshot: db.snapshot, plan: build() })
        if (live) {
          setCount(
            data.counts.retrieved.toLocaleString() +
              ' matches · ' +
              data.counts.unverified.toLocaleString() +
              ' unverified',
          )
          setValid(true)
        }
      } catch (e) {
        if (live) setCount((e as Error).message)
      }
    }, 250)
    return () => {
      clearTimeout(timer)
      live = false
    }
  }, [months, city, title, company, when, skills, contact, advanced])
  const options = (values: string[], s: string, fn: (v: string) => void) => (
    <div className="row wrap">
      {Array.from(new Set(values.filter(Boolean)))
        .slice(0, 40)
        .map((v) => (
          <button
            key={v}
            className={'chip ' + (split(s).includes(v) ? 'on' : '')}
            onClick={() =>
              fn((split(s).includes(v) ? split(s).filter((x) => x !== v) : [...split(s), v]).join(', '))
            }
          >
            {v}
          </button>
        ))}
    </div>
  )
  const fields = [
    ['Location', city, setCity, db.people.map((p) => p.city)],
    ['Job titles', title, setTitle, db.people.map((p) => p.title)],
    ['Employers', company, setCompany, db.people.map((p) => p.employer)],
    ['Required skills', skills, setSkills, db.people.flatMap((p) => p.tags)],
  ] as const
  const field = fields[active - 1]
  const used = [months || contact, city, title, company, skills, advanced !== '[]']
  return (
    <Modal title="Edit search filters" close={close} wide>
      <div className="filterEditor">
        <div className="filterNav">
          <div className="searchBox">
            <Search />
            <input placeholder="Search filters" value={q} onChange={(e) => find(e.target.value)} />
          </div>
          {sections.map(
            ([s, Icon], i) =>
              s.toLowerCase().includes(q.toLowerCase()) && (
                <button className={active === i ? 'selected' : ''} key={s} onClick={() => setActive(i)}>
                  <Icon />
                  {s}
                  {used[i] && <span className="dot end" />}
                </button>
              ),
          )}
        </div>
        <div className="pad stack">
          {active === 0 ? (
            <>
              <h3>General</h3>
              <Field label="Minimum experience (years)" hint="Overlapping employment months count once.">
                <input
                  type="number"
                  min={0}
                  step={0.5}
                  placeholder="Any"
                  value={months === '' ? '' : +(Number(months) / 12).toFixed(3)}
                  onChange={(e) =>
                    min(e.target.value === '' ? '' : String(Math.round(Number(e.target.value) * 12)))
                  }
                />
              </Field>
              <Field label="Contact permission">
                <select value={contact} onChange={(e) => setContact(e.target.value)}>
                  <option value="">Any</option>
                  <option value="true">Allowed only</option>
                  <option value="false">Blocked only</option>
                </select>
              </Field>
              <div className="subtle">
                Only people with confirmed requirements enter the results. Missing facts appear in a
                separate review list.
              </div>
            </>
          ) : active === 5 ? (
            <Field
              label="Additional conditions"
              hint="Keep Boolean groups or exclusions as a JSON array of rules."
            >
              <textarea rows={13} value={advanced} onChange={(e) => setAdvanced(e.target.value)} />
            </Field>
          ) : (
            <>
              <Field
                label={field[0]}
                hint={
                  active === 4
                    ? 'Require every skill. Separate skills with commas.'
                    : 'Match any of the comma-separated values.'
                }
              >
                <input
                  value={field[1]}
                  onChange={(e) => field[2](e.target.value)}
                  placeholder="Type a value or select below"
                />
              </Field>
              {(active === 2 || active === 3) && (
                <Field label="Employment period" hint="Title and employer must match the same job.">
                  <select value={when} onChange={(e) => setWhen(e.target.value)}>
                    <option value="current">Current</option>
                    <option value="past">Past</option>
                    <option value="any">Any</option>
                  </select>
                </Field>
              )}
              {options(field[3], field[1], field[2])}
            </>
          )}
        </div>
      </div>
      <footer>
        <small className="grow">{count}</small>
        <button
          className="plain"
          onClick={() => {
            min('')
            setCity('')
            setCompany('')
            setTitle('')
            setSkills('')
            setAdvanced('[]')
            setContact('')
          }}
        >
          Clear all
        </button>
        <button className="primary" disabled={!valid} onClick={() => update(build())}>
          Save changes
        </button>
      </footer>
    </Modal>
  )
}

export function Criteria({ plan, update, close }: EditorProps) {
  const { state, run, save } = useApp()
  const [list, set] = useState<Preference[]>(plan.preferences || [])
  const [preset, name] = useState(''),
    [saving, toggle] = useState(false)
  const move = (from: number, to: number) => {
    const next = [...list]
    next.splice(to, 0, ...next.splice(from, 1))
    set(next)
  }
  const change = (idx: number, delta: Partial<Preference>) =>
    set(list.map((v, i) => (i === idx ? { ...v, ...delta } : v)))
  const clean = list.map((p) => ({
    name: p.name.trim(),
    strong: split(p.strong.join(',')),
    ...(p.context?.join('').trim() ? { context: split(p.context.join(',')) } : {}),
    ...(p.partial?.join('').trim() ? { partial: split(p.partial.join(',')) } : {}),
  }))
  const valid =
    clean.every((p) => p.name && p.strong.length) &&
    new Set(clean.map((p) => p.name.toLowerCase())).size === list.length
  return (
    <Modal title="Ranking criteria" close={close}>
      <div className="modalBody stack">
        <div className="row wrap">
          <Menu
            side="left"
            label={
              <>
                Select preset <ChevronDown />
              </>
            }
          >
            {state.presets?.length ? (
              state.presets.map((p) => (
                <button key={p.name} onClick={() => set(p.list)}>
                  {p.name}
                </button>
              ))
            ) : (
              <p className="pad">No saved presets</p>
            )}
          </Menu>
          <button className="outline" disabled={!valid || !list.length} onClick={() => toggle(!saving)}>
            Save preset
          </button>
        </div>
        {saving && (
          <div className="row">
            <input placeholder="Preset name" value={preset} onChange={(e) => name(e.target.value)} />
            <button
              className="primary"
              disabled={!preset.trim() || !valid}
              onClick={() =>
                run(async () => {
                  await save({
                    presets: [
                      { name: preset, list: clean },
                      ...(state.presets || []).filter((p) => p.name !== preset),
                    ],
                  })
                  toggle(false)
                }, 'Preset saved')
              }
            >
              Save
            </button>
          </div>
        )}
        <p>Most important first. Each criterion looks for matching phrases in the same sentence.</p>
        {list.map((v, i) => (
          <div
            className="criterion"
            key={i}
            draggable
            onDragStart={(e) => e.dataTransfer.setData('text/plain', String(i))}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              const from = Number(e.dataTransfer.getData('text/plain'))
              if (list[from]) move(from, i)
            }}
          >
            <div className="row">
              <GripVertical />
              {i + 1}
              <input
                value={v.name}
                placeholder="Criterion name"
                onChange={(e) => change(i, { name: e.target.value })}
              />
              <IconBtn icon={ArrowUp} title="Move up" disabled={!i} onClick={() => move(i, i - 1)} />
              <IconBtn
                icon={ArrowDown}
                title="Move down"
                disabled={i === list.length - 1}
                onClick={() => move(i, i + 1)}
              />
              <IconBtn
                icon={Trash2}
                title="Delete criterion"
                onClick={() => set(list.filter((_, j) => j !== i))}
              />
            </div>
            <div className="criteriaGrid">
              {(['strong', 'partial', 'context'] as const).map((f) => (
                <Field
                  key={f}
                  label={
                    f === 'context' ? 'Context (all)' : f === 'strong' ? 'Strong (any)' : 'Partial (any)'
                  }
                >
                  <input
                    placeholder={f === 'strong' ? 'led, owned' : f === 'partial' ? 'assisted' : 'migration'}
                    value={v[f]?.join(',') || ''}
                    onChange={(e) => change(i, { [f]: e.target.value.split(',') })}
                  />
                </Field>
              ))}
            </div>
          </div>
        ))}
        <button className="outline" onClick={() => set([...list, { name: '', strong: [] }])}>
          <Plus />
          Add criterion
        </button>
      </div>
      <footer>
        <button className="outline" onClick={close}>
          Cancel
        </button>
        <button
          className="primary"
          disabled={!valid}
          onClick={() => update({ ...plan, preferences: clean })}
        >
          Update criteria
        </button>
      </footer>
    </Modal>
  )
}
