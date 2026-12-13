import { useState } from 'react'
import { Check, ChevronRight, CloudUpload, Download, FileText } from 'lucide-react'
import { api, today, useApp } from './store'
import { Field, Modal } from './ui'

const labels: Record<string, string> = {
  person: 'Person ID *',
  name: 'Display name',
  city: 'City',
  history_complete: 'History complete',
  contact_allowed: 'Contact allowed',
  tags: 'Skills',
  job: 'Job ID',
  employer: 'Company',
  started: 'Start date',
  ended: 'End date',
  current: 'Current role',
  evidence: 'Evidence ID',
  source: 'Source reference',
  observed: 'Observed on',
  body: 'Evidence text',
  title: 'Job title',
}
const aliases: Record<string, string> = {
  id: 'person',
  person_id: 'person',
  location: 'city',
  skills: 'tags',
  company: 'employer',
  job_id: 'job',
  job_title: 'title',
  start_date: 'started',
  end_date: 'ended',
  is_current: 'current',
  display_name: 'name',
  full_name: 'name',
}
type Stats = {
  people: number
  cities: number
  jobs: number
  evidence: number
  complete: number
  tags: number
  rows: number
  snapshot: string
}
export function Requirements() {
  const { db } = useApp()
  return (
    <div className="prose">
      <h3>File requirements</h3>
      <p>
        Use a UTF-8 CSV or TSV with headers. Choose a stable person ID and at least one searchable fact. Map
        your column names after upload.
      </p>
      <p>
        Separate skills with |. Supply job ID, title and employer together. Use YYYY-MM-DD dates, exclusive
        end dates, and yes, no or blank for flags. An excerpt needs its own ID, source, observation date and
        text.
      </p>
      <a
        className="link"
        href={'data:text/csv;charset=utf-8,' + encodeURIComponent(db.columns.join(',') + '\n')}
        download="directory-headers.csv"
      >
        <Download />
        Download CSV headers
      </a>
    </div>
  )
}
export default function Import() {
  const { open, db, refresh, notify } = useApp()
  const [step, setStep] = useState(0)
  const [file, setFile] = useState<File>()
  const [fields, setFields] = useState<{ headers: string[]; sample: string[] }>({ headers: [], sample: [] })
  const [mapping, map] = useState<Record<string, string>>({})
  const [name, setName] = useState(''),
    [date, setDate] = useState(today()),
    [revision, setRevision] = useState('1')
  const [error, fail] = useState(''),
    [busy, wait] = useState(false)
  const [stats, setStats] = useState<Stats>()
  const [approved, approve] = useState(false)
  async function act(fn: () => Promise<void>) {
    if (busy) return
    wait(true)
    fail('')
    try {
      await fn()
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  function select(file?: File) {
    if (!file) return
    act(async () => {
      // Only decode a sample for mapping. Keep large files backed by the browser's File object.
      const sample = file.slice(0, 512 * 1024)
      const content = new TextDecoder('utf-8', { fatal: true }).decode(await sample.arrayBuffer(), {
        stream: sample.size < file.size,
      })
      const headers = await api<typeof fields>('headers', { text: content })
      const matches: Record<string, string> = {}
      headers.headers.forEach((h) => {
        const key = h.toLowerCase().replace(/[ -]/g, '_')
        const col = aliases[key] || key
        if (db.columns.includes(col)) matches[col] = h
      })
      setFile(file)
      setName(file.name.replace(/\.[^.]+$/, ''))
      setFields(headers)
      map(matches)
      setStep(1)
    })
  }
  function submit() {
    act(async () => {
      if (!file) throw Error('Choose a directory file.')
      const options = { name, revision, date, mapping, publish: step === 2 }
      const response = await fetch('/api/import', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Jukebox': 'workspace',
          'X-Directory': encodeURIComponent(JSON.stringify(options)),
        },
        body: file,
      })
      const stats: Stats & { error?: string } = await response.json()
      if (!response.ok) throw Error(stats.error || 'Could not process this directory.')
      if (step === 1) {
        setStats(stats)
        setStep(2)
        approve(false)
      } else {
        await refresh(stats.snapshot)
        open(null)
        location.hash = 'projects'
        notify('Directory published locally')
      }
    })
  }
  return (
    <Modal
      title="Import directory"
      close={() => {
        if (!busy) open(null)
      }}
    >
      <div className="modalBody">
        <div className="steps">
          {['Choose file', 'Match fields', 'Review'].map((label, i) => (
            <span className={i === step ? 'purple' : ''} key={i}>
              {i > 0 && <ChevronRight />}
              {label}
            </span>
          ))}
        </div>
        {step === 0 ? (
          <>
            <label
              className="drop"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                select(e.dataTransfer.files[0])
              }}
            >
              <CloudUpload />
              <h3>Drop your directory here</h3>
              <p>CSV or TSV · UTF-8</p>
              <span className="outline">Choose file</span>
              <input
                type="file"
                aria-label="Choose directory file"
                accept=".csv,.tsv,.txt"
                disabled={busy}
                onChange={(e) => select(e.target.files?.[0])}
              />
            </label>
            <Requirements />
          </>
        ) : step === 1 ? (
          <>
            <div className="row purple">
              <FileText />
              {file?.name} ·{' '}
              {((file?.size || 0) / 1048576).toLocaleString(undefined, { maximumFractionDigits: 1 })} MB
            </div>
            <div className="fileSettings">
              <Field label="Directory name">
                <input value={name} onChange={(e) => setName(e.target.value)} />
              </Field>
              <Field label="Revision">
                <input value={revision} onChange={(e) => setRevision(e.target.value)} />
              </Field>
              <Field label="As of">
                <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </Field>
            </div>
            <p>Choose matching columns. Unmapped fields will be ignored.</p>
            <div className="mapping">
              {db.columns.map((c) => (
                <label key={c}>
                  {labels[c]}
                  <select
                    value={mapping[c] || ''}
                    onChange={(e) => {
                      const next = { ...mapping }
                      if (e.target.value) next[c] = e.target.value
                      else delete next[c]
                      map(next)
                    }}
                  >
                    <option value="">Don’t import</option>
                    {fields.headers.map((h) => (
                      <option key={h}>{h}</option>
                    ))}
                  </select>
                  <small>{fields.sample[fields.headers.indexOf(mapping[c])]}</small>
                </label>
              ))}
            </div>
          </>
        ) : (
          stats && (
            <>
              <h2>
                {name} · {revision}
              </h2>
              <p>
                {stats.rows.toLocaleString()} rows · {stats.people.toLocaleString()} unique people · {date}
              </p>
              {(
                [
                  ['Current jobs', stats.jobs],
                  ['Known cities', stats.cities],
                  ['Skill lists', stats.tags],
                  ['Complete histories', stats.complete],
                  ['Evidence excerpts', stats.evidence],
                ] as const
              ).map(([label, n]) => (
                <div className="statRow" key={label}>
                  {label}
                  <strong>{n.toLocaleString()}</strong>
                </div>
              ))}
              <label className="row consent">
                <input type="checkbox" checked={approved} onChange={(e) => approve(e.target.checked)} />I
                have permission to store and search this directory locally. Training and external sharing
                stay off.
              </label>
            </>
          )
        )}
        {busy && step > 0 && (
          <p role="status">
            Processing the full file locally. Large directories can take several minutes. Keep this window
            open.
          </p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
      <footer>
        <button
          className="outline"
          disabled={busy}
          onClick={() => {
            fail('')
            step ? setStep(step - 1) : open(null)
          }}
        >
          {step ? 'Back' : 'Cancel'}
        </button>
        {step > 0 && (
          <button
            className="primary"
            disabled={busy || !date || !revision || !name || !mapping.person || (step === 2 && !approved)}
            onClick={submit}
          >
            {busy ? (
              step === 2 ? (
                'Publishing…'
              ) : (
                'Checking…'
              )
            ) : step === 1 ? (
              'Review import'
            ) : (
              <>
                <Check />
                Publish directory
              </>
            )}
          </button>
        )}
      </footer>
    </Modal>
  )
}
