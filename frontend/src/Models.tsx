import { useState } from 'react'
import { ArrowUpRight, Check, ChevronRight, Download, FlaskConical, Play } from 'lucide-react'
import { api, useApp, type Benchmark } from './store'
import { Title } from './ui'
import './models.css'

const example = [
  'Attended a workshop about leading a Kubernetes migration for a retail company.',
  'I owned the Kubernetes migration for a retail chain and directed the cutover.',
  'I assisted with a Kubernetes migration at a retail company.',
  'Another team led the Kubernetes migration for a retail company.',
]
type Trial = { baseline: number[]; ranked: number[] }

function Playground({ bench }: { bench: Benchmark }) {
  const { run, loading, save, state } = useApp()
  const [model, choose] = useState('hybrid')
  const [brief, edit] = useState('Find someone who led a Kubernetes migration for a retail company.')
  const [raw, change] = useState(example.join('\n'))
  const [result, set] = useState<Trial>()
  const names = new Map(bench.studies.flatMap((s) => s.models.map((m) => [m.key, m.label] as const)))
  const passages = raw
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
  const preview = () =>
    run(async () => {
      set(await api<Trial>('model-preview', { model, brief, passages }))
    })
  const selected = model === state.model
  return (
    <section className="panel labPad stack">
      <div className="row wrap">
        <h2>Try a ranking</h2>
        <div className="end row">
          <select
            aria-label="Preview model"
            disabled={loading}
            value={model}
            onChange={(e) => {
              choose(e.target.value)
              set(undefined)
            }}
          >
            {bench.available
              .filter((k) => k !== 'lexical' && names.has(k))
              .map((k) => (
                <option key={k} value={k}>
                  {names.get(k)}
                </option>
              ))}
          </select>
        </div>
      </div>
      <p>
        Compare excerpts on this device. This preview sends nothing to a model provider and saves no text.
      </p>
      <label>
        Role brief
        <input
          disabled={loading}
          maxLength={16000}
          value={brief}
          onChange={(e) => {
            edit(e.target.value)
            set(undefined)
          }}
        />
      </label>
      <label>
        Evidence · one excerpt per line
        <textarea
          rows={5}
          disabled={loading}
          value={raw}
          onChange={(e) => {
            change(e.target.value)
            set(undefined)
          }}
        />
      </label>
      <div className="row wrap">
        <button
          className="primary"
          disabled={loading || !brief.trim() || passages.length < 2 || passages.length > 10}
          onClick={preview}
        >
          <Play /> Compare rankings
        </button>
        <small>{passages.length} of 10 excerpts</small>
      </div>
      {result && (
        <div aria-live="polite">
          <h3>{names.get(model)} ranking</h3>
          {result.ranked.map((i, pos) => (
            <div key={i} className="trialResult">
              <span>{pos + 1}</span>
              <p>{passages[i]}</p>
              <small>Keyword rank {result.baseline.indexOf(i) + 1}</small>
            </div>
          ))}
        </div>
      )}
      <div className="labActivate row wrap">
        <div className="grow">
          <strong>Search ranking</strong>
          <p>Only changes the order of qualified profiles within the same preference group.</p>
        </div>
        <button
          className="outline"
          disabled={selected || loading}
          onClick={() => run(() => save({ model }), 'Search ranking updated')}
        >
          {selected ? (
            <>
              <Check /> Active
            </>
          ) : (
            <>
              Use for search <ChevronRight />
            </>
          )}
        </button>
      </div>
    </section>
  )
}

export function Models() {
  const { db, state, save, run, loading } = useApp()
  const [index, switchStudy] = useState(0)
  const b = db.benchmark
  if (!b) return <div className="panel labPad">No benchmark report installed.</div>
  const study = b.studies[index]
  const ordered = [...study.models].sort((a, c) => c.ndcg10 - a.ndcg10)
  const lead = ordered[0]
  const active = state.model || 'lexical'
  const name =
    b.studies.flatMap((s) => s.models).find((m) => m.key === active)?.label || 'Local training run'
  return (
    <div className="lab">
      <Title title="Model lab">
        <a className="outline" href="/benchmarks/evidence-1" download="Jukebox-evidence-1.html">
          <Download /> Save report
        </a>
        <a className="primary" target="_blank" rel="noreferrer" href="/benchmarks/evidence-1">
          Explore test cases <ArrowUpRight />
        </a>
      </Title>
      <div className="panel labBanner">
        <div className="row">
          <FlaskConical /> Fictional evidence · Reranking only
        </div>
        <h2>{lead.label}</h2>
        <p>
          Highest nDCG@10 in this study. Scores measure how well a model ranks the supplied passages for
          review.
        </p>
        <div className="labStats">
          <div>
            <small>nDCG@10</small>
            <strong>{lead.ndcg10.toFixed(4)}</strong>
          </div>
          <div>
            <small>Briefs</small>
            <strong>{study.briefs.toLocaleString()}</strong>
          </div>
          <div>
            <small>Passages</small>
            <strong>{(study.briefs * study.pool).toLocaleString()}</strong>
          </div>
          <div>
            <small>Median per pool</small>
            <strong>{lead.p50_ms.toFixed(2)} ms</strong>
          </div>
        </div>
      </div>
      <section className="panel labPad stack">
        <div className="row wrap">
          <h2>Model comparison</h2>
          <small className="end">Active · {name}</small>
        </div>
        <div className="labTabs">
          {b.studies.map((s, i) => (
            <button key={s.run} aria-pressed={i === index} onClick={() => switchStudy(i)}>
              {s.title}
            </button>
          ))}
        </div>
        <p>
          {study.note} Each brief has {study.pool} excerpts.
        </p>
        <div className="tableWrap">
          <table>
            <thead>
              <tr>
                <th>Ranker</th>
                <th>nDCG@10</th>
                <th>Precision@10</th>
                <th>Median</th>
                <th>p95</th>
                <th>Search</th>
              </tr>
            </thead>
            <tbody>
              {ordered.map((m) => (
                <tr key={m.key}>
                  <td>{m.label}</td>
                  <td>
                    <div className="row">
                      <div className="labBar">
                        <div style={{ width: 100 * m.ndcg10 + '%' }} />
                      </div>
                      {m.ndcg10.toFixed(4)}
                    </div>
                  </td>
                  <td>{(m.precision10 * 100).toFixed(1)}%</td>
                  <td>{m.p50_ms.toFixed(2)} ms</td>
                  <td>{m.p95_ms.toFixed(2)} ms</td>
                  <td>
                    {m.key === active ? (
                      <span className="row purple">
                        <Check /> Active
                      </span>
                    ) : b.available.includes(m.key) ? (
                      <button
                        disabled={loading}
                        className="outline compact"
                        onClick={() =>
                          run(
                            () => save({ model: m.key === 'lexical' ? '' : m.key }),
                            'Search ranking updated',
                          )
                        }
                      >
                        Use model
                      </button>
                    ) : (
                      <small>Benchmark only</small>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Higher nDCG means stronger evidence appeared earlier. Precision counts grades 2 and 3 in the top
          ten. Timings cover one warm pool on the test laptop. The generated study and independent challenge
          had different winners. Review the source evidence before acting.
        </p>
      </section>
      <Playground bench={b} />
    </div>
  )
}
