import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'

export type Person = {
  key: string
  name: string
  title: string
  employer: string
  city: string
  contact: boolean | null
  tags: string[]
  months: number
  complete: boolean
  evidence: number
}
export type Preference = { name: string; strong: string[]; context?: string[]; partial?: string[] }
export type Rule =
  | { all: Rule[] }
  | { any: Rule[] }
  | { not: Rule }
  | { job: { titles?: string[]; employers?: string[]; when?: string } }
  | { city: string[] }
  | { tag: string }
  | { min_months: number }
  | { contact_allowed: boolean }
export type Plan = { brief: string; require?: Rule; preferences?: Preference[] }
export type Project = {
  name: string
  version: number
  plan: Plan
  updated: string
  saved: string[]
  skipped: string[]
  history: { version: number; plan: Plan; date: string }[]
}
export type Passage = { key: string; job: string; source: string; observed: string; body: string }
export type Check = { rule: string; state: string; detail: string; refs: string[]; children: Check[] }
export type Match = {
  person: string
  checks: Check
  excerpt?: Passage
  preferences: { name: string; strength: string; citation?: Passage }[]
}
export type Results = {
  people: Person[]
  counts: Record<string, number>
  results: Match[]
  unverified: Record<string, Check>
  model_status: string
}
export type Task = { id: string; name: string; due: string; done: boolean }
export type Sequence = {
  id: string
  name: string
  steps: { subject: string; body: string; delay: number }[]
}
export type Meta = {
  pinned?: boolean
  intake?: string
  hidden?: string[]
  stars?: string[]
  notes?: Record<string, string>
  target?: number
}
export type State = {
  name?: string
  org?: string
  tasks?: Task[]
  sequences?: Sequence[]
  meta?: Record<string, Meta>
  model?: string
  presets?: { name: string; list: Preference[] }[]
  dismissed?: boolean
}
export type Scorecard = {
  key: string
  label: string
  ndcg10: number
  delta: number
  precision10: number
  p50_ms: number
  p95_ms: number
  ci: [number, number]
  wins: number
  losses: number
}
export type Benchmark = {
  run: string
  counts: { train: number; dev: number; test: number }
  pool_size: number
  champion: string
  available: string[]
  studies: { title: string; note: string; run: string; models: Scorecard[]; briefs: number; pool: number }[]
  models: Scorecard[]
  cost_usd: number
}
export type Workspace = {
  benchmark?: Benchmark
  owner: string
  revision: number
  state: State
  columns: string[]
  projects: Project[]
  people: Person[]
  total: number
  snapshot: string
  sources: { name: string; date: string; id: string; revision: string }[]
  events: { project: string; action: string; key: string; date: string }[]
  models: { id: string; created: string; metrics: { learned_ndcg10: number; lexical_ndcg10: number } }[]
}
export type Popup =
  | 'import'
  | 'quick'
  | 'project'
  | 'task'
  | 'settings'
  | 'help'
  | 'alerts'
  | 'integrations'
  | 'sequence'
  | 'setup'
  | 'sources'
  | null

export async function api<T>(route: string, data: object = {}): Promise<T> {
  const res = await fetch('/api/' + route, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Jukebox': 'workspace' },
    body: JSON.stringify(data),
  })
  const parsed = await res.json()
  if (!res.ok) throw Error(parsed.error || 'Request failed. Reload the page and try again.')
  return parsed
}
export type Cursor = [string | number, string]
type Page = { people: Person[]; next: Cursor | null }
export function usePeoplePage(snapshot: string | undefined, query: string, order = 'Name', after?: Cursor) {
  const [data, setData] = useState<Page>()
  const [error, setError] = useState('')
  useEffect(() => {
    setData(undefined)
    setError('')
    if (!snapshot) return
    let live = true
    const timer = window.setTimeout(
      () => {
        api<Page>('people', { snapshot, query, order, after })
          .then((page) => {
            if (live) setData(page)
          })
          .catch((e) => {
            if (live) setError(e.message)
          })
      },
      query ? 250 : 0,
    )
    return () => {
      live = false
      window.clearTimeout(timer)
    }
  }, [snapshot, query, order, after])
  return { data, error }
}
export const go = (route: string) => {
  location.hash = route
}
export const roleUrl = (name: string, section = 'search') =>
  'project/' + encodeURIComponent(name) + '/' + section
export const initials = (s: string) =>
  s
    .split(/\s+/)
    .map((w) => w[0])
    .slice(0, 2)
    .join('')
    .toUpperCase()
export const dateText = (value: string) =>
  new Date(value.length === 10 ? value + 'T12:00:00' : value).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })
