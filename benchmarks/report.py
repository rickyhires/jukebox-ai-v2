"""Create an offline, printable Jukebox report from one complete synthetic evaluation."""
import base64
from hashlib import sha256
from html import escape
import json
from pathlib import Path


def _change(delta):
    value = round(delta, 4)
    color = "gain" if value > 0 else "loss" if value < 0 else ""
    return f'<b class="{color}">{value:+.4f}</b>'


def _scorecard(summary):
    baseline, *challengers = summary["models"]
    selected = next(m for m in summary["models"] if m["key"] == summary["champion"])
    entries = []
    for model in (baseline, *challengers):
        score = model["ndcg10"]
        reference = model is baseline
        highlight = model is selected
        label = escape(model["label"])
        mark = '<span class="selected">Selected on dev</span>' if highlight else ""
        interval = "Reference" if reference else (
            f'{_change(model["delta"])} <small>[{model["ci"][0]:+.4f}, {model["ci"][1]:+.4f}]</small>'
        )
        entries.append(f"""
        <tr class="{'highlight' if highlight else ''}">
          <th scope="row">{label} {mark}</th>
          <td><div class="meter"><i><i style="width:{score*100:.3f}%"></i></i><b>{score:.4f}</b></div></td>
          <td>{interval}</td>
          <td>{model["precision10"]:.1%}</td><td>{model["mrr"]:.4f}</td>
          <td>{model["p50_ms"]:.3f}</td><td>{model["p95_ms"]:.3f}</td>
        </tr>""")

    counts = summary["counts"]
    cost = summary["cost_usd"]
    paid = f"${cost:,.2f}" if cost == 0 or cost >= 0.01 else f"${cost:.6f}"
    return f"""
    <div class="line eyebrow"><span class="pill">Synthetic data</span> Held-out test · Reranking only</div>
    <h1>Evidence ranking</h1>
    <p class="subtitle">Each model orders the same {summary["pool_size"]} fictional passages per hiring brief.
      Scores measure passage relevance within that pool. They do not establish real-world hiring quality.</p>
    <div class="banner">
      <div class="wave" aria-hidden="true">{_wave()}</div>
      <div class="line chosen"><span>Selected on development data</span><b>{escape(selected["label"])}</b></div>
      <div class="numbers">
        <div><span>Test nDCG@10</span><strong>{selected["ndcg10"]:.4f}</strong></div>
        <div><span>Change from baseline</span><strong>{selected["delta"]:+.4f}</strong></div>
        <div><span>Test briefs</span><strong>{counts["test"]:,}</strong></div>
        <div><span>Test passages</span><strong>{counts["test"] * summary["pool_size"]:,}</strong></div>
        <div><span>Evaluation API spend</span><strong>{paid}</strong></div>
      </div>
    </div>
    <section id="scores">
      <div class="line between"><h2>Model comparison</h2><a href="#methods">How to read the scores ↓</a></div>
      <div class="box scroll">
        <table class="summary">
          <thead><tr><th scope="col">Model</th><th scope="col">nDCG@10</th>
            <th scope="col">Change · 95% CI</th><th scope="col">Precision@10</th>
            <th scope="col">MRR</th><th scope="col">p50 · ms</th><th scope="col">p95 · ms</th></tr></thead>
          <tbody>{''.join(entries)}</tbody>
        </table>
      </div>
      <p class="note">Changes are absolute nDCG@10 differences from {escape(baseline["label"])}.
        Times cover one pool after warm-up. API spend excludes local compute and training.</p>
    </section>"""


def _wave():
    # The mark uses a short equalizer. Extend that motif across the scorecard.
    heights = (6, 14, 26, 36, 52, 44, 22, 14, 25, 44, 59, 86, 101, 87, 71, 48, 26,
               17, 38, 77, 120, 158, 123, 98, 65, 33, 26, 40, 60, 86, 70, 43, 28, 11)
    return "".join(f'<i style="height:{n}px"></i>' for n in heights)


