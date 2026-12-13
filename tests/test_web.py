"""The browser API uses real PostgreSQL with rollback-only fictional input."""
import unittest
from uuid import uuid4

from tools.database import opened, ROOT
from jukebox.plan import read_json
from jukebox.web import dispatch


class BrowserWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = cls.enterClassContext(opened())

    def setUp(self):
        self.enterContext(self.conn.transaction(force_rollback=True))
        self.source = str(uuid4())
        self.args = dict(
            name=self.source, date="2026-09-30", revision="1",
            text="id\tfull_name\tplace\tignore\n1\tRiver\tToronto\tprivate\n",
            mapping={"person": "id", "city": "place", "name": "full_name"},
        )

    def test_mapping_preview_publish_and_replay(self):
        headers = dispatch(self.conn, "headers", self.args)
        self.assertEqual(headers["headers"], ["id", "full_name", "place", "ignore"])
        self.assertNotIn("private", str(headers))
        preview = dispatch(self.conn, "import", dict(self.args, publish=False))
        self.assertIsNone(preview["snapshot"])
        self.assertIsNone(self.conn.execute("SELECT id FROM directory.snapshot WHERE source_key=%s",
                                           (self.source,)).fetchone())
        published = dispatch(self.conn, "import", dict(self.args, publish=True))
        self.assertEqual(published, dispatch(self.conn, "import", dict(self.args, publish=True)))
        data = dispatch(self.conn, "workspace", {"snapshot": str(published["snapshot"])})
        self.assertEqual(data["people"][0]["name"], "River")
        self.assertNotIn("private", str(data["people"]))
        self.assertEqual(data["projects"], [])

    def test_rejects_missing_id_empty_or_inconsistent_files(self):
        for change in (dict(mapping={"city": "place"}), dict(mapping={"person": "id"}),
                       dict(text="id,full_name,place\n"), dict(text="id,full_name,place\n1,Toronto\n"),
                       dict(text="id,id,place\n1,2,Toronto\n")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                dispatch(self.conn, "import", self.args | change | {"publish": True})

    def test_version_search_review_visibility_and_retention(self):
        text = (ROOT/"examples/directory.csv").read_text(encoding="utf8")
        mapping = {col: col for col in text.splitlines()[0].split(",")}
        uploaded = dispatch(self.conn, "import", dict(self.args, text=text, mapping=mapping, publish=True))
        self.assertEqual((uploaded["people"], uploaded["rows"]), (12, 15))
        snapshot = str(uploaded["snapshot"])
        role = dict(snapshot=snapshot, project="Platform", plan=read_json(ROOT/"examples/role.json"))
        self.assertEqual(dispatch(self.conn, "plan", dict(role, expected=0))["version"], 1)
        result = dispatch(self.conn, "search", role)
        self.assertEqual([row["person"] for row in result["results"]], ["P01", "P02", "P03"])
        self.assertEqual(list(result["unverified"]), ["P04"])
        dispatch(self.conn, "review", dict(role, action="save", version=1, keys=["P02", "P02"]))
        view = dispatch(self.conn, "workspace", role)
        self.assertEqual(view["projects"][0]["saved"], ["P02"])
        self.assertEqual(len(view["events"]), 1)
        profile = dispatch(self.conn, "person", dict(role, key="P02"))
        self.assertIs(profile["contact_allowed"], False)
        self.assertEqual(profile["passages"][0]["key"], "E2")
        self.conn.execute("UPDATE directory.person SET searchable=false WHERE snapshot_id=%s AND person_key='P02'",
                          (snapshot,))
        view = dispatch(self.conn, "workspace", role)
        self.assertEqual(view["projects"][0]["saved"], [])
        self.assertEqual(view["events"], [])
        with self.assertRaises(ValueError):
            dispatch(self.conn, "person", dict(role, key="P02"))

    def test_draft_conflict(self):
        revision = self.conn.execute("SELECT revision FROM workbench.browser").fetchone()[0]
        payload = dict(revision=revision, state={"tasks": [{"name": "Follow up"}]})
        self.assertEqual(dispatch(self.conn, "state", payload)["revision"], revision+1)
        with self.assertRaisesRegex(ValueError, "another window"):
            dispatch(self.conn, "state", dict(payload, state={}))
        self.assertEqual(self.conn.execute("SELECT state FROM workbench.browser").fetchone()[0], payload["state"])
