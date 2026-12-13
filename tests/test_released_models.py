"""Reconcile the shipped rankers, app previews and published trial records."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmarks.evaluate import canonical, metrics, summarize
from jukebox import models
from jukebox.web import dispatch


class ReleasedRankers(unittest.TestCase):
    def test_original_checksums_and_failure_on_corruption(self):
        manifest = json.loads((models.RUN / "sha256.json").read_bytes())
        for file, digest in manifest.items():
            with self.subTest(file=file):
                self.assertEqual(sha256((models.RUN / file).read_bytes()).hexdigest(), digest)
        with TemporaryDirectory() as folder, patch.object(models, "RUN", Path(folder)):
            (Path(folder) / "clause.json").write_bytes(b"{}")
            for key in ("hybrid", "checked", "clause"):
                with self.assertRaisesRegex(ValueError, "changed"):
                    models.load(None, key)

    def test_preview_reproduces_saved_orders_and_rejects_arbitrary_models(self):
        self.assertIsNone(models.load(None, "lexical"))
        source = models.RUN.parent / "transfer-1" / "predictions.ndjson"
        case = json.loads(source.read_bytes().splitlines()[0])
        inputs = dict(brief=case["brief"], passages=[r["text"] for r in case["rows"][:10]])
        for key in ("linear", "clause", "trees", "checked", "hybrid"):
            with self.subTest(model=key):
                preview = dispatch(None, "model-preview", dict(inputs, model=key))
                for name, ranker in (("ranked", key), ("baseline", "lexical")):
                    self.assertEqual(preview[name], [i for i in case["models"][ranker]["order"] if i < 10])
        for bad in (dict(model="../unknown"), dict(model=[]), dict(passages=["a"]*11),
                    dict(passages=["", "b"]), dict(passages=["a"*2001, "b"]), dict(brief=" ")):
            with self.assertRaises(ValueError):
                dispatch(None, "model-preview", dict(inputs, model="hybrid") | bad)

    def test_owner_precedes_observer_and_other_teams(self):
        result = dispatch(None, "model-preview", dict(
            model="hybrid", brief="Led a Kubernetes migration",
            passages=["Another team led a Kubernetes migration.", "I owned a Kubernetes migration.",
                      "I never led a Kubernetes migration.", "I attended a Kubernetes migration workshop."]))
        self.assertEqual(result["ranked"][0], 1)

    def test_recompute_metrics_from_all_published_scores(self):
        for study in models.overview()["studies"]:
            run = study["run"]
            directory = models.RUN.parent / run
            path = directory / ("test.ndjson" if run == models.EDITION else "predictions.ndjson")
            entries = [json.loads(line) for line in path.read_bytes().splitlines()]
            self.assertEqual(len(entries), study["briefs"])
            self.assertEqual(len(set(e["id"] for e in entries)), len(entries))
            if run in ("challenge-1", "transfer-1"):
                data = json.loads((directory / "summary.json").read_bytes())
                groups = [{k: v for k, v in e.items() if k != "models"} for e in entries]
                self.assertEqual(sha256(canonical(groups)).hexdigest(), data["dataset_sha256"])
            spec = [(m["key"], m["label"], None) for m in study["models"]]
            for entry in entries:
                grades = [r["grade"] for r in entry["rows"]]
                self.assertEqual(len(grades), study["pool"])
                for key, _, _ in spec:
                    item = entry["models"][key]
                    self.assertEqual(len(item["scores"]), len(grades))
                    order = sorted(range(len(grades)), key=lambda i: -item["scores"][i])
                    self.assertEqual(order, item["order"])
                    for metric, value in metrics(grades, order).items():
                        self.assertAlmostEqual(value, item[metric], places=12)
            for actual, published in zip(summarize(entries, spec), study["models"], strict=True):
                for key, value in actual.items():
                    if isinstance(value, float):
                        self.assertAlmostEqual(value, published[key], places=12)
                    elif key == "ci":
                        for a, b in zip(value, published[key], strict=True):
                            self.assertAlmostEqual(a, b, places=12)
                    else:
                        self.assertEqual(value, published[key])