def _methods(summary):
    counts = summary["counts"]
    return f"""
    <section id="methods">
      <h2>Method &amp; provenance</h2>
      <dl class="methods">
        <div><dt>How the labels work</dt><dd>0 means insufficient evidence, 1 partial, 2 relevant and
          3 full. The strongest evidence shows ownership of the requested work with the specified tool
          in the preferred setting.</dd></div>
        <div><dt>Test design</dt><dd>Each passage represents a different fictional person. Templates
          and vocabulary recur across splits. A model can learn those patterns and still struggle with
          real prose. Human review on independently collected examples remains necessary.</dd></div>
        <div><dt>nDCG@10</dt><dd>This rewards higher grades near the top. For the first ten results,
          sum (2<sup>grade</sup> − 1) / log₂(rank + 1) and divide by the ideal sum. Higher is better.</dd></div>
        <div><dt>Precision@10 and MRR</dt><dd>Grades 2 and 3 count as relevant. Precision is the share
          of relevant passages in the first ten. Mean reciprocal rank averages 1 / first relevant rank,
          with zero when the pool has no relevant result.</dd></div>
        <div><dt>Uncertainty</dt><dd>Each interval uses a paired bootstrap over role families.
          Families are resampled together for both models. Intervals describe variation within this
          synthetic collection. The same generator supplies all three splits.</dd></div>
        <div><dt>Runtime and scope</dt><dd>p50 is the median and p95 the 95th percentile of warm pool
          times. Cold starts, directory retrieval and browser rendering are outside the timing.
          The test excludes end-to-end sourcing and comparisons with other products.</dd></div>
      </dl>
      <div class="record box">
        <div><b>Split sizes</b><span>{counts["train"]:,} training · {counts["dev"]:,} development · {counts["test"]:,} test briefs</span></div>
        <div><b>Run</b><code>{escape(summary["run"])}</code></div>
        <div><b>Created</b><code>{escape(summary["created_utc"])}</code></div>
        <div><b>Dataset SHA-256</b><code>{escape(summary["dataset_sha256"])}</code></div>
      </div>
    </section>"""


def _comparison(summary, studies):
    columns = [("Generated test", summary)] + [(s["title"], s["summary"]) for s in studies]
    scores = [{m["key"]: m["ndcg10"] for m in s["models"]} for _, s in columns]
    labels = {m["key"]: m["label"] for _, s in columns for m in s["models"]}
    headings = "".join(f'<th scope="col">{escape(title)}<small>{s["counts"]["test"]} briefs · '
                       f'{s["pool_size"]} passages each</small></th>' for title, s in columns)
    options = "".join(f'<option>{escape(title)}</option>' for title, _ in columns)
    rows = []
    for key, label in labels.items():
        cells = []
        for scoreset in scores:
            if key not in scoreset:
                cells.append('<td>—</td>')
                continue
            value = scoreset[key]
            score = f'<b class="gain">{value:.4f}</b>' if value == max(scoreset.values()) else f'{value:.4f}'
            cells.append(f'<td>{score}</td>')
        rows.append(f'<tr><th scope="row">{escape(label)}</th>{"".join(cells)}</tr>')
    return f"""
    <section id="studies">
      <h2>How well do the results transfer?</h2>
      <p>Keyword overlap won the first independently written challenge. We then combined keyword matching
         with the neural model and tested the frozen hybrid on fresh examples. It led that smaller test.
         All labels are synthetic. No recruiter or competing product supplied scores.</p>
      <div class="box scroll">
        <table style="min-width:820px"><thead><tr><th scope="col">nDCG@10</th>{headings}</tr></thead>
        <tbody>{"".join(rows)}</tbody></table>
      </div>
      <p class="note">Compare models within each column. The two smaller studies use separate AI-authored
        examples. Regression reuses the generated test after results were known. A dash means the model
        was absent from that run. The strongest score in each column is in bold.</p>
      <label class="line screen">Explore a study <select id="study">{options}</select></label>
    </section>"""


