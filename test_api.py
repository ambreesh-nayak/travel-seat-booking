"""Business policy and persistence coverage with the same SQLite code as runtime."""
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import api
from policy import DEMO, FAIL, STEP


class Workflow(unittest.TestCase):
    def setUp(self):
        self.db = api.connect(":memory:")
        self.addCleanup(self.db.close)
        api.schema(self.db)

    def test_accepts_domain_action(self):
        row = api.save(self.db, DEMO)
        after = api.save(self.db, STEP, row["id"])
        self.assertNotEqual(row, after)
        self.assertEqual(api.listing(self.db), [after])
        self.assertEqual(self.db.execute("SELECT count(*) AS total FROM revisions").fetchone()["total"], 2)

    def test_rejects_domain_action_and_rolls_back(self):
        row = api.save(self.db, DEMO)
        with self.assertRaises(api.Policy):
            api.save(self.db, FAIL, row["id"])
        self.assertEqual(api.listing(self.db), [row])
        self.assertEqual(self.db.execute("SELECT count(*) AS total FROM revisions").fetchone()["total"], 1)

    def test_rejects_unknown_fields(self):
        with self.assertRaises(api.Policy):
            api.save(self.db, {**DEMO, "extra": "unexpected"})

    def test_rejects_unknown_record(self):
        with self.assertRaises(LookupError):
            api.save(self.db, STEP, 99)
        self.assertEqual(api.listing(self.db), [])

    def test_reopens_durable_database(self):
        if os.getenv("SKIP_DISK_TEST") == "1":
            self.skipTest("Read-only workspace")
        with tempfile.TemporaryDirectory() as wd:
            path = Path(wd) / "demo.sqlite"
            with closing(api.connect(path)) as db:
                api.schema(db)
                row = api.save(db, DEMO)
                api.save(db, STEP, row["id"])
            with closing(api.connect(path)) as db:
                self.assertEqual(len(api.listing(db)), 1)
                self.assertEqual(db.execute("SELECT count(*) AS total FROM revisions").fetchone()["total"], 2)
