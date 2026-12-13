"""Public acceptance cases for the engine. All database changes are rolled back."""
from dataclasses import asdict, replace
from datetime import date
import io
import json
import unittest
from uuid import uuid4

from tools.database import ROOT, opened
from jukebox import projects
from jukebox.demo import demo
from jukebox.directory import import_csv, read_directory
from jukebox.evaluation import score_search
from jukebox.plan import read_json, validate
from jukebox.retrieval import vector_order
from jukebox.rules import experience
from jukebox.search import Budget, search


EXAMPLES = ROOT / "examples"
FILE = (EXAMPLES / "directory.csv").read_text(encoding="utf-8")
AS_OF = date(2026, 9, 30)


def ids(result):
    return [row.person for row in result.results]


class Workbench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = cls.enterClassContext(opened())

    def setUp(self):
        self.enterContext(self.conn.transaction(force_rollback=True))
        self.source = str(uuid4())
        self.snapshot = self.publish()
        self.plan = read_json(EXAMPLES / "role.json")

    def publish(self, data=FILE, revision="one", **kwargs):
        return import_csv(self.conn, io.StringIO(data), source=self.source,
                          revision=revision, as_of=AS_OF, **kwargs)

    def directory(self, allowed=None):
        return read_directory(self.conn, self.snapshot, allowed=allowed)

    def run_plan(self, **edits):
        return search(self.directory(), self.plan | edits)

    def test_q01_citations_suppression_and_unknowns(self):
        result = self.run_plan()
        self.assertEqual(ids(result), ["P01", "P02", "P03"])
        self.assertEqual(list(result.unverified), ["P04"])
        self.assertEqual(result.counts["excluded"], 8)
        leader, helper, other = result.results
        self.assertEqual(leader.preferences[0].citation.key, "E1")
        self.assertEqual(helper.preferences[0].strength, "partial")
        self.assertIs(helper.contact_allowed, False)
        self.assertEqual(other.preferences[0].strength, "unknown")
        self.assertEqual(other.preferences[1].citation.job, "P03a")
        self.assertEqual(leader.checks.children[2].refs, ("P01a",))

    def test_q02_to_q06_plan_edits(self):
        checks = self.plan["require"]["all"]
        for parts, expected in [
            (checks[:2] + [{"min_months": 48}], "P01 P02 P03 P12"),
            ([{"city": ["Toronto", "Vancouver", "Ottawa"]}] + checks[1:], "P01 P02 P03 P07 P09"),
            ([checks[0], {"job": {"titles": ["Platform Engineer"], "when": "current"}}, checks[2]],
             "P01 P03"),
            (checks[:2], "P01 P02 P03 P04 P12"),
        ]:
            with self.subTest(parts=parts):
                self.assertEqual(sorted(ids(self.run_plan(require={"all": parts}))), expected.split())
        mentoring = self.run_plan(preferences=self.plan["preferences"][::-1])
        self.assertEqual(ids(mentoring), ["P02", "P03", "P01"])

    def test_q07_restricted_scope_and_q08_contact_rule(self):
        result = search(self.directory(["P01", "P03", "P12"]), self.plan)
        self.assertEqual(ids(result), ["P01", "P03"])
        self.assertEqual(result.counts["visible"], 3)
        self.assertNotIn("P02", json.dumps(asdict(result), default=str))
        self.assertEqual(self.directory([]).people, ())
        self.plan["require"]["all"].append({"contact_allowed": True})
        self.assertEqual(ids(self.run_plan()), ["P01", "P03"])

    def test_same_job_history_union_boolean_and_exact_tags(self):
        current = {"job": {"when": "current", "employers": ["Aster"]}}
        former = {"job": {"when": "past", "titles": ["Platform Engineer"], "employers": ["Birch"]}}
        cases = [
            ({"job": dict(current["job"], titles=["Platform Engineer"])}, "P01 P04"),
            ({"all": [current, former]}, "P10"),
            ({"all": [{"job": {"titles": ["Data Engineer"], "when": "current"}},
                      {"min_months": 72}]}, "P08"),
            ({"all": [{"tag": "Python"}, {"any": [{"tag": "Go"}, {"tag": "SQL"}]},
                      {"not": {"job": {"titles": ["Engineering Manager"], "when": "current"}}}]},
             "P01 P06 P12"),
            ({"tag": "java"}, "P02 P09"),
            ({"all": self.plan["require"]["all"][:2] +
                      [{"tag": "Kubernetes"}, {"not": {"tag": "Python"}}]}, "P03"),
            ({"all": [{"job": {"titles": ["Account Executive"]}}, {"tag": "Java"}]}, ""),
            ({"any": [current, {"all": [{"job": {"employers": ["Birch"], "when": "current"}},
                                       {"tag": "CRM"}]}]}, "P01 P04 P06 P10 P11"),
        ]
        for condition, expected in cases:
            with self.subTest(condition=condition):
                result = search(self.directory(), {"brief": "role", "require": condition})
                self.assertEqual(sorted(ids(result)), expected.split())
        self.assertEqual(experience(self.directory(["P06"]).people[0], AS_OF)[0], 60)

    def test_missing_dates_cannot_satisfy_tenure(self):
        directory = self.directory()
        people = tuple(replace(p, jobs=tuple(replace(j, started=None, ended=None) for j in p.jobs))
                       for p in directory.people)
        result = search(replace(directory, people=people), self.plan)
        self.assertEqual(ids(result), [])
        self.assertEqual(result.counts["unverified"], 5)
        missing = replace(people[0], tags=None, jobs=(replace(people[0].jobs[0], current=None),))
        for predicate in ({"tag": "Go"}, {"job": {"when": "current"}}):
            for condition in (predicate, {"not": predicate}):
                result = search(replace(directory, people=(missing,)), dict(brief="x", require=condition))
                self.assertEqual(list(result.unverified), ["P01"])

    def test_replay_renames_corrections_and_conflicts(self):
        self.assertEqual(self.publish(), self.snapshot)
        first = FILE.splitlines()[1]
        renamed = (FILE + first + "\n").replace("employer,", "company,")
        duplicate = self.publish(renamed, "two", mapping={"employer": "company"})
        self.assertEqual(self.directory().people, read_directory(self.conn, duplicate).people)
        with self.assertRaises(ValueError):
            self.publish(renamed, "three")
        with self.assertRaises(ValueError):
            self.publish(FILE + first.replace("Toronto", "Ottawa"), "three")
        corrected = FILE.replace("Aster,,,yes,E4", "Aster,2020-10-01,,yes,E4")
        with self.assertRaisesRegex(ValueError, "different inputs"):
            self.publish(corrected)
        updated = self.publish(corrected, "three")
        self.assertIn("P04", ids(search(read_directory(self.conn, updated), self.plan)))
        self.assertNotIn("P04", ids(self.run_plan()))

    def test_no_stale_or_future_evidence_or_private_training(self):
        self.conn.execute("""UPDATE directory.evidence SET searchable=false
                             WHERE snapshot_id=%s AND evidence_key='E1'""", (self.snapshot,))
        self.conn.execute("""INSERT INTO directory.evidence
            (snapshot_id,person_key,evidence_key,source_ref,observed_on,body)
            VALUES (%s,'P01','late','late','2026-10-01','Led a production Kubernetes migration.')""",
            (self.snapshot,))
        self.assertEqual(self.publish(), self.snapshot)
        result = self.run_plan()
        self.assertEqual(ids(result), ["P02", "P03", "P01"])
        self.assertIsNone(result.results[-1].excerpt)
        self.assertFalse(self.conn.execute("SELECT training_allowed OR colab_allowed FROM directory.snapshot"
                                          " WHERE id=%s", (self.snapshot,)).fetchone()[0])

    def test_versions_skip_shortlist_and_revocation(self):
        args = (self.conn, self.snapshot, "role")
        self.assertEqual(projects.save_plan(*args, self.plan), 1)
        with self.assertRaises(ValueError):
            projects.save_plan(*args, self.plan)
        projects.save_plan(*args, dict(self.plan, preferences=[]), expected=1)
        self.assertEqual(projects.get_plan(*args, 1), (1, self.plan))
        self.assertEqual(projects.get_plan(*args)[0], 2)
        for person, action in [("P02", "save"), ("P02", "skip"), ("P01", "save"), ("P01", "remove")]:
            projects.review(*args, 1, person, action, "operator")
        with self.assertRaises(ValueError):
            projects.review(*args, 2, "P04", "save", "operator")
        with self.assertRaises(ValueError):
            projects.review(*args, 2, "P02", "save", "operator", allowed=[])
        self.assertEqual(projects.shortlist(*args, allowed=[]), [])
        self.assertEqual(projects.shortlist(*args), [dict(person="P02", saved_version=1, current_version=2,
                                                        requirements="yes", contact_allowed=False)])
        self.conn.execute("UPDATE directory.person SET searchable=false WHERE snapshot_id=%s AND person_key='P02'",
                          (self.snapshot,))
        self.assertEqual(projects.shortlist(*args), [])
        self.assertNotIn("P02", ids(self.run_plan()))
        self.assertIsNone(self.conn.execute("SELECT 1 FROM learning.judgment WHERE snapshot_id=%s",
                                           (self.snapshot,)).fetchone())

    def test_vectors_scoped_to_visible_eligible_records_and_encoder(self):
        key = str(self.snapshot)
        for space in (key, key+"-other"):
            self.conn.execute("INSERT INTO directory.encoder VALUES (%s,%s,'1','test',2)", (space, space))
        for person, evidence, space, vec in [
            ("P01", "E1", key, "[1,0]"), ("P02", "E2", key, "[0,1]"),
            ("P03", "E3", key+"-other", "[0,1]"), ("P04", "E4", key, "[0,1]"),
        ]:
            self.conn.execute("INSERT INTO directory.embedding VALUES (%s,%s,%s,%s,2,%s::vector)",
                              (self.snapshot, person, evidence, space, vec))

        def dense(eligible):
            order = vector_order(self.conn, self.snapshot, eligible, key, [0, 1])
            self.assertEqual(order, ["P02", "P01"])
            return order
        result = search(self.directory(), self.plan, dense=dense)
        self.assertEqual(ids(result), ["P01", "P02", "P03"])
        self.conn.execute("""UPDATE directory.evidence SET searchable=false
                             WHERE snapshot_id=%s AND evidence_key='E2'""", (self.snapshot,))
        self.assertEqual(vector_order(self.conn, self.snapshot, ["P01", "P02"], key, [0, 1]), ["P01"])
        with self.assertRaises(ValueError):
            vector_order(self.conn, self.snapshot, [], key, [1, 2, 3])

    def test_public_metric_arithmetic_and_missing_proof(self):
        gold = read_json(EXAMPLES / "answers.json")
        rows = self.run_plan().results
        full = score_search(rows, gold)
        self.assertEqual((full["ndcg10"], full["cited_ndcg10"], full["cited_precision10"], full["yield10"]),
                         (1, 1, 0.2, 1))
        self.assertAlmostEqual(score_search(rows[:2], gold)["ndcg10"], 0.9468, places=4)
        duplicate = score_search(rows[:1]+rows, gold)
        self.assertEqual(duplicate["duplicates"], 1)
        self.assertAlmostEqual(duplicate["ndcg10"], 0.9508, places=4)
        missing = replace(rows[1], preferences=())
        score = score_search((rows[0], missing, rows[2]), gold)
        self.assertAlmostEqual(score["cited_ndcg10"], 0.7985, places=4)
        self.assertEqual(score["cited_precision10"], 0.1)
        self.assertEqual(score_search([], gold)["yield10"], 0)

    def test_rollback_demo(self):
        report = demo(self.conn)
        self.assertEqual(report["restored"], ["P01", "P02", "P03"])
        self.assertEqual(report["experimental_assessments"], 3)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM directory.snapshot WHERE id=%s",
                                           (report["search"]["snapshot"],)).fetchone())

    def test_plan_and_budget_reject_unrecognized_constraints(self):
        for condition in ({"all": []}, {"job": {"when": "soon"}}, {"city": "Toronto"},
                          {"min_months": True}, {"role": "unknown"}, {"not": {}}, {"tag": []}):
            with self.subTest(condition=condition), self.assertRaises(ValueError):
                validate(dict(brief="test", require=condition))
        with self.assertRaises(ValueError):
            validate(dict(brief="x", required={"min_months": 60}))
        with self.assertRaises(ValueError):
            Budget(pool=2, display=3)