def render(summary, details, destination, *, studies=None):
    """Write the complete report. All assets and all supplied scores stay in the file."""
    cases = list(details)
    models = summary["models"]
    keys = {m["key"] for m in models}
    pool = summary["pool_size"]
    if len(keys) != len(models) or summary["champion"] not in keys:
        raise ValueError("Expected distinct models and a selected model.")
    if not cases or len(cases) != summary["counts"]["test"] or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Supply each held-out brief exactly once.")
    order = list(range(pool))
    for case in cases:
        if len(case["rows"]) != pool or set(case["models"]) != keys:
            raise ValueError(f"Incomplete results for {case['id']}.")
        for result in case["models"].values():
            if sorted(result["order"]) != order or len(result["scores"]) != pool:
                raise ValueError(f"Invalid ranking for {case['id']}.")
    # Prevent a passage containing HTML from closing the data script. JS creates text nodes only.
    payload = {"summary": summary, "details": cases}
    if studies:
        payload["studies"] = studies
    data = json.dumps(payload, ensure_ascii=False,
                      allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    output = Path(destination)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as file:
        file.write(f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src {SCRIPT_HASH}; base-uri 'none'; form-action 'none'">
<title>Jukebox · Evidence ranking · {escape(summary["run"])}</title>
<style>{_STYLE}</style>
</head>
<body>
<header><div class="page line between">
  <div class="line brand">
    <svg width="29" height="29" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="#7524de"/>
      <path d="M7 15v4m6-10v15m6-18v15m6-9v4" stroke="white" stroke-width="3.6" stroke-linecap="round"/>
    </svg>
    Jukebox <span>Model lab</span>
  </div>
  <div class="line screen">
    <button id="export">Save data</button>
    <button id="print" class="primary">Print / PDF</button>
  </div>
</div></header>
<main class="page">
{_scorecard(summary)}
{_comparison(summary, studies) if studies else ""}
{_EXPLORER}
{_methods(summary)}
</main>
<script type="application/json" id="data">""")
        file.write(data)
        file.write(f"</script>\n<script>{_SCRIPT}</script>\n</body>\n</html>\n")
    return output


_EXPLORER = """
<noscript>Enable JavaScript to compare individual results and export the test data.</noscript>
<section id="analysis" hidden>
  <div class="line between">
    <h2>Where rankings changed</h2>
    <label class="line screen">Compare <select id="model" aria-label="Comparison model"></select></label>
  </div>
  <p id="comparison"></p>
  <div class="charts">
    <div class="box panel">
      <h3>Change by role family</h3>
      <p class="note">Brief count and mean nDCG@10 change. Select a family to see its briefs.</p>
      <div id="families"></div>
    </div>
    <div class="box panel">
      <h3>Change by brief</h3>
      <p class="note">Each bar counts briefs in a 0.05-wide interval. Hover to see the count.</p>
      <div id="distribution" role="img"></div>
      <div class="axis" aria-hidden="true"><span>−1.0</span><span>−0.5</span><span>0</span><span>+0.5</span><span>+1.0</span></div>
      <div class="outcomes" id="outcomes"></div>
    </div>
  </div>
</section>
<section id="explorer" class="screen" hidden>
  <div class="line between">
    <h2>Explore test briefs</h2><button id="reset">Clear filters</button>
  </div>
  <div class="filters">
    <input type="search" id="find" aria-label="Search all briefs, passages and IDs" placeholder="Search briefs, passages or IDs">
    <select id="family" aria-label="Role family"></select>
    <select id="outcome" aria-label="Change in nDCG">
      <option value="all">All outcomes</option><option value="1">Wins</option>
      <option value="-1">Regressions</option><option value="0">Ties</option>
    </select>
    <select id="sort" aria-label="Brief ordering">
      <option value="id">Brief ID</option><option value="asc">Largest drops first</option>
      <option value="desc">Largest gains first</option>
    </select>
  </div>
  <div class="box">
    <div class="pager line between">
      <select aria-label="Choose a test brief" id="brief"></select>
      <div class="line">
        <span id="total" role="status"></span>
        <button id="prev" aria-label="Previous brief">←</button>
        <button id="next" aria-label="Next brief">→</button>
      </div>
    </div>
    <div id="example">
      <div class="panel">
        <h3 id="question"></h3>
        <p id="caseScores"></p>
        <div class="line between">
          <label class="line">Order by <select id="by"></select></label>
          <button id="more"></button>
        </div>
      </div>
      <div class="scroll">
        <table class="passages">
          <thead><tr>
            <th>Grade</th><th>Evidence passage</th><th id="baseLabel"></th><th id="testLabel"></th>
          </tr></thead>
          <tbody id="ranking"></tbody>
        </table>
      </div>
      <p class="panel note">Each model column shows rank, then raw score. Scores use model-specific scales.
        Grades are the synthetic relevance labels. Grades 2 and 3 count as relevant.</p>
    </div>
  </div>
</section>
"""


_SCRIPT = r"""
'use strict'
const el = id => document.getElementById(id)
const original = JSON.parse(el('data').textContent)
let details, baseline, choices, titles
const n = value => value.toLocaleString('en-US')
const delta = value => (value > 0 ? '+' : '') + value.toFixed(4)
const outcome = value => Math.abs(value) < 1e-12 ? 0 : Math.sign(value)
const node = (tag, text, cls) => {
  const item = document.createElement(tag)
  if (text != null) item.textContent = text
  if (cls) item.className = cls
  return item
}
const options = (id, pairs) => el(id).replaceChildren(...pairs.map(([value,label]) => new Option(label, value)))
const model = () => choices[el('model').selectedIndex]
const gap = c => c.models[model().key].ndcg10 - c.models[baseline.key].ndcg10
const color = value => value > 0 ? 'gain' : value < 0 ? 'loss' : ''

el('print').onclick = () => window.print()
el('export').onclick = () => {
  const file = new Blob([el('data').textContent], {type:'application/json'})
  const a = node('a')
  a.download = 'jukebox-test-results.json'
  a.href = URL.createObjectURL(file)
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 10000)
}
function study(data) {
  details = data.details || original.details.map(c => ({
    ...c, models: {...c.models, ...data.additions[c.id]}
  }))
  baseline = data.summary.models[0]
  choices = data.summary.models.slice(1)
  if (!choices.length) choices.push(baseline)
  titles = [...new Set(details.map(c => c.family))].sort()
  const focus = data.focus || data.summary.champion
  options('model', choices.map(m => [m.key,m.label]))
  el('model').value = (choices.find(m => m.key === focus) || choices[0]).key
  options('family', [['', 'All families'], ...titles.map(f => [f, f])])
  el('analysis').hidden = choices[0] === baseline
  el('explorer').hidden = false
  el('find').value = ''
  el('outcome').value = 'all'
  el('sort').value = 'id'
  matches = []
  expanded = false
  compare()
}

// Reuse the same comparison across the family chart, distribution and case browser.
function chart() {
  el('comparison').textContent = model().label + ' vs ' + baseline.label + ' across all ' +
      n(details.length) + ' test briefs. Higher nDCG@10 wins.'
  const groups = new Map(titles.map(f => [f, {family:f, count:0, sum:0}]))
  const bins = Array(41).fill(0)
  const counts = [0,0,0]
  for (const test of details) {
    const diff = gap(test), group = groups.get(test.family)
    group.sum += diff
    group.count++
    counts[1 + outcome(diff)]++
    bins[Math.round(diff * 20) + 20]++
  }
  const data = [...groups.values()].map(g => ({...g, value:g.sum/g.count})).sort((a,b) => a.value - b.value)
  const max = Math.max(.01, ...data.map(g => Math.abs(g.value)))
  el('families').replaceChildren(...data.map(g => {
    const button = node('button', null, 'family')
    const track = node('span',null,'track'), bar = node('i',null,color(g.value))
    bar.style.width = (Math.abs(g.value) / max * 50) + '%'
    bar.style[g.value < 0 ? 'right' : 'left'] = '50%'
    track.append(bar)
    button.append(node('span',g.family), node('small',n(g.count)), track, node('b',delta(g.value),color(g.value)))
    button.title = n(g.count) + ' briefs · ' + g.family
    button.onclick = () => inspect('family',g.family)
    return button
  }))
  const peak = Math.max(...bins)
  el('distribution').replaceChildren(...bins.map((count,i) => {
    const bar = node('span',null, color(i-20))
    bar.style.height = (100 * count / peak) + '%'
    bar.title = n(count) + ' briefs near ' + ((i-20)/20).toFixed(2)
    return bar
  }))
  el('distribution').setAttribute('aria-label','Histogram of test score changes. ' + n(peak) +
    ' briefs in the largest bin, centered on ' + ((bins.indexOf(peak)-20)/20).toFixed(2))
  el('outcomes').replaceChildren(...['Regressions','Ties','Wins'].map((label,i) => {
    const button = node('button')
    button.append(node('b',n(counts[i]),color(i-1)),node('span',label))
    button.disabled = !counts[i]
    button.onclick = () => inspect('outcome',String(i-1))
    return button
  }))
}

let matches = [], index = 0, expanded = false
function inspect(id,value) {
  el('find').value = el('family').value = ''
  el('outcome').value = 'all'
  el('sort').value = 'id'
  if (id) el(id).value = value
  filter()
  el('explorer').scrollIntoView({block:'start'})
  el('brief').focus({preventScroll:true})
}

function filter(keepId) {
  const family = el('family').value, outcomeFilter = el('outcome').value, sort = el('sort').value
  const query = el('find').value.trim().toLowerCase()
  const includes = text => text.toLowerCase().includes(query)
  matches = details.filter(c =>
    (!family || c.family === family) &&
    (outcomeFilter === 'all' || outcome(gap(c)) === Number(outcomeFilter)) &&
    (!query || includes(c.id) || includes(c.brief) || c.rows.some(r => includes(r.id) || includes(r.text))))
  matches.sort((a,b) => (sort === 'id' ? 0 : (sort === 'asc' ? 1 : -1) * (gap(a)-gap(b))) || a.id.localeCompare(b.id))
  options('brief',matches.map((c,i) => [i,c.id + ' · ' + c.family + '  (' + delta(gap(c)) + ')']))
  index = Math.max(0, matches.findIndex(c => c.id === keepId))
  show()
}

function show() {
  const c = matches[index]
  el('total').textContent = c ? n(index+1) + ' of ' + n(matches.length) : 'No matching briefs'
  el('brief').disabled = !c
  el('prev').disabled = !c || index === 0
  el('next').disabled = !c || index >= matches.length-1
  el('example').hidden = !c
  if (!c) return
  el('brief').selectedIndex = index
  const a = c.models[baseline.key], b = c.models[model().key]
  el('question').textContent = c.brief
  el('caseScores').textContent = 'nDCG@10   ' + baseline.label + ' ' + a.ndcg10.toFixed(4) +
      '  →  ' + model().label + ' ' + b.ndcg10.toFixed(4) + '   (' + delta(gap(c)) + ')'
  el('more').textContent = expanded ? 'Show top 10' : 'Show all ' + c.rows.length
  el('more').hidden = c.rows.length <= 10
  const headed = (id,label,ms) => el(id).replaceChildren(document.createTextNode(label), node('small',ms.toFixed(3)+' ms'))
  headed('baseLabel',baseline.label,a.ms)
  headed('testLabel',model().label,b.ms)
  const scoreCell = (result,i) => {
    const rank = result.order.indexOf(i) + 1
    const cell = node('td')
    cell.append(node('b','#'+rank,rank > 10 ? 'below' : ''),node('small',result.scores[i].toFixed(4)))
    return cell
  }
  const order = el('by').value === 'test' ? b.order : a.order
  el('ranking').replaceChildren(...order.slice(0,expanded ? order.length : 10).map(i => {
    const data = c.rows[i], row = node('tr'), grade = node('td'), passage = node('td',data.text)
    grade.append(node('span',String(data.grade),'grade' + (data.grade >= 2 ? ' relevant' : '')))
    passage.append(node('small',data.id))
    row.append(grade,passage,scoreCell(a,i),scoreCell(b,i))
    return row
  }))
}
function compare() {
  const id = matches[index]?.id
  options('by', [['test',model().label],['baseline',baseline.label]])
  chart()
  filter(id)
}
el('model').onchange = compare
el('find').oninput = () => filter()
for (const id of ['family','outcome','sort']) el(id).onchange = () => filter()
el('reset').onclick = () => inspect()
el('brief').onchange = () => {index = el('brief').selectedIndex; show()}
el('prev').onclick = () => {index--; show()}
el('next').onclick = () => {index++; show()}
el('by').onchange = show
el('more').onclick = () => {expanded = !expanded; show()}
if (original.studies) {
  const all = [original, ...original.studies]
  el('study').onchange = () => study(all[el('study').selectedIndex])
}
study(original)
"""

# Parent servers can use the same narrow allowlist as the standalone HTML file.
SCRIPT_HASH = "'sha256-" + base64.b64encode(sha256(_SCRIPT.encode()).digest()).decode() + "'"


_STYLE = """
:root {--violet:#7020c5; --ink:#24212e; --dim:#696676; --rule:#e7e5ec; --base:#f8f7fa;
       --good:#087566; --bad:#be453e; font:14px/1.5 'Inter','Segoe UI',system-ui,sans-serif;
       color:var(--ink); font-variant-numeric:tabular-nums; color-scheme:light}
* {box-sizing:border-box}
body,h1,h2,h3,p,dl,dd {margin:0}
[hidden] {display:none!important}
h1,h2,h3,b,strong,th,dt {font-weight:650}
h1 {font-size:clamp(32px,4.2vw,46px); line-height:1.15; letter-spacing:-.045em; margin:13px 0 8px}
h2 {font-size:21px; line-height:1.3; letter-spacing:-.03em}
h3 {font-size:16px; letter-spacing:-.015em}
p,dd,.note,label {color:var(--dim)}
small {display:block; font-size:12px; color:var(--dim); font-weight:400}
a {text-decoration:none; color:var(--violet); font-weight:550; font-size:13px}
a:hover {text-decoration:underline}
button,select,input {font:inherit; color:inherit; background:white; padding:8px 12px; border-radius:8px;
                     border:1px solid #dbd8e3; font-size:13px; max-width:100%; min-width:0}
button,select {cursor:pointer; font-weight:550}
button:hover:not(:disabled),select:hover {background:#f6f2fb; border-color:#bb9ee2}
:focus-visible {outline:3px solid #b090fc; outline-offset:2px}
button:disabled {opacity:.5; cursor:default}
.primary {background:var(--violet); color:white; border-color:var(--violet)}
button.primary:hover:not(:disabled) {background:#5916a0; border-color:#5916a0}
header {border-bottom:1px solid var(--rule); padding:15px 0}
.page {width:min(1140px,92%); margin:auto}
.line {display:flex; gap:10px; align-items:center; flex-wrap:wrap}
.between {justify-content:space-between}
.brand {letter-spacing:-.04em; font-size:20px; font-weight:700}
.brand span {letter-spacing:0; font-size:14px; font-weight:500; color:var(--dim); border-left:1px solid var(--rule);
             padding-left:16px; margin-left:6px}
main.page {padding:36px 0 48px}
.eyebrow {color:var(--dim); font-size:13px; font-weight:500}
.pill,.selected {color:var(--violet); background:#f1e9fc; font-size:12px; font-weight:600; border-radius:20px;
                 padding:4px 10px; white-space:nowrap}
.subtitle {font-size:15px; max-width:775px}
.banner {position:relative; overflow:hidden; border-radius:17px; isolation:isolate; color:white; padding:24px 28px;
         margin-top:24px; background:linear-gradient(115deg,#29164c,#532488 64%,#733fc0)}
.wave {position:absolute; display:flex; gap:7px; align-items:center; z-index:-1; right:-10px; top:-39px;
       opacity:.13; transform:rotate(-12deg)}
.wave i {display:block; width:6px; border-radius:4px; background:#ebceff}
.chosen {font-size:13px; color:#e8d9fa; margin-bottom:18px}
.chosen b {color:white; border-radius:6px; padding:3px 8px; background:#ffffff1c; border:1px solid #ffffff35}
.numbers {display:grid; grid-template-columns:repeat(5,1fr)}
.numbers div:not(:first-child) {border-left:1px solid #ffffff35; padding-left:24px}
.numbers span {font-size:13px; color:#f2e8ff}
.numbers strong {display:block; font-size:clamp(23px,2.7vw,34px); letter-spacing:-.04em; line-height:1.25; margin-top:4px}
section {margin-top:34px; scroll-margin-top:16px}
section > .line,section > h2 {margin-bottom:15px}
.box {border:1px solid var(--rule); border-radius:14px; box-shadow:0 1px 3px #27183a06; overflow:hidden}
.scroll {overflow-x:auto}
table {border-collapse:collapse; width:100%; font-size:13px; text-align:left}
thead {font-size:12px; color:#625c70; background:var(--base)}
td,th {padding:13px 16px; border-bottom:1px solid var(--rule); overflow-wrap:anywhere}
tbody tr:last-child>* {border-bottom:none}
.summary {min-width:883px}
.summary th:first-child {width:22%}
.summary th:nth-child(2) {width:21%}
.summary th:nth-child(3) {width:18%}
.summary th:nth-child(n+4),.summary td:nth-child(n+4) {text-align:right; white-space:nowrap}
.summary td:nth-child(3) {white-space:nowrap}
.highlight {background:#fbf9ff}
.selected {font-size:11px; padding:3px 7px; display:inline-block; margin-top:3px}
.meter {display:flex; align-items:center; gap:10px}
.meter i {display:block; border-radius:6px; height:9px; background:#eeebf4; flex:1}
.meter i i {background:#b9abcf}
.highlight .meter i i {background:#8038e7}
.note {font-size:12px; margin-top:10px}
.charts,.methods {display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-top:16px}
.panel,.record {padding:20px 22px}
.panel>.note {margin:4px 0 14px}
#families {max-height:285px; overflow:auto}
.family {display:grid; grid-template-columns:minmax(105px,1.1fr) 38px 1fr 64px; width:100%; padding:6px;
         gap:8px; border:none; align-items:center; text-align:left; overflow-wrap:anywhere}
.family b {text-align:right}
.track {position:relative; height:10px; background:#f5f4f7; border-radius:5px}
.track:after {content:''; position:absolute; left:50%; background:#b9b4c3; height:16px; top:-3px; width:1px}
.track i {position:absolute; height:100%; border-radius:4px; background:currentColor}
.gain {color:var(--good)}
.loss {color:var(--bad)}
#distribution {height:150px; gap:3px; display:flex; align-items:end; border-bottom:1px solid #d0ccd8;
               background:repeating-linear-gradient(to top,transparent 0 36px,#efedf4 36px 37px)}
#distribution span {background:currentColor; border-radius:3px 3px 0 0; flex:1}
#distribution .gain {color:#3bafa0}
#distribution .loss {color:#e07b71}
.axis {display:flex; justify-content:space-between; font-size:11px; color:var(--dim); margin:4px 0 14px}
.outcomes {display:flex; gap:5px}
.outcomes button {flex:1; text-align:center; background:var(--base); border:0; padding:7px 3px; font-size:12px}
.outcomes b {display:block; font-size:20px}
.filters {display:grid; grid-template-columns:2fr repeat(3,1fr); margin-bottom:12px; gap:9px}
.pager {padding:13px 20px; background:var(--base); border-bottom:1px solid var(--rule)}
.pager button {font-size:18px; padding:3px 12px}
#question {max-width:950px; font-size:18px; overflow-wrap:anywhere}
#caseScores {margin:8px 0 16px}
.passages {min-width:690px}
.passages td {vertical-align:top}
.passages th:nth-child(n+3) {width:16%}
.passages th:first-child {width:6%}
.passages small {margin-top:3px}
.below {font-weight:400; color:var(--dim)}
.grade {display:inline-grid; place-items:center; border-radius:7px; width:30px; height:30px;
        font-weight:650; background:#f0eff4; color:#5f5969}
.relevant {background:#ddf7ed; color:var(--good)}
.methods {gap:20px 42px; margin-bottom:25px}
dd {font-size:13px; margin-top:4px}
.record {background:var(--base); color:var(--dim); font-size:12px}
.record div {display:grid; grid-template-columns:140px 1fr; gap:12px; margin:4px 0; overflow-wrap:anywhere}
@media(max-width:890px){
  .charts,.methods {grid-template-columns:1fr}
  .filters {grid-template-columns:1fr 1fr}
  .numbers {grid-template-columns:repeat(3,1fr); gap:18px}
  .numbers div:not(:first-child) {padding:0; border:none}
  .panel,.record,.banner {padding:18px}
}
@media(max-width:540px){
  .brand span {display:none}
  .line {gap:7px}
  .brand {font-size:17px}
  .line button {padding:7px 9px}
  .line label, label.line {flex-wrap:nowrap; min-width:0; max-width:100%}
  main.page {padding-top:20px}
  .numbers {grid-template-columns:1fr 1fr}
  .numbers span {font-size:12px}
  .family {grid-template-columns:1fr 28px 55px 55px; font-size:12px}
  .filters input,.filters select:last-child {grid-column:span 2}
  .pager select {width:100%}
  .record div {grid-template-columns:1fr; gap:2px; margin-bottom:10px}
}
@media print{
  @page {size:landscape; margin:12mm}
  html {print-color-adjust:exact; -webkit-print-color-adjust:exact}
  .screen,a,.wave {display:none!important}
  header,main.page {padding:8px 0}
  .page {width:100%}
  h1 {font-size:30px}
  .summary {min-width:0}
  .banner {padding:18px}
  .numbers {grid-template-columns:repeat(5,1fr)}
  .numbers strong {font-size:26px}
  .charts,.methods {grid-template-columns:1fr 1fr}
  .box,#families {overflow:visible; max-height:none}
  .family {padding:3px 5px; font-size:11px}
  .family small {font-size:11px}
  .box,.banner {print-color-adjust:exact}
  .numbers span {font-size:11px}
  section,.banner,tr,.family {break-inside:avoid}
  .summary td,.summary th {padding:8px 10px}
}
"""
