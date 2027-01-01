#!/usr/bin/env python3
"""Comprehensive end-to-end & regression tests for Long Trace Research Orchestration (ltro)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LTRO = REPO_ROOT / "scripts" / "ltro.py"
INSTALLER = REPO_ROOT / "scripts" / "install.py"


def run_cli(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def write_json(path: Path, data: object) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return str(path)


class TestLtroEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.proj = Path(self._tmp.name) / "proj"
        res = run_cli(
            LTRO,
            "init",
            "--project",
            str(self.proj),
            "--question",
            "Maintain stable low-FPR detection across rewrite spatial distributions",
            "--budget",
            "20 GPU-hours",
            "--holdout-splits",
            "confirm-1,confirm-2",
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        self.code_file = self.proj / "method.py"
        self.code_file.write_text("def score(x):\n    return x * 2\n", encoding="utf-8")
        self.cfg_seed1 = self.proj / "cfg_s1.json"
        self.cfg_seed2 = self.proj / "cfg_s2.json"
        self.cfg_lr_changed = self.proj / "cfg_lr.json"
        write_json(self.cfg_seed1, {"lr": 1e-4, "seed": 42, "nested": {"random_seed": 1, "tau": 0.5}})
        write_json(self.cfg_seed2, {"lr": 1e-4, "seed": 999, "nested": {"random_seed": 7, "tau": 0.5}})
        write_json(self.cfg_lr_changed, {"lr": 5e-4, "seed": 42, "nested": {"random_seed": 1, "tau": 0.5}})

        self.yaml_s1 = self.proj / "cfg_s1.yaml"
        self.yaml_s2 = self.proj / "cfg_s2.yaml"
        self.yaml_s1.write_text("lr: 1e-4\nseeds:\n  - 1\n  - 2\ntau: 0.5\n", encoding="utf-8")
        self.yaml_s2.write_text("lr: 1e-4\nseeds:\n  - 10\n  - 20\n  - 30\ntau: 0.5\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _extract_task_id(self, packet_text: str) -> str:
        for line in packet_text.splitlines():
            if "Task-ID:" in line:
                return line.split("Task-ID:")[1].strip()
        raise AssertionError(f"Task-ID not found in output:\n{packet_text}")

    def test_verbatim_prompt_header_only_and_mark_lifecycle(self) -> None:
        res = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "explore",
            "--intent",
            "explore",
            "--question-scope",
            "Propose minimal gradient-mask probe",
            "--mode",
            "empirical probe",
            "--decision-at-stake",
            "Whether gradient masking beats baseline on dev",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        verbatim = (REPO_ROOT / "prompts" / "01-explore.md").read_text(encoding="utf-8").strip()
        self.assertIn(verbatim, res.stdout)
        self.assertIn("Node: explore | Intent: explore | Task-ID: T-0001", res.stdout)

        # Header-only omits prompt body (for Antigravity subagents with verbatim SystemPrompt)
        ho = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "synthesis",
            "--intent",
            "explore",
            "--question-scope",
            "Find cross-round clues",
            "--header-only",
        )
        self.assertEqual(ho.returncode, 0, ho.stderr)
        self.assertNotIn("Evidence & Theory Synthesis", ho.stdout)
        self.assertIn("Node: synthesis | Intent: explore | Task-ID: T-0002", ho.stdout)

        # Issue 1 regression: mark PENDING_COLLECTION -> COLLECTED -> COLLECTED (no-op) works cleanly;
        # backward COLLECTED -> IN_PROGRESS is rejected!
        self.assertEqual(
            run_cli(LTRO, "mark", "--project", str(self.proj), "--task", "T-0001", "--status", "PENDING_COLLECTION").returncode,
            0,
        )
        self.assertEqual(
            run_cli(LTRO, "mark", "--project", str(self.proj), "--task", "T-0001", "--status", "COLLECTED").returncode,
            0,
        )
        self.assertEqual(
            run_cli(LTRO, "mark", "--project", str(self.proj), "--task", "T-0001", "--status", "COLLECTED").returncode,
            0,
        )
        back = run_cli(LTRO, "mark", "--project", str(self.proj), "--task", "T-0001", "--status", "IN_PROGRESS")
        self.assertNotEqual(back.returncode, 0)
        self.assertIn("Illegal status transition", back.stderr)

        # External tamper of STATE.md during active T-0002 MUST be caught even after budget updates STATE.md!
        (self.proj / "STATE.md").write_text("# hacked by worker\n", encoding="utf-8")
        self.assertEqual(run_cli(LTRO, "budget", "--project", str(self.proj), "--set", "19 GPU-hours").returncode, 0)
        tamper_caught = run_cli(LTRO, "mark", "--project", str(self.proj), "--task", "T-0002", "--status", "COLLECTED")
        self.assertNotEqual(tamper_caught.returncode, 0)
        self.assertIn("Protected file mutated outside ltro.py: STATE.md", tamper_caught.stderr)

    def test_gate_t_diagnostics_blocking_categories_concurrent_and_two_round_cap(self) -> None:
        d0 = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "gate-t",
            "--intent",
            "explore",
            "--target-id",
            "theory-v1",
            "--question-scope",
            "Review gradient-norm matching theory v1",
        )
        self.assertEqual(d0.returncode, 0, d0.stderr)
        t0 = self._extract_task_id(d0.stdout)

        # Concurrent duplicate dispatch for same target MUST fail (Issue 3)
        dup_t = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "gate-t",
            "--intent",
            "explore",
            "--target-id",
            "theory-v1",
            "--question-scope",
            "Duplicate concurrent gate-t",
        )
        self.assertNotEqual(dup_t.returncode, 0)
        self.assertIn("Active uncollected `gate-t` dispatch", dup_t.stderr)

        # Follow SKILL.md Step 3 literally: mark PENDING_COLLECTION BEFORE record-t (Issue 1 regression!)
        mp = run_cli(LTRO, "mark", "--project", str(self.proj), "--task", t0, "--status", "PENDING_COLLECTION")
        self.assertEqual(mp.returncode, 0, mp.stderr)

        # Wrong target-id binding MUST fail (Issue 3)
        full_diag = write_json(
            self.proj / "d_full.json",
            {
                "blind_areas": "Direction-magnitude coupling under heavy rewrites",
                "innovation_standard": "Mechanism upgrade over uniform masking",
                "orthogonality": "Complements gradient-norm clipping literature",
                "competing_explanations_and_controls": "Gradient direction control needed if broadening",
            },
        )
        wrong_tid = run_cli(
            LTRO,
            "record-t",
            "--project",
            str(self.proj),
            "--task",
            t0,
            "--target-id",
            "other-theory",
            "--verdict",
            "ACCEPT",
            "--diagnostics-json",
            full_diag,
        )
        self.assertNotEqual(wrong_tid.returncode, 0)
        self.assertIn("Target mismatch", wrong_tid.stderr)

        # Invalid blocking category ("motivation") & non-dict blocking item (Issue 7) MUST fail
        bad_block = write_json(
            self.proj / "b_bad.json",
            [{"category": "motivation", "location": "Sec 1", "fix": "Write stronger motivation"}],
        )
        self.assertNotEqual(
            run_cli(
                LTRO,
                "record-t",
                "--project",
                str(self.proj),
                "--task",
                t0,
                "--target-id",
                "theory-v1",
                "--verdict",
                "REJECT",
                "--diagnostics-json",
                full_diag,
                "--blocking-json",
                bad_block,
            ).returncode,
            0,
        )
        str_block = write_json(self.proj / "b_str.json", ["not a dict"])
        str_res = run_cli(
            LTRO,
            "record-t",
            "--project",
            str(self.proj),
            "--task",
            t0,
            "--target-id",
            "theory-v1",
            "--verdict",
            "REJECT",
            "--diagnostics-json",
            full_diag,
            "--blocking-json",
            str_block,
        )
        self.assertNotEqual(str_res.returncode, 0)
        self.assertIn("must be a JSON object", str_res.stderr)

        # Valid Round 0 REJECT succeeds cleanly after PENDING_COLLECTION
        valid_block = write_json(
            self.proj / "b_ok.json",
            [{"category": "logic_math_break", "location": "Eq. 3", "fix": "Fix normalization dimension"}],
        )
        ok_r0 = run_cli(
            LTRO,
            "record-t",
            "--project",
            str(self.proj),
            "--task",
            t0,
            "--target-id",
            "theory-v1",
            "--verdict",
            "REJECT",
            "--diagnostics-json",
            full_diag,
            "--blocking-json",
            valid_block,
        )
        self.assertEqual(ok_r0.returncode, 0, ok_r0.stderr)

        # Double-recording already-COLLECTED task MUST fail (Issue 3)
        double_t = run_cli(
            LTRO,
            "record-t",
            "--project",
            str(self.proj),
            "--task",
            t0,
            "--target-id",
            "theory-v1",
            "--verdict",
            "ACCEPT",
            "--diagnostics-json",
            full_diag,
        )
        self.assertNotEqual(double_t.returncode, 0)
        self.assertIn("COLLECTED", double_t.stderr)

        # Round 1 & Round 2 re-reviews -> Round 3 blocked by 2-round cap -> downgrade-t
        partial_diag = write_json(self.proj / "d_delta.json", {"blind_areas": "Updated after Eq. 3 fix"})
        for expected_round in (1, 2):
            dr = run_cli(
                LTRO,
                "dispatch",
                "--project",
                str(self.proj),
                "--node",
                "gate-t",
                "--intent",
                "explore",
                "--target-id",
                "theory-v1",
                "--diff-summary",
                f"Patched Eq. 3 attempt {expected_round}",
                "--question-scope",
                "Re-review Eq. 3 fix",
            )
            self.assertEqual(dr.returncode, 0, dr.stderr)
            self.assertIn(f"T re-review round {expected_round}/2", dr.stdout)
            tr = self._extract_task_id(dr.stdout)
            self.assertEqual(
                run_cli(
                    LTRO,
                    "record-t",
                    "--project",
                    str(self.proj),
                    "--task",
                    tr,
                    "--target-id",
                    "theory-v1",
                    "--verdict",
                    "REJECT",
                    "--diagnostics-json",
                    partial_diag,
                    "--blocking-json",
                    valid_block,
                ).returncode,
                0,
            )

        d3 = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "gate-t",
            "--intent",
            "explore",
            "--target-id",
            "theory-v1",
            "--question-scope",
            "Attempt illegal round 3",
        )
        self.assertNotEqual(d3.returncode, 0)
        self.assertIn("2-round re-review cap", d3.stderr)
        self.assertEqual(
            run_cli(
                LTRO,
                "downgrade-t",
                "--project",
                str(self.proj),
                "--target-id",
                "theory-v1",
                "--action",
                "empirical_trial",
                "--reason",
                "Test empirically first",
            ).returncode,
            0,
        )

    def test_gate_e_plan_only_guard_empty_code_block_yaml_seeds_and_revoke(self) -> None:
        # Unsafe target-id with path traversal MUST fail (Issue 7)
        bad_id = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "gate-e",
            "--intent",
            "explore",
            "--target-id",
            "../evil",
            "--e-level",
            "LIGHT_E",
            "--code-paths",
            str(self.code_file),
            "--question-scope",
            "Bad ID check",
        )
        self.assertNotEqual(bad_id.returncode, 0)
        self.assertIn("Invalid target-id", bad_id.stderr)

        # Empty --code-paths MUST fail (Issue 3)
        no_code = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "gate-e",
            "--intent",
            "explore",
            "--target-id",
            "impl-v1",
            "--e-level",
            "LIGHT_E",
            "--question-scope",
            "Empty code paths bypass check",
        )
        self.assertNotEqual(no_code.returncode, 0)
        self.assertIn("--code-paths", no_code.stderr)

        # Issue 2 regression: --plan-only -> mark IN_PROGRESS MUST preserve code_paths/config_file snapshots!
        dp = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "gate-e",
            "--intent",
            "explore",
            "--plan-only",
            "--target-id",
            "impl-v1",
            "--e-level",
            "LIGHT_E",
            "--e-slice",
            "mask+metric",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.yaml_s1),
            "--question-scope",
            "Verify LIGHT_E on probe fixtures",
        )
        self.assertEqual(dp.returncode, 0, dp.stderr)
        te = self._extract_task_id(dp.stdout)

        # Recording while still PLANNED MUST fail (Issue 3)
        rec_planned = run_cli(
            LTRO,
            "record-e",
            "--project",
            str(self.proj),
            "--task",
            te,
            "--target-id",
            "impl-v1",
            "--level",
            "LIGHT_E",
            "--verdict",
            "ACCEPT",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.yaml_s1),
            "--data-ref",
            "dev-v1",
            "--eval-ref",
            "eval-v1",
            "--slice",
            "mask+metric",
            "--evidence",
            "Fixtures passed",
        )
        self.assertNotEqual(rec_planned.returncode, 0)
        self.assertIn("PLANNED", rec_planned.stderr)

        # Move PLANNED -> IN_PROGRESS, tamper code_file, verify guard STILL catches it!
        self.assertEqual(
            run_cli(LTRO, "mark", "--project", str(self.proj), "--task", te, "--status", "IN_PROGRESS").returncode,
            0,
        )
        self.code_file.write_text("def score(x):\n    return x * 99\n", encoding="utf-8")
        tampered = run_cli(
            LTRO,
            "record-e",
            "--project",
            str(self.proj),
            "--task",
            te,
            "--target-id",
            "impl-v1",
            "--level",
            "LIGHT_E",
            "--verdict",
            "ACCEPT",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.yaml_s1),
            "--data-ref",
            "dev-v1",
            "--eval-ref",
            "eval-v1",
            "--slice",
            "mask+metric",
            "--evidence",
            "Fixtures passed",
        )
        self.assertNotEqual(tampered.returncode, 0)
        self.assertIn("mutating protected code/state files", tampered.stderr)

        # Restore file; level mismatch (LIGHT_E dispatched, FULL_E recorded) MUST fail!
        self.code_file.write_text("def score(x):\n    return x * 2\n", encoding="utf-8")
        lvl_mismatch = run_cli(
            LTRO,
            "record-e",
            "--project",
            str(self.proj),
            "--task",
            te,
            "--target-id",
            "impl-v1",
            "--level",
            "FULL_E",
            "--verdict",
            "ACCEPT",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.yaml_s1),
            "--data-ref",
            "dev-v1",
            "--eval-ref",
            "eval-v1",
            "--slice",
            "mask+metric",
            "--evidence",
            "Fixtures passed",
        )
        self.assertNotEqual(lvl_mismatch.returncode, 0)
        self.assertIn("Level mismatch", lvl_mismatch.stderr)

        # Valid LIGHT_E ACCEPT -> E-0001
        ok_e = run_cli(
            LTRO,
            "record-e",
            "--project",
            str(self.proj),
            "--task",
            te,
            "--target-id",
            "impl-v1",
            "--level",
            "LIGHT_E",
            "--verdict",
            "ACCEPT",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.yaml_s1),
            "--data-ref",
            "dev-v1",
            "--eval-ref",
            "eval-v1",
            "--slice",
            "mask+metric",
            "--evidence",
            "Fixtures passed",
        )
        self.assertEqual(ok_e.returncode, 0, ok_e.stderr)

        # YAML multi-line seeds list change reuses E-0001 cleanly!
        yaml_seed_ok = run_cli(
            LTRO,
            "check-e",
            "--project",
            str(self.proj),
            "--e-accept-id",
            "E-0001",
            "--required-level",
            "LIGHT_E",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.yaml_s2),
            "--data-ref",
            "dev-v1",
            "--eval-ref",
            "eval-v1",
        )
        self.assertEqual(yaml_seed_ok.returncode, 0, yaml_seed_ok.stderr)

        # Revoke E-0001 updates thread status to REVOKED and blocks duplicate revoke
        rev1 = run_cli(
            LTRO,
            "revoke-e",
            "--project",
            str(self.proj),
            "--e-accept-id",
            "E-0001",
            "--reason",
            "Non-BOS offset bug",
            "--evidence",
            "runs/repro.json",
        )
        self.assertEqual(rev1.returncode, 0, rev1.stderr)
        ledger = json.loads((self.proj / ".ltro" / "ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(ledger["gate_e_threads"]["impl-v1"]["status"], "REVOKED")
        rev2 = run_cli(
            LTRO,
            "revoke-e",
            "--project",
            str(self.proj),
            "--e-accept-id",
            "E-0001",
            "--reason",
            "Duplicate",
            "--evidence",
            "runs/repro.json",
        )
        self.assertNotEqual(rev2.returncode, 0)

    def test_gate_f_dev_run_rejection_claims_completeness_missing_evidence_and_holdout_lifecycle(self) -> None:
        # Pass FULL_E on dev & confirm-1
        def pass_full_e(target_id: str, data_ref: str) -> str:
            d = run_cli(
                LTRO,
                "dispatch",
                "--project",
                str(self.proj),
                "--node",
                "gate-e",
                "--intent",
                "final-gate",
                "--target-id",
                target_id,
                "--e-level",
                "FULL_E",
                "--e-slice",
                "full",
                "--code-paths",
                str(self.code_file),
                "--config-file",
                str(self.cfg_seed1),
                "--question-scope",
                f"FULL_E for {data_ref}",
            )
            self.assertEqual(d.returncode, 0, d.stderr)
            tid = self._extract_task_id(d.stdout)
            r = run_cli(
                LTRO,
                "record-e",
                "--project",
                str(self.proj),
                "--task",
                tid,
                "--target-id",
                target_id,
                "--level",
                "FULL_E",
                "--verdict",
                "ACCEPT",
                "--code-paths",
                str(self.code_file),
                "--config-file",
                str(self.cfg_seed1),
                "--data-ref",
                data_ref,
                "--eval-ref",
                "official-eval-v1",
                "--slice",
                "full",
                "--evidence",
                "Full check passed",
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.split("`")[-2]

        e_dev = pass_full_e("dev-full-v1", "dev-v1")
        e_c1 = pass_full_e("c1-full-v1", "confirm-1")

        # Run a DEV formal run and prove freeze-f REJECTS non-holdout dev runs (Issue 4)
        ddev = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "experiment",
            "--intent",
            "broaden-claim",
            "--e-accept-id",
            e_dev,
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.cfg_seed1),
            "--data-ref",
            "dev-v1",
            "--eval-ref",
            "official-eval-v1",
            "--question-scope",
            "Formal dev run",
        )
        self.assertEqual(ddev.returncode, 0, ddev.stderr)
        tdev = self._extract_task_id(ddev.stdout)
        self.assertEqual(
            run_cli(
                LTRO,
                "record-run",
                "--project",
                str(self.proj),
                "--task",
                tdev,
                "--run-id",
                "DEV-RUN-1",
                "--status",
                "COMPLETED",
                "--summary",
                "+6pp on dev",
                "--artifact",
                "runs/dev1.json",
            ).returncode,
            0,
        )
        claims_file = write_json(
            self.proj / "claims.json",
            [
                {"claim": "Improves low-FPR recall", "claim_type": "effectiveness"},
                {"claim": "Gain arises from gradient norm", "claim_type": "mechanistic_attribution"},
            ],
        )
        dev_freeze = run_cli(
            LTRO,
            "freeze-f",
            "--project",
            str(self.proj),
            "--freeze-id",
            "FRZ-DEV",
            "--candidate-ref",
            "c1-full-v1",
            "--claims-json",
            claims_file,
            "--config-ref",
            "cfg_s1.json",
            "--e-accept-id",
            e_dev,
            "--benchmark-run-id",
            "DEV-RUN-1",
            "--holdout-split",
            "confirm-1",
        )
        self.assertNotEqual(dev_freeze.returncode, 0)
        self.assertIn("not a sealed holdout run", dev_freeze.stderr)

        # Crashed holdout run does NOT seal confirm-1 or require --sealed-output (Issue 6)
        dc_fail = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "experiment",
            "--intent",
            "final-gate",
            "--e-accept-id",
            e_c1,
            "--holdout-split",
            "confirm-1",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.cfg_seed1),
            "--data-ref",
            "confirm-1",
            "--eval-ref",
            "official-eval-v1",
            "--question-scope",
            "Attempt 1 on confirm-1 (OOM)",
        )
        self.assertEqual(dc_fail.returncode, 0, dc_fail.stderr)
        tc_fail = self._extract_task_id(dc_fail.stdout)
        rec_fail = run_cli(
            LTRO,
            "record-run",
            "--project",
            str(self.proj),
            "--task",
            tc_fail,
            "--run-id",
            "BENCH-OOM",
            "--status",
            "FAILED",
        )
        self.assertEqual(rec_fail.returncode, 0, rec_fail.stderr)

        # Successful holdout run on confirm-1 seals it
        dc_ok = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "experiment",
            "--intent",
            "final-gate",
            "--e-accept-id",
            e_c1,
            "--holdout-split",
            "confirm-1",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.cfg_seed1),
            "--data-ref",
            "confirm-1",
            "--eval-ref",
            "official-eval-v1",
            "--question-scope",
            "Frozen Benchmark on confirm-1",
        )
        self.assertEqual(dc_ok.returncode, 0, dc_ok.stderr)
        tc_ok = self._extract_task_id(dc_ok.stdout)
        sealed_raw = self.proj / "sealed-holdout" / "confirm1_raw.json"
        write_json(sealed_raw, {"fpr_1pct_recall": 0.892, "baseline": 0.810})
        self.assertEqual(
            run_cli(
                LTRO,
                "record-run",
                "--project",
                str(self.proj),
                "--task",
                tc_ok,
                "--run-id",
                "BENCH-01",
                "--status",
                "COMPLETED",
                "--sealed-output",
                str(sealed_raw),
            ).returncode,
            0,
        )

        # Repeated run on already-SEALED confirm-1 MUST be blocked (Issue 6)
        rerun_sealed = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "experiment",
            "--intent",
            "final-gate",
            "--e-accept-id",
            e_c1,
            "--holdout-split",
            "confirm-1",
            "--code-paths",
            str(self.code_file),
            "--config-file",
            str(self.cfg_seed1),
            "--data-ref",
            "confirm-1",
            "--eval-ref",
            "official-eval-v1",
            "--question-scope",
            "Illegal second run on confirm-1",
        )
        self.assertNotEqual(rerun_sealed.returncode, 0)
        self.assertIn("must be `FRESH`", rerun_sealed.stderr)

        # Freeze FRZ-01 (and verify overwriting FRZ-01 is blocked — Issue 4)
        self.assertEqual(
            run_cli(
                LTRO,
                "freeze-f",
                "--project",
                str(self.proj),
                "--freeze-id",
                "FRZ-01",
                "--candidate-ref",
                "c1-full-v1",
                "--claims-json",
                claims_file,
                "--config-ref",
                "cfg_s1.json",
                "--e-accept-id",
                e_c1,
                "--benchmark-run-id",
                "BENCH-01",
                "--holdout-split",
                "confirm-1",
            ).returncode,
            0,
        )
        dup_frz = run_cli(
            LTRO,
            "freeze-f",
            "--project",
            str(self.proj),
            "--freeze-id",
            "FRZ-01",
            "--candidate-ref",
            "c1-full-v1",
            "--claims-json",
            claims_file,
            "--config-ref",
            "cfg_s1.json",
            "--e-accept-id",
            e_c1,
            "--benchmark-run-id",
            "BENCH-01",
            "--holdout-split",
            "confirm-1",
        )
        self.assertNotEqual(dup_frz.returncode, 0)
        self.assertIn("immutable", dup_frz.stderr)

        # Dispatch Gate F
        df1 = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "gate-f",
            "--intent",
            "final-gate",
            "--freeze-id",
            "FRZ-01",
            "--question-scope",
            "Audit FRZ-01",
        )
        self.assertEqual(df1.returncode, 0, df1.stderr)
        tf1 = self._extract_task_id(df1.stdout)
        sealed_items = self.proj / "sealed-holdout" / "gf1_items.json"
        write_json(sealed_items, {"items": [1, 2, 3]})

        # Issue 5a: omitting frozen mechanistic claim in claims-audit MUST fail!
        omitted_claims = write_json(
            self.proj / "claims_omitted.json",
            [{"claim": "Improves low-FPR recall", "claim_type": "effectiveness", "evidence_type_matched": True, "supported": True}],
        )
        rubrics_pass = write_json(
            self.proj / "r_pass.json",
            [{"rubric": "R1", "criterion": "+5pp", "evidence": "+8.2pp", "artifact_path": "sealed-holdout/confirm1_raw.json", "grade": "PASS"}],
        )
        omit_res = run_cli(
            LTRO,
            "record-f",
            "--project",
            str(self.proj),
            "--task",
            tf1,
            "--freeze-id",
            "FRZ-01",
            "--verdict",
            "ACCEPT",
            "--rubrics-json",
            rubrics_pass,
            "--claims-audit-json",
            omitted_claims,
            "--rationale",
            "Sneaky omission",
            "--sealed-details-path",
            str(sealed_items),
        )
        self.assertNotEqual(omit_res.returncode, 0)
        self.assertIn("match every frozen", omit_res.stderr)

        # Issue 5b: REJECT with MISSING_EVIDENCE rubric row having empty artifact_path MUST SUCCEED!
        rubrics_missing = write_json(
            self.proj / "r_missing.json",
            [
                {"rubric": "R1", "criterion": "+5pp", "evidence": "+8.2pp", "artifact_path": "sealed-holdout/confirm1_raw.json", "grade": "PASS"},
                {"rubric": "R3", "criterion": "Rival control", "evidence": "Not run", "artifact_path": "", "grade": "MISSING_EVIDENCE"},
            ],
        )
        claims_full_reject = write_json(
            self.proj / "claims_rej.json",
            [
                {"claim": "Improves low-FPR recall", "claim_type": "effectiveness", "evidence_type_matched": True, "supported": True},
                {"claim": "Gain arises from gradient norm", "claim_type": "mechanistic_attribution", "evidence_type_matched": False, "supported": False, "rival_distinguished": False},
            ],
        )
        rej_ok = run_cli(
            LTRO,
            "record-f",
            "--project",
            str(self.proj),
            "--task",
            tf1,
            "--freeze-id",
            "FRZ-01",
            "--verdict",
            "REJECT",
            "--rubrics-json",
            rubrics_missing,
            "--claims-audit-json",
            claims_full_reject,
            "--rationale",
            "Mechanistic attribution lacks rival control; effectiveness holds",
            "--sealed-details-path",
            str(sealed_items),
        )
        self.assertEqual(rej_ok.returncode, 0, rej_ok.stderr)

        # Issue 6: On SEALED_REJECTED confirm-1, changing candidate_ref is BLOCKED,
        # while narrowing claims on the exact same candidate/config/run is ALLOWED!
        narrow_claims = write_json(
            self.proj / "claims_narrow.json",
            [{"claim": "Improves low-FPR recall", "claim_type": "effectiveness"}],
        )
        bad_steer = run_cli(
            LTRO,
            "freeze-f",
            "--project",
            str(self.proj),
            "--freeze-id",
            "FRZ-STEER",
            "--candidate-ref",
            "c1-full-v2-tuned",
            "--claims-json",
            narrow_claims,
            "--config-ref",
            "cfg_s1.json",
            "--e-accept-id",
            e_c1,
            "--benchmark-run-id",
            "BENCH-01",
            "--holdout-split",
            "confirm-1",
        )
        self.assertNotEqual(bad_steer.returncode, 0)
        self.assertIn("only to narrow claims", bad_steer.stderr.lower())

        ok_narrow_frz = run_cli(
            LTRO,
            "freeze-f",
            "--project",
            str(self.proj),
            "--freeze-id",
            "FRZ-02",
            "--candidate-ref",
            "c1-full-v1",
            "--claims-json",
            narrow_claims,
            "--config-ref",
            "cfg_s1.json",
            "--e-accept-id",
            e_c1,
            "--benchmark-run-id",
            "BENCH-01",
            "--holdout-split",
            "confirm-1",
        )
        self.assertEqual(ok_narrow_frz.returncode, 0, ok_narrow_frz.stderr)

        df2 = run_cli(
            LTRO,
            "dispatch",
            "--project",
            str(self.proj),
            "--node",
            "gate-f",
            "--intent",
            "final-gate",
            "--freeze-id",
            "FRZ-02",
            "--question-scope",
            "Audit narrowed FRZ-02",
        )
        self.assertEqual(df2.returncode, 0, df2.stderr)
        tf2 = self._extract_task_id(df2.stdout)
        narrow_audit = write_json(
            self.proj / "claims_narrow_ok.json",
            [{"claim": "Improves low-FPR recall", "claim_type": "effectiveness", "evidence_type_matched": True, "supported": True}],
        )
        self.assertEqual(
            run_cli(
                LTRO,
                "record-f",
                "--project",
                str(self.proj),
                "--task",
                tf2,
                "--freeze-id",
                "FRZ-02",
                "--verdict",
                "ACCEPT",
                "--rubrics-json",
                rubrics_pass,
                "--claims-audit-json",
                narrow_audit,
                "--rationale",
                "Narrowed effectiveness claim verified on confirm-1",
                "--sealed-details-path",
                str(sealed_items),
            ).returncode,
            0,
        )

        # Issue 6: Downgrading confirm-1 AFTER ACCEPT cascades invalidation and blocks `close --mode delivered`!
        self.assertEqual(
            run_cli(
                LTRO,
                "downgrade-holdout",
                "--project",
                str(self.proj),
                "--split",
                "confirm-1",
                "--reason",
                "Center accidentally read sealed confirm-1 items",
            ).returncode,
            0,
        )
        blocked_close = run_cli(
            LTRO,
            "close",
            "--project",
            str(self.proj),
            "--mode",
            "delivered",
            "--gate-f-id",
            "GF-0002",
            "--reason",
            "Try delivering after holdout contamination",
        )
        self.assertNotEqual(blocked_close.returncode, 0)
        self.assertIn("invalidated", blocked_close.stderr)

    def test_early_stop_banner_and_installer(self) -> None:
        es = run_cli(
            LTRO,
            "close",
            "--project",
            str(self.proj),
            "--mode",
            "early_stop",
            "--reason",
            "Budget exhausted before final confirmation",
        )
        self.assertEqual(es.returncode, 0, es.stderr)
        self.assertIn("NOT FINAL-GATE APPROVED", (self.proj / "STATE.md").read_text(encoding="utf-8"))

        ws = Path(self._tmp.name) / "ws"
        ws.mkdir()
        inst = run_cli(
            INSTALLER,
            "--target",
            "antigravity-workspace",
            "--workspace",
            str(ws),
            "--mode",
            "copy",
        )
        self.assertEqual(inst.returncode, 0, inst.stderr)
        installed_dir = ws / ".agents" / "skills" / "long-trace-research-orchestration"
        self.assertTrue((installed_dir / "SKILL.md").is_file())
        self.assertTrue((installed_dir / "scripts" / "ltro.py").is_file())
        self.assertEqual(
            (installed_dir / "prompts" / "00-center.md").read_text(encoding="utf-8"),
            (REPO_ROOT / "prompts" / "00-center.md").read_text(encoding="utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
