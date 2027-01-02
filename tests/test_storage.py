"""SQLite, migration and publication failure regressions."""
from contextlib import closing, redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scripts import ltro, storage


def finding(number, **extra):
    return dict(
        finding_id=f"F-{number:04d}", source="test", target="mask-v1", kind="clue",
        expectation="TBD", observation="effect | ambiguous", strength="clue",
        status="SYNTHESIS_CLUE", evidence_path="probe.txt", **extra,
    )


class TestStorage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.fp = storage.path(self.project)
        self.state = self.project / "STATE.md"
        self.history = self.project / "findings.md"
        self.cli("init", "--question", "Can we identify the effect?")

    def cli(self, *args, error=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = ltro.main([*args, "--project", str(self.project)])
        if error:
            self.assertNotEqual(code, 0)
            self.assertIn(error, err.getvalue())
        else:
            self.assertEqual(code, 0, err.getvalue())
        return out.getvalue()

    def plan(self):
        self.cli("dispatch", "--node", "explore", "--intent", "explore", "--header-only",
                 "--plan-only", "--question-scope", "probe")

    def test_roundtrip_edges_incremental_writes_and_rollback(self):
        data = storage.load(self.project)
        data["custom"] = {"nested": [1, "中文", False]}
        data["runs"] = {
            "A": {"run_id": "A", "status": "COMPLETED", "custom": [1]}, "B": {"run_id": "B", "status": "COMPLETED"},
            "C": {"run_id": "C", "source_runs": ["B", "A"]},
        }
        data["findings"] = [
            finding(1), finding(2, linked_runs=["A", "B"]),
            finding(3, topic="robustness", relations={"supports": ["F-0002", "F-0001"], "refines": []}),
        ]
        data["dispatches"] = {"T-0001": dict(task_id="T-0001", status="COLLECTED", node="explore", intent="explore")}
        ltro.save_ledger(self.project, data)
        self.assertEqual(data, storage.load(self.project))
        self.assertIn("supports=F-0002, F-0001", self.history.read_text(encoding="utf-8"))
        with closing(sqlite3.connect(self.fp)) as db, db:
            for table in ("runs", "findings", "dispatches", "run_sources", "finding_runs", "finding_relations"):
                self.assertGreater(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
                for action in ("INSERT", "UPDATE", "DELETE"):
                    db.execute(f"""CREATE TRIGGER protect_{table}_{action} BEFORE {action} ON {table}
                                   BEGIN SELECT RAISE(ABORT, 'unexpected write'); END""")
        self.cli("budget", "--set", "5h")
        before = storage.load(self.project)
        state = self.state.read_bytes()
        data["budget"] = "0h"
        data["runs"]["A"]["changed"] = True
        with self.assertRaisesRegex(sqlite3.IntegrityError, "unexpected write"):
            ltro.save_ledger(self.project, data)
        self.assertEqual(storage.load(self.project), before)
        self.assertEqual(self.state.read_bytes(), state)

    def test_foreign_key_failure_rolls_back(self):
        data = storage.load(self.project)
        data["runs"] = {"A": {"run_id": "A", "source_runs": ["missing"]}}
        with self.assertRaises(sqlite3.IntegrityError):
            ltro.save_ledger(self.project, data)
        self.assertFalse(storage.load(self.project)["runs"])

    def test_post_commit_interruption_does_not_duplicate_history(self):
        self.plan()
        ledger = storage.load(self.project)
        ledger["findings"] = [finding(1)]
        ledger["budget"] = "reduced"
        publish = storage._publish

        def interrupted(fp, data):
            if fp == self.history:
                raise OSError("simulated failure")
            publish(fp, data)

        with patch.object(storage, "_publish", interrupted):
            with self.assertRaisesRegex(storage.StorageError, "committed"):
                ltro.save_ledger(self.project, ledger)
        self.assertEqual(len(storage.load(self.project)["findings"]), 1)
        self.assertNotIn(b"F-0001", self.history.read_bytes())
        self.cli("status")
        self.cli("rebuild")
        self.assertEqual(self.history.read_bytes().count(b"F-0001"), 1)
        self.cli("mark", "--task", "T-0001", "--status", "IN_PROGRESS")

    def test_interrupted_publication_preserves_external_edits(self):
        self.plan()
        with patch.object(storage, "_publish", side_effect=OSError("simulated failure")):
            self.cli("budget", "--set", "5h", error="committed")
        self.state.write_bytes(b"changed")
        self.cli("status", error="External edit")
        self.assertEqual(self.state.read_bytes(), b"changed")
        self.cli("rebuild")
        self.cli("mark", "--task", "T-0001", "--status", "IN_PROGRESS", error="guard violation")
        self.assertEqual(storage.load(self.project)["dispatches"]["T-0001"]["status"], "PLANNED")

    def test_migrate_active_guards(self):
        self.plan()
        data = storage.load(self.project)
        self.fp.unlink()
        data["schema_version"] = 3
        storage.legacy_path(self.project).write_text(json.dumps(data), encoding="utf-8")
        original = self.state.read_bytes()
        self.state.write_bytes(b"untracked edit")
        self.cli("migrate", error="mismatch")
        self.assertFalse(self.fp.exists())
        self.state.write_bytes(original)
        self.cli("migrate")
        self.cli("mark", "--task", "T-0001", "--status", "IN_PROGRESS")

    def test_migrate_v3_export_and_rebuild(self):
        data = storage.load(self.project)
        self.fp.unlink()
        data["schema_version"] = 3
        data["counters"] = {"task": 1, "finding": 2}
        data["dispatches"] = {"T-0001": dict(task_id="T-0001", status="COLLECTED", node="experiment", intent="explore")}
        data["runs"] = {
            "R": dict(run_id="R", task_id="T-0001", re_analysis_only=True, status="COMPLETED", e_accept_id=""),
        }
        data["findings"] = [finding(1, linked_run="R"), finding(2)]
        legacy = storage.legacy_path(self.project)
        legacy.write_text(json.dumps(data), encoding="utf-8")
        original = legacy.read_bytes()
        self.cli("status", error="migrate")
        self.cli("init", "--question", "overwrite", "--force", error="migrate")
        self.cli("migrate", error="disagree")
        self.assertFalse(self.fp.exists())
        with self.history.open("a", encoding="utf-8") as fh:
            for entry in data["findings"]:
                fh.write(ltro.finding_row(entry, legacy=True))
        self.cli("migrate")
        self.cli("migrate", error="already exists")
        self.cli("export", "--out", ".ltro/ledger.json", error="Reserved")
        self.assertEqual(original, legacy.read_bytes())
        exported = json.loads(self.cli("export"))
        self.assertEqual(exported["schema_version"], storage.VERSION)
        self.assertTrue(exported["runs"]["R"]["legacy_unverified"])
        self.assertNotIn("source_runs", exported["runs"]["R"])
        self.assertTrue(all(f["legacy_unverified"] for f in exported["findings"]))
        self.assertEqual(exported["findings"][0]["linked_runs"], ["R"])
        self.cli("export", "--out", "snapshot.json")
        self.assertEqual(json.loads((self.project / "snapshot.json").read_bytes()), exported)
        history = self.history.read_bytes()
        self.history.unlink()
        self.state.unlink()
        self.cli("rebuild")
        self.assertEqual(history, self.history.read_bytes())
        self.assertTrue(self.state.exists())
        self.assertEqual(storage.load(self.project), exported)


if __name__ == "__main__":
    unittest.main()
