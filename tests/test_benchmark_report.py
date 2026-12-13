"""Standalone report safety, reproducibility and offline interactions."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from benchmarks.report import SCRIPT_HASH, render


class BenchmarkReport(unittest.TestCase):
    def setUp(self):
        self.output = Path(self.enterContext(tempfile.TemporaryDirectory())) / "reports" / "results.html"
        unsafe = "</script><script>alert(1)</script> & résumé"
        self.summary = {
            "run": "demo", "created_utc": "2026-12-13T20:30Z", "dataset_sha256": "a" * 64,
            "counts": {"train": 60, "dev": 20, "test": 3}, "pool_size": 30,
            "cost_usd": 0.0, "champion": "fast",
            "models": [
                dict(key=key, label=label, ndcg10=.75, precision10=.3, mrr=.4,
                     p50_ms=.02, p95_ms=.19, delta=0., ci=[-.01, .02])
                for key, label in [("base", "Baseline"), ("fast", unsafe), ("alt", "Alternative")]
            ],
        }
        self.cases = [
            dict(id=f"case-{i}", family=f"family-{i}", brief=f"Test {i}",
                 rows=[dict(id=f"{i}-{j}", text=unsafe if j == 5 else f"Passage {i}/{j}", grade=j % 4)
                       for j in range(30)],
                 models={key: dict(order=list(reversed(range(30))) if key == "fast" else list(range(30)),
                                   scores=[j / 30 for j in range(30)], ms=.1, ndcg10=score)
                         for key, score in [("base", .75), ("fast", fast), ("alt", .75)]})
            for i, fast in enumerate([1., .5, .75])
        ]

    def build(self):
        render(self.summary, self.cases, self.output)
        html = self.output.read_bytes().decode()
        records = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
        self.assertEqual(len(records), 2)
        return html, *records

    def test_all_data_preserved_and_escaped(self):
        html, data, script = self.build()
        self.assertEqual(json.loads(data), {"summary": self.summary, "details": self.cases})
        self.assertNotIn("<", data)
        self.assertIn("&lt;/script&gt;", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("innerHTML", script)
        self.assertIn("Synthetic data", html)
        self.assertIn("Reranking only", html)
        self.assertIn("90", html)
        digest = base64.b64encode(sha256(script.encode()).digest()).decode()
        self.assertEqual(SCRIPT_HASH, f"'sha256-{digest}'")
        self.assertIn(f"script-src {SCRIPT_HASH}", html)

    def test_incomplete_results_and_invalid_scores_fail(self):
        with self.assertRaises(ValueError):
            render(self.summary, self.cases[:-1], self.output)
        arm = self.cases[0]["models"]["base"]
        arm["order"][0] = 1
        with self.assertRaises(ValueError):
            render(self.summary, self.cases, self.output)
        arm["order"][0] = 0
        arm["scores"][2] = float("nan")
        with self.assertRaises(ValueError):
            render(self.summary, self.cases, self.output)
        self.assertFalse(self.output.exists())

    @unittest.skipUnless(shutil.which("node"), "Node needed for offline JS tests")
    def test_case_explorer(self):
        _, data, script = self.build()
        # A small DOM stand-in exercises the report logic without a server or browser install.
        setup = """
const assert = require('node:assert/strict')
class Option { constructor(label, value) { this.textContent = label; this.value = String(value) } }
class Element {
  constructor() { this.style = {}; this.children = []; this.textContent = ''; this._value = '' }
  append(...items) { this.children.push(...items) }
  replaceChildren(...items) { this.children = items; this.selectedIndex = 0 }
  get value() { return this.children[this.selectedIndex]?.value ?? this._value }
  set value(x) { this.selectedIndex = this.children.findIndex(v => v.value === x); this._value = x }
  setAttribute() {}
  focus() {}
  scrollIntoView() {}
}
const ids = new Map()
const document = {
  getElementById(id) {
    if (!ids.has(id)) ids.set(id,new Element())
    return ids.get(id)
  },
  createElement() {return new Element()},
  createTextNode(text) {return {textContent:text}}
}
document.getElementById('sort').value = 'id'
document.getElementById('outcome').value = 'all'
document.getElementById('data').textContent = """ + json.dumps(data) + "\n"
        checks = """
assert.equal(el('ranking').children.length,10)
assert.equal(el('ranking').children[0].children[1].textContent,'Passage 0/29')
el('more').onclick()
assert.equal(el('ranking').children.length,30)
el('next').onclick()
assert.equal(el('question').textContent,'Test 1')
el('outcomes').children[0].onclick()
assert.equal(el('total').textContent,'1 of 1')
assert.equal(el('question').textContent,'Test 1')
el('families').children[2].onclick()
assert.equal(el('question').textContent,'Test 0')
el('reset').onclick()
el('find').value = 'Passage 2/29'
el('find').oninput()
assert.equal(el('question').textContent,'Test 2')
el('find').value = 'nothing matches'
el('find').oninput()
assert.equal(el('example').hidden,true)
el('reset').onclick()
el('model').value='alt'
el('model').onchange()
assert.equal(el('outcomes').children[1].children[0].textContent,'3')
"""
        result = subprocess.run(["node", "-"], input=setup + script + checks, text=True,
                                encoding="utf8", capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
