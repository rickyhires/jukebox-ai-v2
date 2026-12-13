"""Offline contract tests for proposal, retrieval, training and scoring."""
from datetime import date
import io
import json
import unittest
from uuid import uuid4

from tools.database import opened
from tools.lab import load_demo, pack
from jukebox import experiments
from jukebox.directory import import_csv, read_directory
from jukebox.domain import Directory, Passage, Person
from jukebox.plan import draft
from jukebox.ranking import BASELINE, LinearRanker, train, validation_score, words
from jukebox.retrieval import retrieve
from jukebox.search import Budget, evidence_signal, search


TODAY = date(2026, 9, 30)


def person(key, *texts, city="Toronto"):
    passages = tuple(Passage(str(i), None, "source", TODAY, t) for i, t in enumerate(texts))
    return Person(key, city, False, None, None, passages=passages)


class Scorer:
    def __init__(self, fail_at=None):
        self.calls = []
        self.fail_at = fail_at

    def score(self, query, passage):
        self.calls.append(passage)
        if len(self.calls) == self.fail_at:
            raise TimeoutError()
        return float("assisted" in passage.casefold())


class ModelContracts(unittest.TestCase):
    def setUp(self):
        self.directory = Directory(uuid4(), TODAY, (
            person("a", "Led the field study.", "Other work."),
            person("b", "Assisted the field study."),
            person("c", "Private record.", city="London"),
            person("d", "Unconfirmed record.", city=None),
        ))
        self.plan = dict(brief="field study", require={"city": ["Toronto"]})

    def test_a_planner_cannot_add_an_action_or_drop_the_brief(self):
        class Bad:
            def propose(self, brief):
                return dict(brief=brief, send=True)
        self.assertEqual(draft("field study"), {"brief": "field study"})
        with self.assertRaises(ValueError):
            draft("field study", Bad())
        Bad.propose = lambda self, brief: {"brief": "different"}
        with self.assertRaises(ValueError):
            draft("field study", Bad())

    def test_scores_only_affect_an_eligible_tie(self):
        scorer = Scorer()
        result = search(self.directory, self.plan, scorer=scorer)
        self.assertEqual([row.person for row in result.results], ["b", "a"])
        self.assertEqual(set(scorer.calls), {"Led the field study.", "Other work.", "Assisted the field study."})
        self.plan["preferences"] = [{"name": "Leadership", "strong": ["led"], "partial": ["assisted"]}]
        result = search(self.directory, self.plan, scorer=scorer)
        self.assertEqual([row.person for row in result.results], ["a", "b"])
        self.assertEqual(result.results[0].model_score, 0)
        self.assertEqual(list(result.unverified), ["d"])

    def test_timeout_rolls_back_partial_reordering_and_bounds_calls(self):
        partial = search(self.directory, self.plan, scorer=Scorer(fail_at=3))
        self.assertEqual(partial.model_status, "failed_using_baseline")
        self.assertEqual(partial.results, search(self.directory, self.plan).results)
        self.assertEqual(partial.counts["model_assessed"], 1)
        scorer = Scorer()
        limited = search(self.directory, self.plan, scorer=scorer, budget=Budget(2, 1, 1, 1))
        self.assertEqual(scorer.calls, ["Led the field study."])
        self.assertEqual(limited.model_status, "budget_limited")
        self.assertEqual(limited.counts["displayed"], 1)
        self.assertEqual(limited.counts["confirmed"], 2)

    def test_lexical_and_vector_union_is_distinct_and_scoped(self):
        people = self.directory.people
        self.assertEqual(words("C C++ C# JavaScript"), ("c", "c++", "c#", "javascript"))
        self.assertEqual(retrieve(people, "unmatched", include_all=False), [])
        self.assertEqual(retrieve(people, "study", dense=["z", "b", "b", "c"], include_all=False),
                         ["b", "a", "c"])
        self.assertEqual(search(self.directory, {"brief": "unmatched"}).counts["retrieved"], 0)

    def test_evidence_does_not_bridge_records_or_credit_negation(self):
        pref = dict(name="Study", context=["field", "study"], strong=["led"])
        texts = ("Led the team.", "Field study.", "Led a team. Field study.",
                 "Never led a field study.", "Didn't lead or say I led a field study.")
        self.assertIsNone(evidence_signal(pref, person("x", *texts).passages).citation)

    def test_training_rejects_validation_and_nonfinite_weights(self):
        with self.assertRaises(ValueError):
            train([[{"split": "validation"}]])
        with self.assertRaises(ValueError):
            LinearRanker((float("nan"), *BASELINE[1:]))
        with self.assertRaises(ValueError):
            validation_score(LinearRanker(BASELINE), [[{"split": "test"}]])


class Training(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = cls.enterClassContext(opened())

    def setUp(self):
        self.enterContext(self.conn.transaction(force_rollback=True))
        self.cohort = load_demo(self.conn)

    def test_training_is_repeatable_and_never_reads_validation_as_training(self):
        run, metrics = experiments.fit(self.conn, self.cohort, demo=True)
        model = experiments.load(self.conn, run)
        self.assertNotEqual(model.weights, BASELINE)
        self.assertEqual((metrics["train_briefs"], metrics["validation_briefs"]), (3, 2))
        self.assertTrue(0 <= metrics["learned_ndcg10"] <= 1)
        raw, _ = pack(self.conn, self.cohort, demo=True)
        self.assertEqual(len(json.loads(raw)["rows"]), 20)
        self.conn.execute("""UPDATE learning.judgment SET grade=3-grade
                             WHERE snapshot_id=%s AND split='validation'""", (self.cohort,))
        other, changed = experiments.fit(self.conn, self.cohort, demo=True)
        self.assertEqual(model, experiments.load(self.conn, other))
        self.assertNotEqual(metrics["learned_ndcg10"], changed["learned_ndcg10"])
        with self.assertRaisesRegex(ValueError, "changed"):
            experiments.load(self.conn, run)

    def test_revoked_or_retired_runs_cannot_be_used(self):
        run, _ = experiments.fit(self.conn, self.cohort, demo=True)
        with self.conn.transaction(force_rollback=True):
            self.conn.execute("UPDATE learning.run SET status='retired' WHERE id=%s", (run,))
            with self.assertRaisesRegex(ValueError, "retired"):
                experiments.load(self.conn, run)
        self.conn.execute("UPDATE directory.snapshot SET training_allowed=false WHERE id=%s", (self.cohort,))
        with self.assertRaises(ValueError):
            experiments.load(self.conn, run)

    def test_minimal_file_and_no_training_from_directory(self):
        data = io.StringIO("id,location\nabc,Toronto\nxyz,\n")
        snapshot = import_csv(self.conn, data, source="test", revision=str(uuid4()), as_of=TODAY,
                              mapping={"person": "id", "city": "location"})
        directory = read_directory(self.conn, snapshot)
        self.assertEqual(len(directory.people), 2)
        result = search(directory, dict(brief="local", require={"min_months": 12}))
        self.assertEqual(result.counts["unverified"], 2)
        with self.assertRaises(ValueError):
            experiments.fit(self.conn, snapshot)
