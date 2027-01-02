"""End-to-end recovery, evidence revision and invalidation through the real CLI."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import ltro


class ResearchReplay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.call("init --question low-fpr")
        self.write("method.py", "pass")
        self.write("cfg.json", {"seed": 42})
        self.write("note.txt", "development measurements")
        self.scope = "--code-paths method.py --config-file cfg.json --data-ref dev --eval-ref m"

    def call(self, text, *, ok=True):
        out = io.StringIO()
        with redirect_stderr(out), redirect_stdout(out):
            code = ltro.main([*text.split(), "--project", str(self.root)])
        self.assertEqual(code == 0, ok, text + "\n" + out.getvalue())
        return out.getvalue()

    def write(self, name, data):
        path = self.root / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return str(path)

    def dispatch(self, options):
        packet = self.call("dispatch --intent explore --header-only --question-scope research " + options)
        return re.search(r"Task-ID: (T-\d+)", packet)[1]

    def source(self, key, *, status="COMPLETED"):
        task = self.dispatch(f"--node gate-e --target-id {key} --e-level LIGHT_E {self.scope}")
        receipt = self.call(f"record-e --task {task} --target-id {key} --level LIGHT_E --verdict ACCEPT "
                            f"--slice dev --evidence checked {self.scope}")
        eid = re.search(r"E-\d+", receipt)[0]
        task = self.dispatch(f"--node experiment --e-accept-id {eid} {self.scope}")
        self.write(key + ".json", {"sample": 1})
        self.call(f"record-run --task {task} --run-id {key} --status {status} --artifact {key}.json")
        return eid

    def finding(self, target, options="", *, strength="local_empirical", ok=True):
        return self.call(f"append-finding --target {target} --source center --expectation TBD "
                         f"--observation obs-{target} --evidence-path note.txt --strength {strength} "
                         f"--status SUPPORTED {options}", ok=ok)

    def test_long_trace_and_competing_controls(self):
        task = self.dispatch("--node gate-t --target-id norm")
        diag = self.write("diag.json", {k: "direction-control" if k.startswith("competing") else k
                                        for k in ltro.T_REQUIRED_DIAGNOSTICS})
        self.call(f"record-t --task {task} --target-id norm --verdict ACCEPT --diagnostics-json {diag}")
        self.source("mask")
        self.source("matched")
        self.finding("gain", "--topic gradient --linked-run mask --pin finding")
        self.finding("norm", "--kind explanation --topic gradient --supports F-0001", strength="clue")
        self.finding("counter", "--linked-run matched --contradicts F-0002 --pin counterexample")
        for n in range(10):
            self.finding(f"other{n}", "--kind clue", strength="clue")
        state = (self.root / "STATE.md").read_text(encoding="utf-8")
        self.assertIn("obs-counter", state)
        self.assertIn("direction-control", state)
        self.call("focus --unknown F-0002")
        status = json.loads(self.call("status --json"))
        self.assertEqual(status["context"]["focus"]["unknown"], "F-0002")
        packet = self.call("dispatch --node explore --intent explore --question-scope Q "
                           "--topic gradient --theory norm --cite F-0003 --decision-at-stake simplify")
        for keyword in ("obs-gain", "obs-counter", "contradicts F-0002", "direction-control"):
            self.assertIn(keyword, packet)
        trace = json.loads(self.call("trace --finding F-0003"))
        self.assertEqual(trace["decisions"][0]["decision"], "simplify")
        self.assertEqual(set(trace["runs"]), {"mask", "matched"})
        self.call("focus --unknown - --finding - --counterexample -")
        response = self.call("recall --topic gradient")
        self.assertIn("obs-counter", response)
        self.assertNotIn("obs-other", response)

    def test_dependency_invalidation_and_recovery(self):
        eid = self.source("A")
        self.source("B")
        options = "--node experiment --re-analysis-only --source-run A --source-run B"
        task = self.dispatch(options)
        self.write("paired.csv", "gain\n1")
        self.call(f"record-run --task {task} --run-id AB --status COMPLETED --artifact paired.csv")
        self.finding("mixed", "--linked-run AB --pin finding")
        self.finding("joint", "--linked-run A --linked-run B")
        self.finding("inference", "--depends-on F-0001 --kind explanation")
        self.finding("independent", "--linked-run B --contradicts F-0001")
        self.finding("shared", "--linked-run AB")
        for refs in ("--linked-run A", "--linked-run AB", "--depends-on F-0001"):
            self.finding("unsupported", refs, strength="broadened_check", ok=False)
        theory = self.dispatch("--node gate-t --target-id T4 --cite F-0001")
        diag = self.write("t.json", {k: "rivals" for k in ltro.T_REQUIRED_DIAGNOSTICS})
        self.write("A.json", {"sample": 99})
        # Checking the pinned entry first must not cache AB as trusted after its parent failed.
        stale = json.loads(self.call("recall --json"))
        self.assertEqual([r["id"] for r in stale["findings"]], ["F-0004"])
        self.assertNotIn("obs-mixed", self.call("dispatch --node explore --question-scope mixed --intent explore"))
        self.write("A.json", {"sample": 1})
        planned = self.dispatch(options + " --plan-only")
        active = self.dispatch(options)
        self.call(f"revoke-e --e-accept-id {eid} --reason bad --evidence method.py")
        self.call(f"mark --task {planned} --status IN_PROGRESS", ok=False)
        self.call(f"mark --task {planned} --status COLLECTED --discard-reason revoked")
        result = self.call(f"record-t --task {theory} --target-id T4 --verdict ACCEPT --diagnostics-json {diag}", ok=False)
        self.assertIn("unavailable", result)
        self.call(f"record-run --task {active} --run-id hidden --artifact paired.csv --status COMPLETED", ok=False)
        self.finding("late", "--linked-run A", ok=False)
        self.finding("late", "--linked-run AB", ok=False)
        self.call("dispatch --intent explore --node explore --question-scope q --cite F-0001", ok=False)
        trace = json.loads(self.call("trace --finding F-0003"))
        self.assertTrue(trace["runs"]["AB"]["invalidated"])
        self.assertFalse(trace["findings"]["F-0003"]["available"])
        self.assertEqual(set(trace["runs"]), {"A", "B", "AB"})
        current = json.loads(self.call("recall --json"))
        self.assertEqual(current["focus"], {})
        self.assertEqual([r["id"] for r in current["findings"]], ["F-0004"])

    def test_source_integrity_and_partial_runs(self):
        self.source("partial", status="EARLY_STOPPED --stop-reason budget")
        self.finding("no", "--linked-run partial", ok=False)
        self.finding("trajectory", "--linked-run partial", strength="clue")
        self.source("A")
        options = "dispatch --node experiment --intent explore --question-scope q --re-analysis-only"
        self.call(options, ok=False)
        self.call(options + " --source-run partial", ok=False)
        task = self.dispatch("--node experiment --re-analysis-only --source-run A")
        self.call(f"record-run --task {task} --run-id empty --status COMPLETED", ok=False)
        self.write("sealed-holdout/test.csv", "secret")
        self.call(f"record-run --task {task} --run-id x --status COMPLETED --artifact sealed-holdout/test.csv", ok=False)
        self.finding("real", "--linked-run A")
        self.write("A.json", {"sample": 2})
        self.call(f"record-run --task {task} --run-id bad --status COMPLETED --artifact note.txt", ok=False)
        self.call(options + " --source-run A", ok=False)
        self.assertNotIn("obs-real", self.call("recall"))
        self.assertNotIn("obs-real", self.call("status"))
