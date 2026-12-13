"""Controlled tests on tiny authored examples. No benchmark or operator data."""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from jukebox import efficient
from jukebox.ranking import ndcg10


def groups(split, tasks):
    for index, task in enumerate(tasks):
        query = f"Led the {task} migration"
        yield dict(id=f"{split}-{index}", brief=query, split=split, rows=[
            dict(text=f"Never led the {task} migration", grade=0),
            dict(text=f"Helped with the {task} migration", grade=1),
            dict(text=f"Implemented the {task} migration", grade=2),
            dict(text=f"Owned the {task} migration", grade=3),
        ])


def fit():
    return efficient.train(groups("train", ["network", "payments", "mail", "health"] * 3),
                           groups("dev", ["wiki", "store"]), rounds=18, patience=4)


class PassageFeatures(unittest.TestCase):
    def test_attribution_negation_and_topics(self):
        query = efficient._Brief.parse("Led a PostgreSQL migration")

        def extract(text):
            values = efficient._features(query, text)
            return dict(zip(efficient.FEATURES, values, strict=True))

        self.assertEqual(extract("I owned a Postgres migration.")["ownership_topic"], 1)
        self.assertEqual(extract("Assisted with PostgreSQL migration.")["assisted_topic"], 1)
        self.assertEqual(extract("Never led the PostgreSQL migration.")["negated_topic"], 1)
        self.assertEqual(extract("Another team led the Postgres migration.")["third_party_topic"], 1)
        self.assertEqual(extract("Led the newsletter. Never ran a Postgres migration.")["ownership_topic"], 0)
        self.assertEqual(extract("Led a database migration. Watched PostgreSQL training.")["dispersed_topic"], .5)

    def test_rejects_malformed_weights_and_nodes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid.json"
            for trees in ([], [float("nan")], [float("inf")], [[-1, .5, 0., 0.]],
                          [[1, 2., 0., 0.]], [["x", .2, 0., 0.]], ["object"]):
                with self.subTest(trees=trees), self.assertRaises(ValueError):
                    path.write_text(json.dumps(dict(format=efficient.FORMAT,
                                                    features=efficient.FEATURES, trees=trees)))
                    efficient.load(path)


@unittest.skipUnless(importlib.util.find_spec("numpy"), "NumPy is required for training")
class Training(unittest.TestCase):
    def test_repeatable_learning_and_export(self):
        model, history = fit()
        self.assertEqual((model, history), fit())
        self.assertEqual(history["train_pairs"], 12*6)
        self.assertLess(history["trace"][-1]["train_pair_loss"], history["trace"][0]["train_pair_loss"])
        self.assertGreater(history["best_dev_ndcg10"], history["initial_dev_ndcg10"])
        self.assertEqual(len(model.trees), history["best_round"])
        self.assertEqual(max(s["dev_ndcg10"] for s in history["trace"]), history["best_dev_ndcg10"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "ranker.json"
            model.save(path)
            saved = efficient.load(path)
            self.assertEqual(saved, model)
            self.assertNotIn("network", path.read_text())
        results = []
        for group in groups("dev", ["wiki", "store"]):
            texts = [r["text"] for r in group["rows"]]
            scores = saved.score_many(group["brief"], texts)
            self.assertEqual(scores, [saved.score(group["brief"], t) for t in texts])
            self.assertGreater(scores[-1], scores[0])
            labels = [r["grade"] for r in group["rows"]]
            order = sorted(range(len(scores)), key=lambda i: -scores[i])
            results.append(ndcg10([labels[i] for i in order], labels))
        self.assertAlmostEqual(sum(results)/len(results), history["best_dev_ndcg10"])

    def test_split_and_label_guards(self):
        dev = list(groups("dev", ["store"]))
        train = list(groups("train", ["wiki"]))
        malformed = [dict(train[0], id=dev[0]["id"]), dict(train[0], split="test"),
                     dict(train[0], rows=[dict(text="x", grade=0)]),
                     dict(train[0], rows=[dict(text="x", grade=4), dict(text="y", grade=1)]),
                     dict(train[0], rows=[dict(text="x", grade=0), dict(text="y", grade=1, split="test")])]
        for bad in malformed:
            with self.subTest(group=bad), self.assertRaises(ValueError):
                efficient.train([bad], dev)
        with self.assertRaises(ValueError):
            efficient.train(train, groups("test", ["sales"]))


if __name__ == "__main__":
    unittest.main()
