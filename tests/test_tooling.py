"""Low-memory integration checks using only fictional data and rollback transactions."""
import ast
import contextlib
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from database import migrate, opened
from import_reviews import import_reviews
from lab import load_demo, pack
from record_run import MODEL, REVISION, record


REVIEWS = """split,family,brief_key,person_key,query,grade,passage,reviewer_key,allow_export
train,operations,a,p1,Owns migrations,3,Led a migration,r1,yes
train,operations,a,p2,Owns migrations,1,Attended a workshop,r1,yes
train,operations,a,p3,Owns migrations,0,Private excluded material,r1,no
validation,design,b,p4,Conducts studies,2,Moderated a session,r2,yes
validation,design,b,p5,Conducts studies,0,Unrelated task,r2,yes
test,finance,c,p6,Closes accounts,3,Secret test passage,r3,no
"""


class Tooling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = cls.enterClassContext(opened())

    def setUp(self):
        self.enterContext(self.c.transaction(force_rollback=True))
        self.snapshot = load_demo(self.c)

    def change(self, sql):
        self.c.execute(sql, (self.snapshot,))

    def test_migrations_repeat(self):
        migrate(self.c)
        saved = dict(self.c.execute("SELECT name,sha256 FROM public.schema_migrations").fetchall())
        for f in (ROOT / "db").glob("[0-9]*.sql"):
            self.assertEqual(saved[f.name], hashlib.sha256(f.read_text(encoding="utf8").encode()).hexdigest())

    def test_lexical(self):
        result = self.c.execute("""SELECT person_key FROM directory.visible_evidence
            WHERE snapshot_id=%s AND terms @@ plainto_tsquery('simple','cutover rollback')""",
            (self.snapshot,)).fetchall()
        self.assertEqual(result, [("demo-00",)])
        self.assertGreater(self.c.execute("SELECT similarity('platform','platfrm')").fetchone()[0], 0.3)

    def test_cosine_and_wrong_dimension(self):
        key = str(self.snapshot)
        self.c.execute("""INSERT INTO directory.encoder VALUES (%s,%s,'v1','none',3)""", (key, key))
        insert = """INSERT INTO directory.embedding VALUES (%s,%s,'e1',%s,3,%s::vector)"""
        for person, vec in [("demo-00", "[1,0,0]"), ("demo-01", "[0,1,0]")]:
            self.c.execute(insert, (self.snapshot, person, key, vec))
        first = self.c.execute("""SELECT person_key FROM directory.embedding
            WHERE snapshot_id=%s AND encoder_key=%s ORDER BY embedding <=> '[0,1,0]' LIMIT 1""",
            (self.snapshot, key)).fetchone()
        self.assertEqual(first, ("demo-01",))
        for invalid in ("[1,2]", "[0,0,0]"):
            with self.assertRaises(psycopg.errors.CheckViolation), self.c.transaction():
                self.c.execute(insert, (self.snapshot, "demo-02", key, invalid))

    def test_no_cross_person_job(self):
        self.change("""INSERT INTO directory.employment(snapshot_id,person_key,job_key,title,employer_key)
            VALUES (%s,'demo-00','second','Writer','sample')""")
        with self.assertRaises(psycopg.errors.ForeignKeyViolation), self.c.transaction():
            self.change("""INSERT INTO directory.evidence(snapshot_id,person_key,evidence_key,job_key,
                source_ref,observed_on,body) VALUES (%s,'demo-01','extra','second','ref','2026-01-01','X')""")

    def test_reviewed_source_immutable(self):
        with self.assertRaises(psycopg.errors.RaiseException), self.c.transaction():
            self.change("UPDATE directory.evidence SET body='edited' WHERE snapshot_id=%s")

    def test_cutoff(self):
        self.change("""INSERT INTO directory.evidence(snapshot_id,person_key,evidence_key,source_ref,observed_on,body)
            VALUES (%s,'demo-01','future','ref','2026-10-02','future claim')""")
        self.assertFalse(self.c.execute("""SELECT 1 FROM directory.visible_evidence
                         WHERE snapshot_id=%s AND evidence_key='future'""", (self.snapshot,)).fetchone())

    def test_individual_exclusions(self):
        self.change("UPDATE directory.person SET training_allowed=false WHERE snapshot_id=%s AND person_key='demo-00'")
        self.change("UPDATE directory.person SET searchable=false WHERE snapshot_id=%s AND person_key='demo-04'")
        self.change("UPDATE directory.evidence SET searchable=false WHERE snapshot_id=%s AND person_key='demo-08'")
        self.change("""UPDATE learning.judgment SET state='skipped',grade=null,export_approved=false
                       WHERE snapshot_id=%s AND person_key='demo-12'""")
        raw, _ = pack(self.c, self.snapshot)
        self.assertEqual(16, len(json.loads(raw)["rows"]))
        for marker in (b"cutover", b"signed off", b"robotic", b"twelve"):
            self.assertNotIn(marker, raw)

    def test_permission_revocation(self):
        for field in ("colab_allowed", "training_allowed"):
            with self.c.transaction(force_rollback=True):
                self.change(f"UPDATE directory.snapshot SET {field}=false WHERE id=%s")
                with self.assertRaisesRegex(ValueError, "approved train"):
                    pack(self.c, self.snapshot)

    def test_overlap_with_held_out(self):
        self.change("""UPDATE learning.judgment SET split='test',export_approved=false
                       WHERE snapshot_id=%s AND person_key='demo-00'""")
        with self.assertRaisesRegex(ValueError, "overlap"):
            pack(self.c, self.snapshot)

    def test_held_out_approval_prohibited(self):
        with self.assertRaises(psycopg.errors.CheckViolation), self.c.transaction():
            self.change("UPDATE learning.judgment SET split='test' WHERE snapshot_id=%s")

    def test_contact_detection(self):
        self.change("""UPDATE learning.judgment SET approved_passage='x@example.invalid'
                       WHERE snapshot_id=%s AND person_key='demo-00'""")
        with self.assertRaisesRegex(ValueError, "contact"):
            pack(self.c, self.snapshot)

    def reviews(self, text):
        return import_reviews(self.c, io.StringIO(text), source="test-" + str(self.snapshot),
                              revision="v1", as_of=date(2026, 10, 1), rubric="test")

    def test_review_import(self):
        snapshot, digest, count = self.reviews(REVIEWS)
        raw, digest2 = pack(self.c, snapshot)
        self.assertEqual((digest, count), (digest2, 6))
        self.assertEqual(len(json.loads(raw)["rows"]), 4)
        for marker in (b"Secret test", b"Private excluded", b"r1", b"p1", b"finance", b"test"):
            self.assertNotIn(marker, raw)

    def test_run_report_and_revocation(self):
        snapshot, digest, _ = self.reviews(REVIEWS)
        report = dict(fictional=False, base=MODEL, revision=REVISION, dataset_sha256=digest,
                      mode="head", objective="pairwise_softplus", steps=1, pairs_per_batch=4,
                      max_tokens=384, seed=314, validation_passage_ndcg10_before=0.75,
                      validation_passage_ndcg10_after=0.5, lr=0.001, weight_decay=0.01,
                      training_and_validation_seconds=1.5, gpu="fixture", optimizer="AdamW",
                      torch="fixture", transformers="fixture")
        for change in ({"fictional": True}, {"dataset_sha256": "0"*64},
                       {"validation_passage_ndcg10_after": float("nan")}):
            with self.assertRaises(ValueError):
                record(self.c, snapshot, report | change)
        run = record(self.c, snapshot, report)
        self.assertEqual(run, record(self.c, snapshot, report))
        self.c.execute("UPDATE directory.snapshot SET colab_allowed=false WHERE id=%s", (snapshot,))
        with self.assertRaisesRegex(ValueError, "approved train"):
            record(self.c, snapshot, report)
        self.c.execute("DELETE FROM directory.snapshot WHERE id=%s", (snapshot,))
        self.assertIsNone(self.c.execute("SELECT 1 FROM learning.run WHERE id=%s", (run,)).fetchone())

    def test_invalid_review_inputs(self):
        for old, new in [("c,p6", "c,p1"), ("r3,no", "r3,yes"), ("a,p2", "a,p1"),
                         ("Closes accounts", "Owns migrations"), ("Attended a workshop", "Led a migration")]:
            with self.subTest(new=new), self.assertRaises(ValueError), self.c.transaction():
                self.reviews(REVIEWS.replace(old, new))

    def test_notebook_default_preflight_and_score(self):
        raw, digest = pack(self.c, self.snapshot, demo=True)
        self.assertEqual((raw, digest), pack(self.c, self.snapshot, demo=True))
        self.assertEqual(len(json.loads(raw)["rows"]), 20)
        for excluded in (b"demo-", b"private-source-marker", b"fixture-author", str(self.snapshot).encode()):
            self.assertNotIn(excluded, raw)
        notebook = json.loads((ROOT / "training/colab_ranker.ipynb").read_text(encoding="utf-8"))
        cells = {c["id"]: "".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code"}
        for name, cell in cells.items():
            compile(cell, name, "exec")
        namespace = {}
        exec(cells["ranker-1"], namespace)
        self.assertEqual(namespace["MODE"], "check")
        self.assertIs(namespace["USE_UPLOAD"], False)
        self.assertEqual((namespace["BASE"], namespace["REVISION"]), (MODEL, REVISION))
        with contextlib.redirect_stdout(io.StringIO()):
            exec(cells["ranker-2"], namespace)
        self.assertEqual(namespace["raw"], raw)
        self.assertEqual(namespace["digest"], digest)
        group = namespace["splits"]["validation"][0]
        perfect = [r["grade"] for r in group]
        self.assertEqual(namespace["ndcg"](group, perfect), 1)
        self.assertLess(namespace["ndcg"](group, [-x for x in perfect]), 1)
        with self.assertRaisesRegex(ValueError, "Invalid split"):
            namespace["validate"](raw.replace(b'"train"', b'"test"'))
        with self.assertRaisesRegex(ValueError, "Unexpected fields"):
            namespace["validate"](raw.replace(b'"grade":', b'"id":1,"grade":'))
        self.assertIsInstance(ast.parse(cells["ranker-4"]).body[0], ast.FunctionDef)
