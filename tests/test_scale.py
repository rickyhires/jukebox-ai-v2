"""Check database retrieval against the small in-memory reference engine."""
from datetime import date
import io
import unittest
from uuid import uuid4

from tools.database import opened, ROOT
from jukebox.directory import import_csv, read_directory
from jukebox.plan import read_json
from jukebox.query import search_counts, search_snapshot
from jukebox.search import Budget, search
from jukebox.web import dispatch, Upload


class DirectoryScale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = cls.enterClassContext(opened())

    def setUp(self):
        self.enterContext(self.conn.transaction(force_rollback=True))
        self.source = str(uuid4())

    def publish(self, text):
        return import_csv(self.conn, io.StringIO(text), source=self.source, revision="1",
                          as_of=date(2026, 9, 30))

    def compare(self, snapshot, plans):
        small = read_directory(self.conn, snapshot)
        for plan in plans:
            with self.subTest(plan=plan):
                expected = search(small, plan).counts
                self.assertEqual(search_counts(self.conn, snapshot, plan),
                                 {k: expected[k] for k in ("visible", "confirmed", "excluded",
                                                            "unverified", "retrieved")})
                for budget in (Budget(), Budget(pool=2, assess=1, display=2)):
                    self.assertEqual(search_snapshot(self.conn, snapshot, plan, budget=budget),
                                     search(small, plan, budget=budget))

    def test_database_search_matches_reference(self):
        snapshot = self.publish((ROOT / "examples/directory.csv").read_text(encoding="utf8"))
        plan = read_json(ROOT / "examples/role.json")
        job = {"job": {"titles": ["Platform Engineer"], "employers": ["Birch"], "when": "past"}}
        self.compare(snapshot, [
            plan, dict(brief="Kubernetes migration"), dict(brief="zzzz"), dict(brief="!!!"),
            dict(brief="Java", preferences=plan["preferences"]),
            dict(brief="Platform Engineer", require=job),
            dict(brief="Data", require={"all": [{"min_months": 60}, {"min_months": 10}]}),
            dict(brief="Engineer", require={"any": [
                {"all": [job, {"job": {"employers": ["Aster"], "when": "current"}}]},
                {"not": {"any": [{"tag": "java"}, {"contact_allowed": False}]}},
            ]}),
        ])
        self.conn.execute("UPDATE directory.evidence SET searchable=false WHERE snapshot_id=%s AND evidence_key='E1'",
                          (snapshot,))
        self.conn.execute("UPDATE directory.person SET searchable=false WHERE snapshot_id=%s AND person_key='P02'",
                          (snapshot,))
        self.compare(snapshot, [plan, dict(brief="migration"), dict(brief="P02")])

    def test_unknowns_unicode_dates_and_terms(self):
        snapshot = self.publish(
            "person,city,tags,history_complete,job,title,employer,current,started,ended,evidence,source,observed,body\n"
            "1,Straße,C++|Node.js,yes,a,Data Engineer,One,,2024-01-01,,x,a,2027-01-01,futureonly\n"
            "2,,,yes,b,Data Engineer,Two,,2022-02-01,2023-02-01,,,,\n"
            "3,Toronto,C#|co-op,yes,c,Data Engineer,One,yes,2022-02-01,,,,,\n"
            "3,Toronto,C#|co-op,yes,d,Data Engineer,Two,,2022-02-01,2023-03-01,,,,\n")
        self.compare(snapshot, [
            dict(brief="Node.js C++ STRASSE"), dict(brief="co-op C#"), dict(brief="futureonly"),
            dict(brief="k", require={"city": ["STRASSE"]}),
            dict(brief="Data", require={"not": {"tag": "C++"}}),
            dict(brief="Data", require={"not": {"job": {"when": "current", "titles": ["data engineer"]}}}),
            dict(brief="co-op", require={"job": {"when": "past", "employers": ["Two"]}}),
            dict(brief="Data", require={"min_months": 13}),
        ])

    def test_stream_crosses_old_limit_and_last_batch(self):
        n = 50_005
        data = ("id,name,location\n" + "".join(f"{i:06},Duplicate,Area {i}\n" for i in range(n))).encode()
        for publish in (False, True):
            stream = io.BufferedReader(Upload(io.BytesIO(data + b"ignored"), len(data)))
            info = dispatch(self.conn, "import", dict(stream=stream, publish=publish, name=self.source,
                revision="1", date="2026-01-01", mapping={"person": "id", "name": "name", "city": "location"}))
            self.assertEqual((info["people"], info["rows"]), (n, n))
            self.assertEqual(info["snapshot"] is None, not publish)
        payload = dict(snapshot=str(info["snapshot"]))
        workspace = dispatch(self.conn, "workspace", payload)
        self.assertEqual(workspace["total"], n)
        self.assertEqual(len(workspace["people"]), 15)
        first = dispatch(self.conn, "people", payload)
        second = dispatch(self.conn, "people", dict(payload, after=first["next"]))
        self.assertEqual(second["people"][0]["key"], "000015")
        last = dispatch(self.conn, "people", dict(payload, query="Area 50004"))
        self.assertEqual([p["key"] for p in last["people"]], ["050004"])
        self.assertFalse(dispatch(self.conn, "people", dict(payload, query="%"))["people"])
        self.assertEqual(dispatch(self.conn, "vocabulary", dict(payload, brief="in Area 50004."))["city"],
                         ["Area 50004"])
        matches = dispatch(self.conn, "search", dict(payload, plan=dict(brief="50004")))
        self.assertEqual(matches["people"][0]["key"], "050004")
        self.assertEqual(matches["counts"]["visible"], n)
        self.assertEqual(matches["counts"]["retrieved"], 1)

    def test_late_conflict_rolls_back(self):
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.publish("person,city\n1,A\n" + "2,X\n"*50_000 + "1,B\n")
        self.assertFalse(self.conn.execute("SELECT 1 FROM directory.snapshot WHERE source_key=%s",
                                           (self.source,)).fetchone())

    def test_short_upload_fails(self):
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            io.BufferedReader(Upload(io.BytesIO(b"id\n1\n"), 10)).read()