export const today = () => {
  const now = new Date()
  return new Date(+now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}
export const split = (s: string) =>
  s
    .split(',')
    .map((v) => v.trim())
    .filter(Boolean)
export const years = (p: Person) =>
  !p.months && !p.complete
    ? 'Unknown'
    : Number((p.months / 12).toFixed(1)) + (p.complete ? '' : '+') + ' yrs'
export const metaKey = (snapshot: string, name: string) => JSON.stringify([snapshot, name])

function routePath() {
  try {
    return (location.hash.slice(1) || 'home').split('/').map(decodeURIComponent)
  } catch {
    return ['home']
  }
}
export function useWorkspace() {
  const [workspace, setWorkspace] = useState<Workspace>()
  const [error, setError] = useState('')
  const [route, setRoute] = useState(routePath)
  const [modal, open] = useState<Popup>(null)
  const [profile, setProfile] = useState<string[]>([])
  const [toast, setToast] = useState('')
  const [mobile, setMobile] = useState(false)
  const [collapsed, collapse] = useState(false)
  const timeout = useRef<number>(0)
  const [loading, setLoading] = useState(false)
  const notify = useCallback((msg: string) => {
    setToast(msg)
    clearTimeout(timeout.current)
    timeout.current = window.setTimeout(() => setToast(''), 3700)
  }, [])
  const refresh = useCallback(async (snapshot?: string) => {
    const data = await api<Workspace>('workspace', { snapshot })
    setWorkspace(data)
    if (data.snapshot) localStorage.setItem('directory', data.snapshot)
    setError('')
    return data
  }, [])
  useEffect(() => {
    refresh(localStorage.getItem('directory') || undefined).catch(() =>
      refresh().catch((e) => setError(e.message)),
    )
    const change = () => {
      setRoute(routePath())
      setMobile(false)
      open(null)
      setProfile([])
      window.scrollTo(0, 0)
    }
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        open('quick')
      }
      if (e.key === 'Escape') setMobile(false)
    }
    addEventListener('hashchange', change)
    addEventListener('keydown', key)
    return () => {
      removeEventListener('hashchange', change)
      removeEventListener('keydown', key)
    }
  }, [refresh])
  const db = workspace!
  const state = db?.state || {}
  const source = db?.sources.find((s) => s.id === db.snapshot)
  const project = route[0] === 'project' ? db?.projects.find((p) => p.name === route[1]) : undefined
  const metaFor = (name: string) => state.meta?.[metaKey(db.snapshot, name)] || {}
  const meta = metaFor(project?.name || '')
  const owner = state.name || db?.owner || 'Local owner'
  const org = state.org || 'My workspace'
  const run = async (fn: () => Promise<void>, message = '') => {
    setLoading(true)
    try {
      await fn()
      if (message) notify(message)
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Unable to complete action')
    } finally {
      setLoading(false)
    }
  }
  async function save(changes: Partial<State>) {
    const next = { ...state, ...changes }
    const result = await api<{ revision: number }>('state', { revision: db.revision, state: next })
    setWorkspace((prev) => prev && { ...prev, state: next, revision: result.revision })
  }
  const updateMeta = (changes: Meta, name = project!.name) =>
    save({ meta: { ...state.meta, [metaKey(db.snapshot, name)]: { ...metaFor(name), ...changes } } })
  const review = (keys: string[], action: string) =>
    run(
      async () => {
        await api('review', {
          snapshot: db.snapshot,
          project: project!.name,
          version: project!.version,
          keys,
          action,
        })
        await refresh(db.snapshot)
      },
      action === 'save'
        ? 'Added to shortlist'
        : action === 'remove'
          ? 'Removed from shortlist'
          : 'Skipped for this project',
    )
  async function commit(name: string, plan: Plan, expected: number) {
    await api('plan', { snapshot: db.snapshot, project: name, plan, expected })
    await refresh(db.snapshot)
  }
  const [matches, setMatches] = useState<{ snapshot: string; people: Person[] }>()
  const roster = useMemo(() => {
    const map = new Map(db?.people.map((p) => [p.key, p]))
    if (matches && matches.snapshot === db?.snapshot) {
      matches.people.forEach((p) => map.set(p.key, p))
    }
    return map
  }, [db?.people, db?.snapshot, matches])
  const person = (key: string) => roster.get(key)!
  const show = (key: string, keys = [key]) => setProfile([key, ...keys])
  return {
    db,
    ready: !!workspace,
    error,
    state,
    source,
    project,
    meta,
    metaFor,
    owner,
    org,
    route,
    modal,
    open,
    mobile,
    setMobile,
    collapsed,
    collapse,
    profile,
    setProfile,
    show,
    toast,
    notify,
    refresh,
    save,
    updateMeta,
    review,
    commit,
    run,
    loading,
    person,
    setMatches,
  }
}
export const Context = createContext<ReturnType<typeof useWorkspace>>(null!)
export const useApp = () => useContext(Context)
