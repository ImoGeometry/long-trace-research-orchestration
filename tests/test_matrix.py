"""End-to-end matrix acceptance, exact run binding and paired contrasts."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "scripts" / "ltro.py"


class MatrixTests(unittest.TestCase):
    def call(self, cmd, *args, fails=False):
        result = subprocess.run([sys.executable, str(CLI), cmd, "--project", str(self.p), *args],
                                text=True, capture_output=True)
        if fails:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def write(self, path, value):
        (self.p / path).write_text(json.dumps(value), encoding="utf-8")
        return path

    def config(self, cell, seed=7):
        return {"a": int(cell[0]), "b": int(cell[1]), "seed": seed, "lr": 0.1}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "proj"
        self.call("init", "--question", "Are a and b complementary?")
        (self.p / "model.py").write_text("pass", encoding="utf-8")
        self.scope = ["--code-paths", "model.py", "--data-ref", "dev", "--eval-ref", "eval"]
        self.cells = ["00", "01", "10", "11"]
        matrix = {k: self.write(k + ".json", self.config(k)) for k in self.cells}
        self.write("matrix.json", matrix)
        self.call("dispatch", "--node", "gate-e", "--e-level", "FULL_E", "--intent", "explore",
                  "--target-id", "ablation", "--question-scope", "Verify each cell", *self.scope,
                  "--config-matrix", "matrix.json")
        accept = ["--task", "T-0001", "--target-id", "ablation", "--level", "FULL_E", "--slice", "all",
                  "--verdict", "ACCEPT", "--evidence", "fixtures", "--branch-evidence", "checks.json"]
        self.write("checks.json", {"00": "passed"})
        self.assertIn("branch-evidence", self.call("record-e", *accept, *self.scope, fails=True))
        self.write("checks.json", {k: f"{k} toy parity" for k in self.cells})
        self.call("record-e", *accept, *self.scope)

    def dispatch(self, cell, *args, holdout=False, fails=False):
        intent = "final-gate" if holdout else "explore"
        result = self.call("dispatch", "--node", "experiment", "--intent", intent, "--question-scope", "measure",
                           "--e-accept-id", "E-0001", *self.scope, "--config-file", cell + ".json",
                           "--header-only", *args, fails=fails)
        return result if fails else result.split("Task-ID: ")[1].splitlines()[0]

    def test_dispatch_binds_review_scope(self):
        self.write("identical.json", self.config("00", 42))
        self.write("bad.json", {"base": "00.json", "copy": "identical.json"})
        review = ["--node", "gate-e", "--e-level", "LIGHT_E", "--intent", "explore",
                  "--target-id", "second", "--question-scope", "Verify each cell", *self.scope]
        self.assertIn("Duplicate", self.call("dispatch", *review, "--config-matrix", "bad.json", fails=True))
        self.call("dispatch", *review, "--config-file", "00.json")
        accept = ["--task", "T-0002", "--target-id", "second", "--level", "LIGHT_E", "--slice", "all",
                  "--verdict", "ACCEPT", "--evidence", "fixtures", "--config-file", "00.json"]
        for override in [["--eval-ref", "other"], ["--data-ref", "other"], ["--seed-keys", "seed,a"],
                         ["--config-file", "01.json"]]:
            self.call("record-e", *accept, *self.scope, *override, fails=True)
        self.call("record-e", *accept, *self.scope)

    def test_scope_and_seed_guards(self):
        self.write("20.json", self.config("20"))
        self.assertIn("config_hash", self.dispatch("20", fails=True))
        self.assertIn("seed-keys", self.dispatch("20", "--seed-keys", "seed,a", fails=True))
        task = self.dispatch("01", "--plan-only")
        self.write("01.json", self.config("01", seed=99))
        self.call("mark", "--task", task, "--status", "IN_PROGRESS", fails=True)
        self.write("01.json", self.config("01"))
        self.call("mark", "--task", task, "--status", "IN_PROGRESS")
        self.write("01.json", self.config("00"))
        self.call("record-run", "--task", task, "--run-id", "r1", "--status", "COMPLETED",
                  "--artifact", "model.py", fails=True)

    def test_freeze_exact_second_branch(self):
        self.write("alt.json", self.config("01", 99))
        task = self.dispatch("alt", "--holdout-split", "confirm-1", holdout=True)
        artifact = self.write("sealed-holdout/result.json", {"value": 1})
        self.call("record-run", "--task", task, "--run-id", "h", "--status", "COMPLETED",
                  "--sealed-output", artifact, "--bug-note", "misaligned", fails=True)
        self.call("record-run", "--task", task, "--run-id", "h", "--status", "COMPLETED",
                  "--sealed-output", artifact)
        claims = self.write("claims.json", [{"claim": "testing", "claim_type": "effectiveness"}])
        freeze = ["--freeze-id", "f1", "--benchmark-run-id", "h", "--e-accept-id", "E-0001",
                  "--candidate-ref", "model.py", "--claims-json", str(self.p / claims),
                  "--holdout-split", "confirm-1", "--config-ref"]
        self.call("freeze-f", *freeze, "00.json", fails=True)
        self.call("freeze-f", *freeze, "01.json", fails=True)
        self.write(artifact, {"value": 2})
        self.call("freeze-f", *freeze, "alt.json", fails=True)
        self.write(artifact, {"value": 1})
        self.call("freeze-f", *freeze, "alt.json")
        frozen = json.loads((self.p / "gates/f/f1-freeze.json").read_text(encoding="utf-8"))
        self.assertEqual(frozen["e_binding"]["branch"], "01")
        (self.p / "00.json").unlink()
        gate = self.call("dispatch", "--node", "gate-f", "--intent", "final-gate", "--freeze-id", "f1",
                         "--question-scope", "Review only the actual benchmark", "--plan-only", "--header-only")
        review = gate.split("Task-ID: ")[1].splitlines()[0]
        self.call("downgrade-holdout", "--split", "confirm-1", "--reason", "viewed")
        self.call("mark", "--task", review, "--status", "IN_PROGRESS", fails=True)
        self.call("mark", "--task", review, "--status", "COLLECTED", "--discard-reason", "stale freeze")

    def test_discard_plan_releases_split(self):
        plan = self.dispatch("00", "--holdout-split", "confirm-1", "--plan-only", holdout=True)
        self.dispatch("01", "--holdout-split", "confirm-1", holdout=True, fails=True)
        self.call("mark", "--task", plan, "--status", "COLLECTED", "--discard-reason", "change candidate")
        self.call("mark", "--task", plan, "--status", "COLLECTED", "--deliverable", "invented", fails=True)
        fresh = self.dispatch("01", "--holdout-split", "confirm-1", "--plan-only", holdout=True)
        self.call("downgrade-holdout", "--split", "confirm-1", "--reason", "viewed")
        self.call("mark", "--task", fresh, "--status", "IN_PROGRESS", fails=True)

    def record(self, cell, score, seed=7, *, fixed="dev", bad=False):
        run = f"r{cell}-{seed}"
        self.write(run + ".json", self.config(cell, seed))
        task = self.dispatch(run, "--formal")
        rows = self.write(run + ".jsonl", {"sample_id": "i", "label": 1, "score": score})
        cfg = self.config(cell)
        m = {"group": "ab", "baseline": {"a": 0, "b": 0}, "factors": {"a": cfg["a"], "b": cfg["b"]},
             "seed": seed, "fixed": {"split": fixed}, "metrics": {"gain": score},
             "predictions": rows, "threshold_source": "dev-calibration", "telemetry": ["trace.txt"]}
        self.write("trace.txt", {"loss": 1})
        name = run + "-manifest.json"
        if bad:
            for change in [{"seed": 999}, {"factors": {"a": 9, "b": 1}}, {"threshold_source": ""},
                           {"telemetry": [self.write("sealed-holdout/x", {})]}]:
                self.write(name, {**m, **change})
                self.call("record-run", "--task", task, "--run-id", run, "--status", "COMPLETED",
                          "--manifest", name, "--artifact", rows, fails=True)
        self.write(name, m)
        self.call("record-run", "--task", task, "--run-id", run, "--status", "COMPLETED",
                  "--manifest", name, "--artifact", rows)

    def compare(self):
        return json.loads(self.call("compare", "--group", "ab", "--json"))

    def test_formal_matrix_to_reanalysis_and_recall(self):
        for cell, value in {"00": 60, "10": 64, "01": 63, "11": 61}.items():
            self.record(cell, value)
        result = self.compare()
        block, = result["interactions"]
        self.assertEqual(block["delta"]["gain"], -6)
        sources = [v for rid in block["runs_00_10_01_11"] for v in ("--source-run", rid)]
        task = self.call("dispatch", "--node", "experiment", "--intent", "broaden-claim",
                         "--question-scope", "Measure conditional effect", "--re-analysis-only",
                         "--header-only", *sources).split("Task-ID: ")[1].splitlines()[0]
        self.call("record-run", "--task", task, "--run-id", "joint", "--status", "COMPLETED",
                  "--artifact", self.write("joint.json", result))
        self.call("append-finding", "--target", "interaction", "--topic", "mask",
                  "--source", "center", "--expectation", "additivity", "--observation", "negative interaction",
                  "--status", "SUPPORTED", "--strength", "broadened_check", "--linked-run", "joint",
                  "--evidence-path", "joint.json", "--pin", "counterexample")
        self.assertIn("negative interaction", self.call("recall", "--topic", "mask"))
        trace = json.loads(self.call("trace", "--finding", "F-0001"))
        self.assertEqual(len(trace["runs"]), 5)
        self.assertEqual(trace["runs"]["joint"]["original_question"], "Measure conditional effect")
        self.call("revoke-e", "--e-accept-id", "E-0001", "--reason", "bad mask", "--evidence", "model.py")
        self.assertNotIn("negative interaction", self.call("recall", "--topic", "mask"))

    def test_complete_and_missing_cells(self):
        self.record("00", 1, bad=True)
        self.record("10", 2)
        self.record("01", 3)
        report = self.compare()
        self.assertFalse(report["interactions"])
        self.assertIn("Incomplete interaction", str(report["limitations"]))
        self.record("11", 8)
        self.record("11", 7, 13)
        report = self.compare()
        self.assertEqual(len(report["pairs"]), 3)
        self.assertEqual([i["delta"]["gain"] for i in report["interactions"]], [4])
        self.assertIn("baseline for seed 13", str(report["limitations"]))
        self.record("00", 2, 13)
        self.record("10", 1, 13)
        self.record("01", 9, 13)
        report = self.compare()
        self.assertEqual([i["delta"]["gain"] for i in report["interactions"]], [4, -1])
        self.record("00", 2, 99, fixed="changed")
        report = self.compare()
        self.assertFalse(report["pairs"])
        self.assertIn("fixed", str(report["limitations"]))
        self.write("trace.txt", {"loss": 2})
        self.call("compare", "--group", "ab", fails=True)
