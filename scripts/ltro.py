#!/usr/bin/env python3
"""Deterministic state-machine & hard-rail CLI for Long Trace Research Orchestration (ltro).

Enforces every hard invariant from `outputs/科研编排方案.md` and `outputs/prompt-design-plan.md`
while loading the 9 English node prompts verbatim from `prompts/` without modification.
Zero external dependencies (Python 3.10+ stdlib only).
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import uuid

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

if __package__:
    from . import experiments, knowledge, storage
else:
    import experiments, knowledge, storage

try:
    import fcntl  # type: ignore[attr-defined]
except ImportError:
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt  # type: ignore[import-not-found]
except ImportError:
    msvcrt = None  # type: ignore[assignment]

SKILL_ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = SKILL_ROOT / "prompts"
RESOURCES_DIR = SKILL_ROOT / "resources"

NODE_PROMPT_FILES: dict[str, str] = {
    "center": "00-center.md",
    "explore": "01-explore.md",
    "gate-t": "02-gate-t-theory-review.md",
    "eng-implement": "03-eng-implement.md",
    "gate-e": "04-gate-e-verify.md",
    "experiment": "05-experiment.md",
    "rebuttal": "06-rebuttal.md",
    "synthesis": "07-synthesis.md",
    "gate-f": "08-gate-f-final-review.md",
}

DISPATCH_NODES = tuple(k for k in NODE_PROMPT_FILES if k != "center")
INTENTS = ("explore", "broaden-claim", "final-gate")
DISPATCH_STATUSES = ("PLANNED", "IN_PROGRESS", "PENDING_COLLECTION", "COLLECTED")
ALLOWED_MARK_TRANSITIONS: dict[str, set[str]] = {
    "PLANNED": {"IN_PROGRESS"},
    "IN_PROGRESS": {"PENDING_COLLECTION", "COLLECTED"},
    "PENDING_COLLECTION": {"COLLECTED"},
    "COLLECTED": {"COLLECTED"},
}
VERDICTS = ("ACCEPT", "REJECT")
E_LEVELS = ("LIGHT_E", "FULL_E")
EVIDENCE_STRENGTHS = ("clue", "local_empirical", "broadened_check")
FINDING_STATUSES = ("SUPPORTED", "CONFLICTED", "UNRESOLVED", "SYNTHESIS_CLUE")
FINDING_KINDS = ("empirical", "explanation", "clue")
RUBRIC_GRADES = ("PASS", "FAIL", "MISSING_EVIDENCE")
CLAIM_TYPES = ("effectiveness", "scope_broadening", "mechanistic_attribution")
T_BLOCKING_CATEGORIES = ("logic_math_break", "definition_degeneracy", "head_on_contradiction")
T_REQUIRED_DIAGNOSTICS = (
    "blind_areas",
    "innovation_standard",
    "orthogonality",
    "competing_explanations_and_controls",
)
NO_CODE_EDIT_NODES = {"explore", "gate-t", "gate-e", "experiment", "rebuttal", "synthesis", "gate-f"}
MAX_REREVIEW_ROUNDS = 2
DEFAULT_SEED_KEYS = ("seed", "random_seed", "seeds")
IGNORED_DIR_NAMES = {"__pycache__", ".git", ".ltro", ".venv", "venv", "node_modules"}
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
LOCK_TIMEOUT_SECONDS = 15.0

INPUT_SCHEMAS: dict[str, dict[str, Any]] = {
    "t-diagnostics": {
        "flag": "record-t --diagnostics-json",
        "description": "Mandatory 4 non-blocking Gate T diagnostics on Round 0 (partial delta allowed on re-review rounds 1–2).",
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Gate T Diagnostics",
            "type": "object",
            "required": list(T_REQUIRED_DIAGNOSTICS),
            "properties": {
                "blind_areas": {"type": "string", "minLength": 1},
                "innovation_standard": {"type": "string", "minLength": 1},
                "orthogonality": {"type": "string", "minLength": 1},
                "competing_explanations_and_controls": {"type": "string", "minLength": 1},
            },
            "additionalProperties": True,
        },
        "example": {
            "blind_areas": "Hidden premise on token-length invariance; fails if rewrite ratio > 50%.",
            "innovation_standard": "Mechanism upgrade over uniform masking; needs cross-family check for paradigm bar.",
            "orthogonality": "Complements gradient-clipping papers; can replace the heuristic mask module.",
            "competing_explanations_and_controls": "Gradient direction vs. norm coupling; control by matching norm while randomizing direction.",
        },
    },
    "t-blocking": {
        "flag": "record-t --blocking-json",
        "description": "Verifiable hard-flaw blocking items for Gate T REJECT (never motivation, novelty, or unexhausted rivals).",
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Gate T Blocking Items",
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["category", "location", "fix"],
                "properties": {
                    "category": {"type": "string", "enum": list(T_BLOCKING_CATEGORIES)},
                    "location": {"type": "string", "minLength": 1},
                    "fix": {"type": "string", "minLength": 1},
                },
                "additionalProperties": True,
            },
        },
        "example": [
            {
                "category": "logic_math_break",
                "location": "Derivation Eq. (3)",
                "fix": "Normalize by active non-padding token count instead of sequence length.",
            }
        ],
    },
    "e-blocking": {
        "flag": "record-e --blocking-json",
        "description": "Reproducible failing test cases or numerical discrepancies for Gate E REJECT.",
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Gate E Blocking Items",
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["case", "detail"],
                "properties": {
                    "case": {"type": "string", "minLength": 1},
                    "detail": {"type": "string", "minLength": 1},
                },
                "additionalProperties": True,
            },
        },
        "example": [
            {
                "case": "fixtures/non_bos_sample.json",
                "detail": "Label mask shifted by +1 when tokenizer omits BOS token (expected span [0,4), got [1,5)).",
            }
        ],
    },
    "f-claims": {
        "flag": "freeze-f --claims-json",
        "description": "Immutable list of final claims and their claim types frozen before Gate F.",
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Gate F Frozen Claims",
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["claim", "claim_type"],
                "properties": {
                    "claim": {"type": "string", "minLength": 1},
                    "claim_type": {"type": "string", "enum": list(CLAIM_TYPES)},
                },
                "additionalProperties": True,
            },
        },
        "example": [
            {
                "claim": "Improves recall at 1% FPR by >= 5pp across paraphrase splits",
                "claim_type": "effectiveness",
            }
        ],
    },
    "f-rubrics": {
        "flag": "record-f --rubrics-json",
        "description": "Per-Rubric Gate F grades with on-disk artifact paths (artifact_path must exist on disk for PASS/FAIL; may be empty for MISSING_EVIDENCE).",
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Gate F Rubrics Table",
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["rubric", "criterion", "evidence", "artifact_path", "grade"],
                "properties": {
                    "rubric": {"type": "string", "minLength": 1},
                    "criterion": {"type": "string", "minLength": 1},
                    "evidence": {"type": "string", "minLength": 1},
                    "artifact_path": {"type": "string"},
                    "grade": {"type": "string", "enum": list(RUBRIC_GRADES)},
                },
                "additionalProperties": True,
            },
        },
        "example": [
            {
                "rubric": "R1",
                "criterion": "+5pp recall @ 1% FPR vs baseline",
                "evidence": "+8.2pp (0.892 vs 0.810 recomputed)",
                "artifact_path": "sealed-holdout/confirm1_raw.json",
                "grade": "PASS",
            }
        ],
    },
    "f-claims-audit": {
        "flag": "record-f --claims-audit-json",
        "description": "Gate F Claim-to-Evidence Type Audit matching every frozen (claim, claim_type) entry verbatim; mechanistic_attribution requires rival_distinguished=true for ACCEPT.",
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Gate F Claims Audit",
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["claim", "claim_type", "evidence_type_matched", "supported"],
                "properties": {
                    "claim": {"type": "string", "minLength": 1},
                    "claim_type": {"type": "string", "enum": list(CLAIM_TYPES)},
                    "evidence_type_matched": {"type": "boolean"},
                    "supported": {"type": "boolean"},
                    "rival_distinguished": {"type": "boolean"},
                },
                "additionalProperties": True,
            },
        },
        "example": [
            {
                "claim": "Improves recall at 1% FPR by >= 5pp across paraphrase splits",
                "claim_type": "effectiveness",
                "evidence_type_matched": True,
                "supported": True,
            }
        ],
    },
}


class GuardError(Exception):
    """Raised when a hard invariant or pre-dispatch gate blocks an action."""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fail(msg: str, code: int = 2) -> int:
    print(f"[BLOCKED] {msg}", file=sys.stderr)
    return code


def validate_safe_id(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned or ".." in cleaned or not SAFE_ID_RE.fullmatch(cleaned):
        raise GuardError(
            f"Invalid {label} `{value}`: must match `[A-Za-z0-9][A-Za-z0-9._-]*` and contain no `..`."
        )
    return cleaned


def _is_nonempty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


@contextmanager
def project_lock(
    project: Path,
    *,
    shared: bool = False,
    create: bool = False,
    timeout: float = LOCK_TIMEOUT_SECONDS,
) -> Iterator[None]:
    """Cross-platform lock on persistent `.ltro/ledger.lock` protecting concurrent CLI access."""
    lock_dir = project / ".ltro"
    if create:
        lock_dir.mkdir(parents=True, exist_ok=True)
    elif not lock_dir.is_dir():
        raise GuardError(f"Not an initialized ltro project (missing {ledger_path(project)}). Run `ltro.py init` first.")
    lock_file = lock_dir / "ledger.lock"
    fh = lock_file.open("a+b")
    acquired = False
    deadline = time.monotonic() + timeout
    delay = 0.005
    try:
        if fcntl is not None:
            mode = (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB
            while True:
                try:
                    fcntl.flock(fh.fileno(), mode)
                    acquired = True
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise GuardError(
                            f"Timed out after {timeout:.1f}s waiting for project lock `{lock_file}`."
                        )
                    time.sleep(delay)
                    delay = min(delay * 1.5, 0.05)
        elif msvcrt is not None:
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write(b"\0")
                fh.flush()
            fh.seek(0)
            while True:
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise GuardError(
                            f"Timed out after {timeout:.1f}s waiting for project lock `{lock_file}`."
                        )
                    time.sleep(delay)
                    delay = min(delay * 1.5, 0.05)
        yield
    finally:
        if acquired:
            try:
                if fcntl is not None:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                elif msvcrt is not None:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        fh.close()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def load_json_file(path: Path, schema_name: str | None = None) -> Any:
    hint = f" Hint: run `ltro.py schema {schema_name}`." if schema_name else ""
    if not path.is_file():
        raise GuardError(f"JSON file not found: {path}.{hint}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GuardError(f"Invalid JSON in {path}: {exc}.{hint}") from exc


def ledger_path(project: Path) -> Path:
    return storage.path(project)


def load_ledger(project: Path) -> dict[str, Any]:
    storage.recover(project)
    return storage.load(project)


def next_id(ledger: dict[str, Any], counter_key: str, prefix: str) -> str:
    counters = ledger.setdefault("counters", {})
    val = int(counters.get(counter_key, 0)) + 1
    counters[counter_key] = val
    return f"{prefix}-{val:04d}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_path(project: Path, raw_path: str) -> str:
    p = Path(raw_path)
    if not p.is_absolute():
        p = project / p
    p = p.resolve()
    if not p.exists():
        raise GuardError(f"Required path does not exist on disk: {raw_path}")
    if p.is_file():
        return sha256_file(p)
    digest, _ = hash_code_paths(project, [str(p)], require_nonempty=True)
    return digest


def expand_paths(project: Path, raw_paths: list[str]) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_paths:
        p = Path(raw)
        if not p.is_absolute():
            p = project / p
        p = p.resolve()
        if not p.exists():
            raise GuardError(f"Path does not exist: {raw}")
        if p.is_file():
            if p not in seen:
                seen.add(p)
                files.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if any(part in IGNORED_DIR_NAMES for part in child.parts):
                    continue
                if child.is_file() and child.suffix != ".pyc" and child not in seen:
                    seen.add(child)
                    files.append(child)
    return sorted(files, key=lambda x: str(x))


def rel_key(project: Path, path: Path) -> str:
    proj_res = project.resolve()
    res = path.resolve()
    try:
        return res.relative_to(proj_res).as_posix()
    except ValueError:
        return res.as_posix()


def hash_code_paths(project: Path, raw_paths: list[str], require_nonempty: bool = False) -> tuple[str, list[str]]:
    if not raw_paths:
        if require_nonempty:
            raise GuardError("`--code-paths` must specify at least one existing code/eval file.")
        return "NONE", []
    files = expand_paths(project, raw_paths)
    if require_nonempty and not files:
        raise GuardError("`--code-paths` resolved to zero files; specify at least one code/eval file.")
    h = hashlib.sha256()
    rel_list: list[str] = []
    for f in files:
        label = rel_key(project, f)
        rel_list.append(label)
        h.update(label.encode("utf-8"))
        h.update(b"\0")
        h.update(sha256_file(f).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest(), rel_list


def _strip_json_seeds(obj: Any, seed_keys: set[str]) -> Any:
    if isinstance(obj, dict):
        return {
            k: _strip_json_seeds(v, seed_keys)
            for k, v in sorted(obj.items())
            if k.lower() not in seed_keys
        }
    if isinstance(obj, list):
        return [_strip_json_seeds(v, seed_keys) for v in obj]
    return obj


def hash_config_without_seeds(project: Path, config_raw: str | None, seed_keys: list[str]) -> str:
    if not config_raw:
        return "NONE"
    p = Path(config_raw)
    if not p.is_absolute():
        p = project / p
    p = p.resolve()
    if not p.is_file():
        raise GuardError(f"Config file not found: {config_raw}")
    text = p.read_text(encoding="utf-8")
    keys_lower = {k.strip().lower() for k in seed_keys if k.strip()}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        pattern = re.compile(r"^(\s*)([A-Za-z0-9_.-]+)\s*[:=](.*)$")
        kept_lines: list[str] = []
        skip_indent: int | None = None
        for line in text.splitlines():
            stripped = line.rstrip()
            if skip_indent is not None:
                if not stripped or stripped.lstrip().startswith("#"):
                    continue
                cur_indent = len(line) - len(line.lstrip(" "))
                if cur_indent > skip_indent:
                    continue
                skip_indent = None
            m = pattern.match(line)
            if m and m.group(2).lower() in keys_lower:
                if not m.group(3).strip():
                    skip_indent = len(m.group(1))
                continue
            kept_lines.append(stripped)
        canonical = "\n".join(kept_lines)
    else:
        canonical = json.dumps(_strip_json_seeds(parsed, keys_lower), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_e_fingerprint(
    project: Path,
    code_paths: list[str],
    config_file: str | None,
    seed_keys: list[str],
    data_ref: str,
    eval_ref: str,
    require_code_paths: bool = True,
) -> dict[str, Any]:
    code_hash, normalized_files = hash_code_paths(project, code_paths, require_nonempty=require_code_paths)
    config_hash = hash_config_without_seeds(project, config_file, seed_keys)
    norm_cfg = (
        rel_key(project, Path(config_file) if Path(config_file).is_absolute() else project / config_file)
        if config_file
        else ""
    )
    combined = hashlib.sha256(
        json.dumps(
            {
                "code_hash": code_hash,
                "config_hash": config_hash,
                "data_ref": data_ref.strip(),
                "eval_ref": eval_ref.strip(),
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return {
        "combined": combined,
        "code_hash": code_hash,
        "code_files": normalized_files,
        "config_file": norm_cfg,
        "config_hash": config_hash,
        "seed_keys": sorted({k.strip() for k in seed_keys if k.strip()}),
        "data_ref": data_ref.strip(),
        "eval_ref": eval_ref.strip(),
    }


def load_verbatim_prompt(node: str) -> str:
    fname = NODE_PROMPT_FILES.get(node)
    if not fname:
        raise GuardError(f"Unknown node: {node}")
    p = PROMPTS_DIR / fname
    if not p.is_file():
        raise GuardError(f"Missing immutable prompt file: {p}")
    return p.read_text(encoding="utf-8")


def ensure_inside_sealed_holdout(project: Path, raw_path: str) -> Path:
    sealed_dir = (project / "sealed-holdout").resolve()
    p = Path(raw_path)
    if not p.is_absolute():
        p = project / p
    p = p.resolve()
    try:
        p.relative_to(sealed_dir)
    except ValueError as exc:
        raise GuardError(f"Holdout artifact must reside inside `{sealed_dir}`, got `{p}`.") from exc
    return p


def resolve_existing_artifact(project: Path, raw_path: str) -> Path:
    p = Path(raw_path)
    if not p.is_absolute():
        p = project / p
    p = p.resolve()
    if not p.exists():
        raise GuardError(f"Artifact path does not exist on disk: `{raw_path}`.")
    return p


def verify_freeze_integrity(project: Path, fr: dict[str, Any]) -> list[str]:
    """Fail-closed verification of every SHA-256 frozen hash recorded in a Gate F freeze manifest."""
    errors: list[str] = []
    manifest_rel = fr.get("manifest_path", "")
    manifest_sha = fr.get("manifest_sha256", "")
    if not _is_nonempty_str(manifest_rel) or not _is_nonempty_str(manifest_sha):
        errors.append(f"freeze `{fr.get('freeze_id', '?')}` missing `manifest_path` or `manifest_sha256`")
    else:
        mp = project / manifest_rel
        if not mp.is_file():
            errors.append(f"freeze manifest missing on disk: {manifest_rel}")
        elif sha256_file(mp) != manifest_sha:
            errors.append(f"freeze manifest mutated on disk: {manifest_rel}")

    hashes = fr.get("frozen_hashes")
    if not isinstance(hashes, dict) or not hashes:
        errors.append(f"freeze `{fr.get('freeze_id', '?')}` missing `frozen_hashes` block")
        return errors

    def _check_required_path_hash(label: str, raw_p: Any, expected_sha: Any) -> None:
        if not _is_nonempty_str(raw_p):
            errors.append(f"frozen {label} path is missing or empty")
            return
        if not _is_nonempty_str(expected_sha) or expected_sha == "NONE":
            errors.append(f"frozen {label} SHA-256 is missing or NONE: {raw_p}")
            return
        try:
            actual = sha256_path(project, raw_p)
        except GuardError:
            errors.append(f"frozen {label} missing on disk: {raw_p}")
            return
        if actual != expected_sha:
            errors.append(f"frozen {label} SHA-256 mismatch (mutated after freeze): {raw_p}")

    _check_required_path_hash(
        "benchmark_artifact", fr.get("benchmark_artifact"), hashes.get("benchmark_artifact_sha256")
    )
    _check_required_path_hash("rubrics_ref", fr.get("rubrics_ref"), hashes.get("rubrics_sha256"))

    cfg_ref = fr.get("config_ref")
    if not _is_nonempty_str(cfg_ref):
        errors.append("frozen config_ref is missing or empty")
    elif cfg_ref != "NONE":
        _check_required_path_hash("config_ref", cfg_ref, hashes.get("config_sha256"))

    e_cfg_file = fr.get("e_config_file", "")
    if _is_nonempty_str(e_cfg_file):
        _check_required_path_hash("e_config_file", e_cfg_file, hashes.get("e_config_sha256"))

    cand_sha = hashes.get("candidate_artifact_sha256", "NONE")
    if _is_nonempty_str(cand_sha) and cand_sha != "NONE":
        _check_required_path_hash("candidate_ref", fr.get("candidate_ref"), cand_sha)

    code_map = hashes.get("code_files_sha256")
    if not isinstance(code_map, dict) or not code_map:
        errors.append("frozen `code_files_sha256` is missing or empty")
    else:
        for rel_code, expected_sha in code_map.items():
            _check_required_path_hash(f"code file `{rel_code}`", rel_code, expected_sha)

    expected_claims_sha = hashes.get("claims_sha256")
    if not _is_nonempty_str(expected_claims_sha) or expected_claims_sha == "NONE":
        errors.append("frozen `claims_sha256` is missing or NONE")
    else:
        claims_sha = hashlib.sha256(
            json.dumps(fr.get("claims", []), sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        if claims_sha != expected_claims_sha:
            errors.append("frozen claims SHA-256 mismatch")

    return errors


def snapshot_protected_files(
    project: Path,
    node: str,
    ledger: dict[str, Any],
    extra_code_paths: list[str],
    config_file: str | None,
) -> dict[str, str]:
    targets: list[Path] = []
    for fixed in ("STATE.md", "findings.md", "RESEARCH_BRIEF.md"):
        fp = (project / fixed).resolve()
        if fp.is_file():
            targets.append(fp)

    if node in NO_CODE_EDIT_NODES:
        raw_paths = list(extra_code_paths)
        if config_file:
            raw_paths.append(config_file)
        if not raw_paths:
            for rec in ledger.get("e_accepts", {}).values():
                if rec.get("status") == "VALID":
                    raw_paths.extend(rec["fingerprint"].get("code_files", []))
                    for fp in e_branches(rec).values():
                        if fp.get("config_file"):
                            raw_paths.append(fp["config_file"])
        for raw in raw_paths:
            p = Path(raw)
            if not p.is_absolute():
                p = project / p
            if p.exists():
                targets.extend(expand_paths(project, [str(p)]))

    snaps: dict[str, str] = {}
    for t in sorted(set(targets)):
        snaps[rel_key(project, t)] = sha256_file(t)
    return snaps


def _sync_managed_file_snapshots(
    ledger: dict[str, Any],
    rel_name: str,
    pre_hash: str | None,
    post_hash: str,
) -> None:
    """Sync legitimate Center writes to managed files while preserving real external tamper evidence."""
    for task in ledger.get("dispatches", {}).values():
        if task.get("status") == "COLLECTED":
            continue
        snaps = task.setdefault("guard_snapshots", {})
        if rel_name not in snaps:
            # A managed view missing at dispatch will first appear during this save.
            snaps[rel_name] = post_hash
            continue
        expected = snaps[rel_name]
        if pre_hash is None or expected != pre_hash:
            viol = f"Protected file mutated outside ltro.py: {rel_name}"
            viols = task.setdefault("guard_violations", [])
            if viol not in viols:
                viols.append(viol)
        else:
            snaps[rel_name] = post_hash


def verify_snapshot_guards(project: Path, task: dict[str, Any]) -> list[str]:
    violations: list[str] = list(task.get("guard_violations", []))
    snaps: dict[str, str] = task.get("guard_snapshots", {})
    for rel, old_hash in snaps.items():
        p = Path(rel)
        if not p.is_absolute():
            p = project / p
        if not p.is_file():
            violations.append(f"Protected file deleted: {rel}")
        else:
            new_hash = sha256_file(p)
            if new_hash != old_hash:
                violations.append(f"Protected file mutated by `{task['node']}`: {rel}")
    return violations


def e_level_satisfies(have_level: str, required_level: str) -> bool:
    if required_level == "LIGHT_E":
        return have_level in ("LIGHT_E", "FULL_E")
    return have_level == "FULL_E"


def e_branches(rec):
    return rec.get("branches") or {"default": rec["fingerprint"]}


def plan_e(project, code_paths, configs, keys, data_ref, eval_ref):
    if not data_ref.strip() or not eval_ref.strip():
        raise GuardError("Gate E dispatch requires --data-ref and --eval-ref.")
    branches = {}
    seen = set()
    for branch, cfg in configs.items():
        validate_safe_id(branch, "branch")
        fp = compute_e_fingerprint(project, code_paths, cfg, keys, data_ref, eval_ref)
        if fp["combined"] in seen:
            raise GuardError(f"Duplicate Gate E branch after seed stripping: {branch}.")
        seen.add(fp["combined"])
        branches[branch] = fp
    return branches


def verify_task_e(project, ledger, task):
    if task["node"] == "gate-e":
        plan = task.get("e_plan")
        if not plan:
            raise GuardError("Missing Gate E dispatch plan. Dispatch a fresh review.")
        fp = next(iter(plan["branches"].values()))
        current = plan_e(project, plan["code_paths"], plan["configs"], fp["seed_keys"], fp["data_ref"], fp["eval_ref"])
        if current != plan["branches"]:
            raise GuardError("Gate E branch fingerprint changed since dispatch.")
    if task["node"] != "experiment" or task.get("re_analysis_only"):
        return
    binding = task.get("e_binding")
    if not binding:
        raise GuardError("No recorded Gate E binding. Dispatch a fresh experiment.")
    fp = binding["fingerprint"]
    ok, msg, rec = check_e_coverage(
        project, ledger, task["e_accept_id"], binding["required_level"], task["code_paths"],
        task["config_file"], fp["seed_keys"], fp["data_ref"], fp["eval_ref"],
    )
    if not ok or rec["e_binding"] != binding:
        raise GuardError("Gate E binding changed since dispatch. " + msg)


def check_e_coverage(
    project: Path,
    ledger: dict[str, Any],
    e_accept_id: str,
    required_level: str,
    code_paths: list[str],
    config_file: str | None,
    seed_keys: list[str] | None,
    data_ref: str,
    eval_ref: str,
) -> tuple[bool, str, dict[str, Any] | None]:
    rec = ledger.get("e_accepts", {}).get(e_accept_id)
    if not rec:
        return False, f"Unknown Gate E ACCEPT id: {e_accept_id}", None
    if rec["status"] != "VALID":
        return False, f"Gate E ACCEPT `{e_accept_id}` is `{rec['status']}` (not VALID).", rec
    if not e_level_satisfies(rec["level"], required_level):
        return (
            False,
            f"Gate E ACCEPT `{e_accept_id}` has level `{rec['level']}`, but `{required_level}` is required.",
            rec,
        )
    expected = rec["fingerprint"]
    eff_seed_keys = expected.get("seed_keys", list(DEFAULT_SEED_KEYS))
    if seed_keys is not None and set(seed_keys) != set(eff_seed_keys):
        return False, "Cannot override the accepted Gate E --seed-keys policy.", rec
    fp = compute_e_fingerprint(
        project, code_paths, config_file, eff_seed_keys, data_ref, eval_ref, require_code_paths=True
    )
    mismatches: list[str] = []
    if fp["code_hash"] != expected["code_hash"]:
        mismatches.append("code_hash")
    matched = next((name for name, branch in e_branches(rec).items()
                    if fp["config_hash"] == branch["config_hash"]), None)
    if matched is None:
        mismatches.append("config_hash (non-seed config changed)")
    if fp["data_ref"] != expected["data_ref"]:
        mismatches.append(f"data_ref (`{fp['data_ref']}` != `{expected['data_ref']}`)")
    if fp["eval_ref"] != expected["eval_ref"]:
        mismatches.append(f"eval_ref (`{fp['eval_ref']}` != `{expected['eval_ref']}`)")
    if mismatches:
        return (
            False,
            f"Gate E ACCEPT `{e_accept_id}` does not cover current run; mismatches: {', '.join(mismatches)}.",
            rec,
        )
    binding = {
        "branch": matched, "required_level": required_level, "fingerprint": fp,
        "config_sha256": sha256_path(project, config_file) if config_file else "NONE",
    }
    return True, f"Covered by valid {e_accept_id} ({rec['level']}, branch {matched}).", {**rec, "e_binding": binding}


def finding_row(entry: dict, *, legacy: bool = False) -> str:
    def esc(s: str) -> str:
        return s.replace("|", "\\|").replace("\n", " ").strip()

    target = entry["target"]
    evidence = entry["evidence_path"]
    status = entry["status"]
    if not legacy:
        if entry.get("topic"):
            target += f" · topic={entry['topic']}"
        runs = entry.get("linked_runs") or ([entry["linked_run"]] if entry.get("linked_run") else [])
        if runs:
            evidence += " · linked_runs=" + ", ".join(runs)
        for kind, ids in entry.get("relations", {}).items():
            if ids:
                evidence += f" · {kind}=" + ", ".join(ids)
        for flag in ("legacy_unverified", "invalidated"):
            if entry.get(flag):
                status += f" [{flag.upper()} — not valid evidence]"
    return (
        f"| {esc(entry['finding_id'])} ({esc(entry['source'])}) | {esc(target)} | {esc(entry['kind'])} | "
        f"{esc(entry['expectation'])} | {esc(entry['observation'])} | `{esc(entry['strength'])}` | "
        f"`{esc(status)}` | `{esc(evidence)}` |\n"
    )


def render_findings_md(ledger: dict) -> str:
    template = (RESOURCES_DIR / "findings.template.md").read_text(encoding="utf-8")
    return template.rstrip() + "\n" + "".join(finding_row(entry) for entry in ledger["findings"])


def render_state_md(project: Path, ledger: dict[str, Any]) -> str:
    lines: list[str] = [
        "# STATE.md",
        "",
        "> Managed exclusively by Center via `scripts/ltro.py`. Subagents must never edit this file.",
        "",
        f"- **Problem & Rubrics**: `RESEARCH_BRIEF.md` ({ledger.get('rubrics_ref', 'RESEARCH_BRIEF.md')})",
        f"- **Program Status**: `{ledger['program_status']}`",
        f"- **Current Intent**: `{ledger['current_intent']}`",
        f"- **Current Position**: `{ledger['current_position']}`",
        f"- **Remaining Budget**: {ledger['budget']}",
        f"- **Last Updated**: `{ledger['updated_at']}`",
    ]
    if ledger["program_status"] == "STOPPED_UNVERIFIED":
        lines.append(f"- **Delivery Banner**: **NOT FINAL-GATE APPROVED** ({ledger.get('close_reason', '')})")
    elif ledger["program_status"] == "DELIVERED_F_ACCEPTED":
        lines.append(f"- **Delivery Banner**: `GATE-F ACCEPTED` via `{ledger.get('delivered_gate_f_id', '')}`")

    lines.extend(["", "## Active & Recent Dispatches"])
    dispatches = list(ledger.get("dispatches", {}).values())
    if not dispatches:
        lines.append("_None yet._")
    else:
        lines.append("| Task-ID | Node | Intent | Status | Target / Context | Deliverable |")
        lines.append("|---|---|---|---|---|---|")
        for d in dispatches[-12:]:
            ctx = d.get("target_id") or d.get("mode") or d.get("e_accept_id") or d.get("freeze_id") or "-"
            deliv = d.get("deliverable") or "-"
            lines.append(
                f"| `{d['task_id']}` | `{d['node']}` | `{d['intent']}` | `{d['status']}` | `{ctx}` | `{deliv}` |"
            )

    lines.extend(["", "## Pending Re-Reviews (<= 2 Rounds)"])
    pending_rr: list[str] = []
    for tid, th in ledger.get("gate_t_threads", {}).items():
        if th["status"] in ("OPEN_RE_REVIEW", "EXHAUSTED_NEEDS_ACTION"):
            r = th["last_round"]
            pending_rr.append(f"- `gate-t` `{tid}`: status=`{th['status']}`, completed_round=`{r}/2`")
    for eid, th in ledger.get("gate_e_threads", {}).items():
        if th["status"] in ("OPEN_RE_REVIEW", "EXHAUSTED_MUST_ROLLBACK"):
            r = th["last_round"]
            pending_rr.append(f"- `gate-e` `{eid}`: status=`{th['status']}`, completed_round=`{r}/2`")
    lines.extend(pending_rr if pending_rr else ["_None._"])

    lines.extend(["", "## Gate E Scopes"])
    e_recs = list(ledger.get("e_accepts", {}).values())
    if not e_recs:
        lines.append("_None._")
    else:
        lines.append("| E-ACCEPT | Level | Status | Slice | Data / Eval |")
        lines.append("|---|---|---|---|---|")
        for rec in e_recs[-10:]:
            fp = rec["fingerprint"]
            lines.append(
                f"| `{rec['e_accept_id']}` | `{rec['level']}` | `{rec['status']}` | {rec['slice']} | `{fp['data_ref']}` / `{fp['eval_ref']}` |"
            )

    lines.extend(["", "## Holdout Splits"])
    splits = ledger.get("holdout_splits", {})
    if not splits:
        lines.append("_None declared._")
    else:
        lines.append("| Split | Status | Sealed Artifact | Note |")
        lines.append("|---|---|---|---|")
        for name, info in splits.items():
            lines.append(
                f"| `{name}` | `{info['status']}` | `{info.get('sealed_path') or '-'}` | {info.get('note') or '-'} |"
            )

    revoked_alerts = ledger.get("alerts", [])
    if revoked_alerts:
        lines.extend(["", "## Active Alerts (Bug / Revocation)"])
        for a in revoked_alerts[-6:]:
            lines.append(f"- `{a['timestamp']}` {a['message']}")

    lines.extend(["", "## Current evidence and counterexamples"])
    context = knowledge.Evidence(ledger, project, sha256_file).context()
    lines.extend(["- " + row for row in knowledge.describe(context)] or ["_No current findings._"])
    lines.extend(["", "## Gate T diagnostics"])
    t_diags = [
        (tid, th)
        for tid, th in ledger.get("gate_t_threads", {}).items()
        if th.get("latest_diagnostics")
    ]
    if t_diags:
        for tid, th in t_diags[-3:]:
            d = th["latest_diagnostics"]
            lines.append(
                f"- `gate-t` `{tid}` (`{th['status']}`): Blind Areas: {d.get('blind_areas', '-')}; "
                f"Innovation: {d.get('innovation_standard', '-')}; Orthogonality: {d.get('orthogonality', '-')}\n"
                f"  - Competing explanations and controls: {d.get('competing_explanations_and_controls', '-')}"
            )
    if not t_diags:
        lines.append("_None yet._")

    lines.extend(["", "## Last Decision / Next Action"])
    lines.append(f"- {ledger.get('next_action', 'Choose the highest-leverage next step.')}")
    return "\n".join(lines) + "\n"


def save_ledger(project: Path, ledger: dict[str, Any], *, touch: bool = True) -> None:
    if touch:
        ledger["updated_at"] = utc_now()
    views = {}
    for name, text in (("STATE.md", render_state_md(project, ledger)), ("findings.md", render_findings_md(ledger))):
        previous = storage.file_digest(project / name)
        data = text.encode("utf-8")
        _sync_managed_file_snapshots(ledger, name, previous, storage.digest(data))
        views[name] = (previous, data)
    storage.save(project, ledger, views)


def output_path(project: Path, raw: str) -> Path:
    fp = (project / raw).resolve()
    if fp.is_relative_to(project / ".ltro") or fp in {project / name for name in (*storage.VIEWS, "RESEARCH_BRIEF.md")}:
        raise GuardError(f"Reserved LTRO path: {fp}")
    return fp


def cmd_export(args: argparse.Namespace) -> int:
    """Export a JSON snapshot to stdout or a new file."""
    project = Path(args.project).resolve()
    with project_lock(project, shared=True):
        ledger = storage.load(project)
        if args.out:
            target = output_path(project, args.out)
            if target.exists():
                raise GuardError(f"Export destination exists: {target}")
            atomic_write_json(target, ledger)
        else:
            print(json.dumps(ledger, indent=2, ensure_ascii=False))
    return 0


def cmd_rebuild(args: argparse.Namespace) -> int:
    """Regenerate Markdown views and retain guard violations."""
    project = Path(args.project).resolve()
    with project_lock(project):
        storage.recover(project, rebuilding=True)
        ledger = storage.load(project)
        save_ledger(project, ledger, touch=False)
    print("Rebuilt STATE.md and findings.md")
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    """Migrate a v3 JSON ledger into a new SQLite database."""
    project = Path(args.project).resolve()
    with project_lock(project):
        try:
            ledger = storage.read_legacy(project)
            for task in ledger["dispatches"].values():
                if task["status"] != "COLLECTED":
                    if not all(name in task.get("guard_snapshots", {}) for name in storage.VIEWS):
                        raise GuardError(f"Incomplete v3 guard snapshots for {task['task_id']}")
                    violations = verify_snapshot_guards(project, task)
                    if violations:
                        raise GuardError("v3 protected-file mismatch: " + ", ".join(violations))
            history = project / "findings.md"
            if history.is_file():
                lines = history.read_text(encoding="utf-8").splitlines()
                header = next((i for i, line in enumerate(lines) if line.startswith("|---|")), None)
                rows = [line for line in lines[header + 1:] if line.strip()] if header is not None else None
                if rows != [finding_row(f, legacy=True).rstrip() for f in ledger["findings"]]:
                    raise GuardError("v3 findings.md and ledger.json disagree. Resolve before migrating.")
            save_ledger(project, ledger, touch=False)
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            raise GuardError(f"Malformed v3 ledger: {exc}") from exc
    print("Migrated v3 ledger to SQLite. Original ledger.json retained.")
    return 0


def _check_active_task(task: dict[str, Any] | None, expected_node: str, task_id: str) -> None:
    if not task or task.get("node") != expected_node:
        raise GuardError(f"Task `{task_id}` is not a valid `{expected_node}` dispatch.")
    if task.get("status") not in ("IN_PROGRESS", "PENDING_COLLECTION"):
        raise GuardError(
            f"Task `{task_id}` has status `{task.get('status')}`; "
            "must be `IN_PROGRESS` or `PENDING_COLLECTION` to record."
        )


def _parse_seed_keys_arg(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    return [s.strip() for s in raw.split(",") if s.strip()]


# --- Subcommands -------------------------------------------------------------


def cmd_schema(args: argparse.Namespace) -> int:
    name = args.name
    if name == "list":
        if args.json:
            print(
                json.dumps(
                    {k: {"flag": v["flag"], "description": v["description"]} for k, v in INPUT_SCHEMAS.items()},
                    indent=2,
                )
            )
            return 0
        print("Available input JSON schemas (`ltro.py schema <name> [--example]`):")
        for k, v in INPUT_SCHEMAS.items():
            print(f"  - {k:16s} ({v['flag']}): {v['description']}")
        return 0

    if name == "all":
        payload = {k: (v["example"] if args.example else v) for k, v in INPUT_SCHEMAS.items()}
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    spec = INPUT_SCHEMAS.get(name)
    if not spec:
        return fail(f"Unknown schema `{name}`. Available: {', '.join(INPUT_SCHEMAS.keys())}, list, all.")
    if args.example:
        print(json.dumps(spec["example"], indent=2, ensure_ascii=False))
    else:
        print(json.dumps(spec, indent=2, ensure_ascii=False))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    splits = [validate_safe_id(s, "holdout split") for s in args.holdout_splits.split(",") if s.strip()]
    for sub in (".ltro", "gates/t", "gates/e", "gates/f", "runs", "fixtures", "sealed-holdout"):
        (project / sub).mkdir(parents=True, exist_ok=True)

    with project_lock(project, shared=False, create=True):
        lp = ledger_path(project)
        if storage.legacy_path(project).exists() and not lp.exists():
            raise GuardError("Legacy ledger.json detected. Run `ltro.py migrate --project <path>` first.")
        if not lp.exists() and not args.force and (project / "findings.md").is_file():
            history = (project / "findings.md").read_text(encoding="utf-8")
            template = (RESOURCES_DIR / "findings.template.md").read_text(encoding="utf-8")
            if history.strip() and history.strip() != template.strip():
                raise GuardError("Existing findings.md contains unmanaged history. Move it before initializing.")
        if lp.exists() and not args.force:
            return fail(f"Project already initialized at {project} (pass --force to reinitialize).")

        holdout_map = {
            s: {
                "status": "FRESH",
                "sealed_path": "",
                "note": "Uncontaminated holdout split",
                "last_rejected_freeze": "",
            }
            for s in splits
        }

        ledger: dict[str, Any] = {
            "schema_version": storage.VERSION,
            "research_question": args.question.strip(),
            "rubrics_ref": args.rubrics_ref,
            "budget": args.budget.strip(),
            "program_status": "ACTIVE",
            "current_intent": "explore",
            "current_position": "SELECTING",
            "next_action": "Confirm RESEARCH_BRIEF.md (Rubrics, Benchmark, fixtures, holdout splits), then pick first step.",
            "counters": {},
            "dispatches": {},
            "gate_t_threads": {},
            "gate_e_threads": {},
            "e_accepts": {},
            "runs": {},
            "freezes": {},
            "gate_f_verdicts": {},
            "holdout_splits": holdout_map,
            "findings": [],
            "alerts": [],
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }

        brief_path = project / "RESEARCH_BRIEF.md"
        if not brief_path.exists() or args.force:
            tpl = (RESOURCES_DIR / "RESEARCH_BRIEF.template.md").read_text(encoding="utf-8")
            brief_text = (
                tpl.replace("{{RESEARCH_QUESTION}}", args.question.strip())
                .replace("{{BUDGET}}", args.budget.strip())
                .replace("{{HOLDOUT_SPLITS}}", ", ".join(splits) if splits else "TBD")
            )
            atomic_write_text(brief_path, brief_text)

        save_ledger(project, ledger)
    print(f"Initialized ltro workspace at {project}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=True):
        ledger = load_ledger(project)

    active_dispatches = [d for d in ledger["dispatches"].values() if d["status"] != "COLLECTED"]
    pending_t = {
        k: v
        for k, v in ledger["gate_t_threads"].items()
        if v["status"] in ("OPEN_RE_REVIEW", "EXHAUSTED_NEEDS_ACTION")
    }
    pending_e = {
        k: v
        for k, v in ledger["gate_e_threads"].items()
        if v["status"] in ("OPEN_RE_REVIEW", "EXHAUSTED_MUST_ROLLBACK")
    }
    valid_e = {k: v for k, v in ledger["e_accepts"].items() if v["status"] == "VALID"}

    summary = {
        "project": str(project),
        "program_status": ledger["program_status"],
        "current_intent": ledger["current_intent"],
        "current_position": ledger["current_position"],
        "budget": ledger["budget"],
        "active_dispatches": active_dispatches,
        "pending_gate_t": pending_t,
        "pending_gate_e": pending_e,
        "valid_e_accepts": list(valid_e.keys()),
        "holdout_splits": ledger["holdout_splits"],
        "alerts": ledger.get("alerts", [])[-5:],
        "findings_count": len(ledger.get("findings", [])),
        "context": knowledge.Evidence(ledger, project, sha256_file).context(),
    }

    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    print(f"=== LTRO STATUS ({project}) ===")
    print(f"Program: {ledger['program_status']} | Intent: {ledger['current_intent']} | Position: {ledger['current_position']}")
    print(f"Budget : {ledger['budget']}")
    print(f"Active Dispatches ({len(active_dispatches)}):")
    for d in active_dispatches:
        print(f"  - {d['task_id']} [{d['status']}] node={d['node']} intent={d['intent']}")
    if pending_t or pending_e:
        print("Pending Re-Reviews (Priority on Resume):")
        for tid, th in pending_t.items():
            print(f"  - gate-t {tid}: {th['status']} (last round {th['last_round']}/{MAX_REREVIEW_ROUNDS})")
        for eid, th in pending_e.items():
            print(f"  - gate-e {eid}: {th['status']} (last round {th['last_round']}/{MAX_REREVIEW_ROUNDS})")
    print(f"Valid Gate E ACCEPTs: {', '.join(valid_e.keys()) or 'None'}")
    print("Holdout Splits:")
    for name, info in ledger["holdout_splits"].items():
        print(f"  - {name}: {info['status']} (sealed={info.get('sealed_path') or '-'})")
    for row in knowledge.describe(summary["context"]):
        print(f"  - {row}")
    if summary["alerts"]:
        print("Recent Alerts:")
        for a in summary["alerts"]:
            print(f"  ! [{a['timestamp']}] {a['message']}")
    return 0


def cmd_budget(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        ledger["budget"] = args.set.strip()
        save_ledger(project, ledger)
    print(f"Updated remaining budget -> {ledger['budget']}")
    return 0


def verified_freeze(project, ledger, freeze_id):
    """Apply the same eligibility checks at dispatch, start, collection and delivery."""
    fr = ledger["freezes"].get(freeze_id)
    if not fr:
        raise GuardError(f"Unknown freeze manifest `{freeze_id}`.")
    if fr.get("invalidated"):
        raise GuardError(f"Freeze `{freeze_id}` was invalidated by post-hoc bug revocation or holdout downgrade.")
    freeze_errs = verify_freeze_integrity(project, fr)
    if freeze_errs:
        raise GuardError("Freeze integrity check failed for `gate-f`:\n  - " + "\n  - ".join(freeze_errs))
    e_rec = ledger["e_accepts"].get(fr["e_accept_id"])
    if not e_rec or e_rec["status"] != "VALID" or e_rec["level"] != "FULL_E":
        raise GuardError(f"Freeze `{freeze_id}` lacks a VALID `FULL_E` ACCEPT (`{fr['e_accept_id']}`).")
    run_rec = ledger["runs"].get(fr["benchmark_run_id"])
    if not run_rec or run_rec["status"] != "COMPLETED" or run_rec.get("invalidated") or not run_rec.get("is_holdout"):
        raise GuardError(f"Freeze `{freeze_id}` benchmark run `{fr['benchmark_run_id']}` is not COMPLETED, holdout, & valid.")
    sp = ledger["holdout_splits"].get(fr["holdout_split"])
    if not sp or sp["status"] == "DOWNGRADED_TO_EXPLORE":
        raise GuardError(f"Freeze `{freeze_id}` holdout split `{fr['holdout_split']}` is contaminated/downgraded.")

    if run_rec.get("bug_flag") or run_rec.get("legacy_unverified") or not run_rec.get("e_binding"):
        raise GuardError("Benchmark run is flagged or lacks verified provenance.")
    return fr, e_rec, sp


def cmd_dispatch(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        if ledger["program_status"] != "ACTIVE":
            return fail(f"Program is closed (`{ledger['program_status']}`); cannot dispatch new work.")

        node = args.node
        intent = args.intent
        gate_ctx_parts: list[str] = []
        if args.mode:
            gate_ctx_parts.append(f"mode={args.mode}")

        target_id = validate_safe_id(args.target_id, "target-id") if args.target_id else ""
        freeze_id = validate_safe_id(args.freeze_id, "freeze-id") if args.freeze_id else ""
        holdout_split = validate_safe_id(args.holdout_split, "holdout-split") if args.holdout_split else ""
        extra_guard_paths: list[str] = list(args.code_paths or [])
        binding_fields = {}
        if args.config_matrix and (node != "gate-e" or args.config_file):
            return fail("--config-matrix is exclusive to gate-e and replaces --config-file.")
        rereview_round = 0

        sources = list(dict.fromkeys(args.source_run))
        if args.re_analysis_only and (node != "experiment" or not sources or args.e_accept_id):
            return fail("re-analysis-only requires an experiment, --source-run and no --e-accept-id.")
        if sources and not args.re_analysis_only:
            return fail("--source-run applies to --re-analysis-only.")
        graph = knowledge.Evidence(ledger, project, sha256_file)
        graph.verify_runs(sources)

        if node == "gate-t":
            if not target_id:
                return fail("`gate-t` dispatch requires `--target-id <theory-or-method-id>`.")
            for existing in ledger["dispatches"].values():
                if existing["node"] == "gate-t" and existing.get("target_id") == target_id and existing["status"] != "COLLECTED":
                    return fail(
                        f"Active uncollected `gate-t` dispatch `{existing['task_id']}` already exists for `{target_id}`."
                    )
            th = ledger["gate_t_threads"].get(target_id)
            if th:
                if th["status"] == "ACCEPTED":
                    return fail(f"`gate-t` target `{target_id}` is already ACCEPTED; create a new version ID if revised.")
                if th["status"] == "EXHAUSTED_NEEDS_ACTION":
                    return fail(
                        f"`gate-t` target `{target_id}` hit the {MAX_REREVIEW_ROUNDS}-round re-review cap. "
                        "Run `ltro.py downgrade-t` (empirical_trial or archive_pivot) instead of re-reviewing."
                    )
                if th["status"] in ("DOWNGRADED_EMPIRICAL", "ARCHIVED_PIVOT"):
                    return fail(f"`gate-t` target `{target_id}` is closed (`{th['status']}`).")
                rereview_round = int(th["last_round"]) + 1
                if rereview_round > MAX_REREVIEW_ROUNDS:
                    return fail(f"`gate-t` re-review cap ({MAX_REREVIEW_ROUNDS}) exceeded for `{target_id}`.")
                prior_blockers = "; ".join(
                    f"[{b['category']}] {b['location']}: {b['fix']}" for b in th.get("last_blocking", [])
                )
                diff_str = args.diff_summary or "unspecified diff"
                gate_ctx_parts.append(
                    f"T re-review round {rereview_round}/{MAX_REREVIEW_ROUNDS} | prior blocking items: {prior_blockers} | diff/affected slice: {diff_str}"
                )
            else:
                gate_ctx_parts.append("T initial review (round 0/2; deliver all 4 mandatory non-blocking diagnostics)")

        elif node == "gate-e":
            if not target_id or not args.e_level:
                return fail("`gate-e` dispatch requires `--target-id <impl-id>` and `--e-level <LIGHT_E|FULL_E>`.")
            hash_code_paths(project, extra_guard_paths, require_nonempty=True)
            configs = {"default": args.config_file or ""}
            if args.config_matrix:
                configs = experiments.read_object(project / args.config_matrix)
                if not all(map(_is_nonempty_str, configs.values())):
                    return fail("Expected a map of branch IDs to config file paths.")
                extra_guard_paths.extend([args.config_matrix, *configs.values()])
            keys = _parse_seed_keys_arg(args.seed_keys)
            branches = plan_e(project, args.code_paths, configs, list(DEFAULT_SEED_KEYS) if keys is None else keys,
                              args.data_ref, args.eval_ref)
            binding_fields["e_plan"] = {
                "configs": configs, "code_paths": args.code_paths, "branches": branches, "matrix": args.config_matrix,
            }
            gate_ctx_parts.append(f"configs={configs} data={args.data_ref} eval={args.eval_ref} "
                                  f"seed_keys={next(iter(branches.values()))['seed_keys']}")
            for existing in ledger["dispatches"].values():
                if existing["node"] == "gate-e" and existing.get("target_id") == target_id and existing["status"] != "COLLECTED":
                    return fail(
                        f"Active uncollected `gate-e` dispatch `{existing['task_id']}` already exists for `{target_id}`."
                    )
            th = ledger["gate_e_threads"].get(target_id)
            slice_str = args.e_slice or args.diff_summary or "full target slice"
            if th:
                if th["status"] in ("ACCEPTED", "REVOKED"):
                    return fail(
                        f"`gate-e` target `{target_id}` is `{th['status']}`; use a new target-id for a new revision."
                    )
                if th["status"] == "EXHAUSTED_MUST_ROLLBACK":
                    return fail(
                        f"`gate-e` target `{target_id}` hit the {MAX_REREVIEW_ROUNDS}-round cap. "
                        "Never run buggy code: roll back, shrink scope, or switch implementation with a new target-id."
                    )
                if th.get("level") and th["level"] != args.e_level:
                    return fail(
                        f"`gate-e` target `{target_id}` started at `{th['level']}`; "
                        f"cannot switch to `{args.e_level}` mid-thread (start a new target-id instead)."
                    )
                rereview_round = int(th["last_round"]) + 1
                if rereview_round > MAX_REREVIEW_ROUNDS:
                    return fail(f"`gate-e` re-review cap ({MAX_REREVIEW_ROUNDS}) exceeded for `{target_id}`.")
                prior_blockers = "; ".join(
                    f"{b.get('case', 'case')}: {b.get('detail', '')}" for b in th.get("last_blocking", [])
                )
                gate_ctx_parts.append(
                    f"E {args.e_level} re-review round {rereview_round}/{MAX_REREVIEW_ROUNDS} | prior blocking items: {prior_blockers} | diff/affected slice: {slice_str}"
                )
            else:
                gate_ctx_parts.append(f"E {args.e_level} initial verification (round 0/2) | slice: {slice_str}")

        elif node == "experiment":
            if args.re_analysis_only:
                if intent == "final-gate" or holdout_split:
                    return fail("`--re-analysis-only` cannot be combined with `--intent final-gate` or `--holdout-split`.")
                gate_ctx_parts.append("re-analysis-only (no new run; Gate E bypassed)")
            else:
                if intent == "final-gate" and not holdout_split:
                    return fail("`experiment` dispatch with `--intent final-gate` requires `--holdout-split <split>`.")
                if not args.e_accept_id:
                    return fail(
                        "`experiment` dispatch for a new run requires `--e-accept-id <E-XXXX>` (or pass `--re-analysis-only`)."
                    )
                required_level = (
                    "FULL_E"
                    if (intent in ("broaden-claim", "final-gate") or args.formal or holdout_split)
                    else "LIGHT_E"
                )
                if not args.data_ref or not args.eval_ref:
                    return fail("New `experiment` dispatch requires `--data-ref` and `--eval-ref` to verify Gate E coverage.")
                seed_keys = _parse_seed_keys_arg(args.seed_keys)
                ok, msg, rec = check_e_coverage(
                    project,
                    ledger,
                    args.e_accept_id,
                    required_level,
                    extra_guard_paths,
                    args.config_file,
                    seed_keys,
                    args.data_ref,
                    args.eval_ref,
                )
                if not ok:
                    return fail(msg)
                binding_fields["e_binding"] = rec["e_binding"]
                gate_ctx_parts.append(f"branch={rec['e_binding']['branch']} config={args.config_file or 'NONE'} "
                                      f"data={args.data_ref} eval={args.eval_ref}")
                if holdout_split:
                    sp = ledger["holdout_splits"].get(holdout_split)
                    if not sp:
                        return fail(f"Unknown holdout split `{holdout_split}` (declare in init or ledger).")
                    if sp["status"] != "FRESH":
                        return fail(
                            f"Holdout split `{holdout_split}` has status `{sp['status']}` (must be `FRESH` for a new holdout run; "
                            "never repeatedly tune or re-run on an already-sealed/rejected/downgraded split)."
                        )
                    for existing in ledger["dispatches"].values():
                        if (
                            existing["node"] == "experiment"
                            and existing.get("holdout_split") == holdout_split
                            and existing["status"] != "COLLECTED"
                        ):
                            return fail(
                                f"Active uncollected holdout `experiment` dispatch `{existing['task_id']}` already targets `{holdout_split}`."
                            )
                    gate_ctx_parts.append(
                        f"valid {args.e_accept_id} ({rec['level']}, slice={rec['slice']}) | SEALED HOLDOUT RUN split={holdout_split}"
                    )
                else:
                    gate_ctx_parts.append(f"valid {args.e_accept_id} ({rec['level']}, slice={rec['slice']})")

        elif node == "gate-f":
            if intent != "final-gate":
                return fail("`gate-f` dispatch must use `--intent final-gate`.")
            if not freeze_id:
                return fail("`gate-f` dispatch requires `--freeze-id <F-FREEZE-ID>` (run `ltro.py freeze-f` first).")
            fr, e_rec, sp = verified_freeze(project, ledger, freeze_id)
            cand_guard = (
                fr.get("candidate_ref", "")
                if fr.get("frozen_hashes", {}).get("candidate_artifact_sha256", "NONE") not in ("", "NONE")
                else ""
            )
            for p_ref in (
                fr.get("manifest_path", ""),
                fr.get("benchmark_artifact", ""),
                fr.get("rubrics_ref", ""),
                fr.get("config_ref", ""),
                fr.get("e_config_file", ""),
                cand_guard,
                *e_rec["fingerprint"].get("code_files", []),
            ):
                if p_ref and p_ref != "NONE" and p_ref not in extra_guard_paths:
                    extra_guard_paths.append(p_ref)
            gate_ctx_parts.append(
                f"freeze={freeze_id} ({fr['manifest_path']}) | Rubrics={fr['rubrics_ref']} | "
                f"FULL_E={fr['e_accept_id']} | run={fr['benchmark_run_id']} | holdout={fr['holdout_split']} ({sp['status']})"
            )

        else:
            if not gate_ctx_parts:
                gate_ctx_parts.append(f"deliverable per {NODE_PROMPT_FILES[node]}")

        task_id = next_id(ledger, "task", "T")
        status = "PLANNED" if args.plan_only else "IN_PROGRESS"
        task_record: dict[str, Any] = {
            **binding_fields,
            "task_id": task_id,
            "node": node,
            "intent": intent,
            "status": status,
            "question_scope": args.question_scope.strip(),
            "decision_at_stake": args.decision_at_stake.strip(),
            "source_runs": sources,
            "expected_gate_context": "; ".join(gate_ctx_parts),
            "evidence": (args.evidence or "").strip(),
            "target_id": target_id,
            "mode": args.mode or "",
            "rereview_round": rereview_round,
            "e_level": args.e_level or "",
            "e_accept_id": args.e_accept_id or "",
            "re_analysis_only": bool(args.re_analysis_only),
            "freeze_id": freeze_id,
            "holdout_split": holdout_split,
            "code_paths": extra_guard_paths,
            "config_file": args.config_file or "",
            "deliverable": "",
            "guard_snapshots": {},
            "guard_violations": [],
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
        # Preserve the 5-line packet. Only Center's explicit citations are hard dependencies.
        cited = list(dict.fromkeys(args.cite))
        context = graph.context(args.topic or target_id or args.question_scope, cited, max(6, len(cited)))
        task_record["finding_ids"] = cited
        task_record["context_ids"] = [row["id"] for row in context["findings"]]
        task_record["topic"] = args.topic
        snippets = knowledge.describe(context)
        if sources:
            snippets.insert(0, "Sources " + ", ".join(f"{s}={ledger['runs'][s]['artifact']}" for s in sources))
        theory_id = args.theory or target_id
        thread = ledger["gate_t_threads"].get(theory_id)
        if args.theory and not thread:
            return fail(f"Unknown Gate T theory: {args.theory}")
        if thread:
            task_record["theory_id"] = theory_id
            diagnostic = thread["latest_diagnostics"].get("competing_explanations_and_controls")
            if diagnostic:
                snippets.append(f"{theory_id} rival controls: {knowledge.compact(diagnostic, 400)}")
        if snippets:
            task_record["evidence"] = " | ".join(filter(None, [task_record["evidence"], *snippets]))
        ledger["dispatches"][task_id] = task_record
        ledger["current_intent"] = intent
        ledger["current_position"] = f"NODE_RUNNING:{node}" if status == "IN_PROGRESS" else f"PLANNED:{node}"
        if args.decision_at_stake:
            ledger["next_action"] = f"Dispatched {task_id} ({node}): decision at stake — {args.decision_at_stake}"
        out_path = output_path(project, args.out) if args.out else None
        task_record["guard_snapshots"] = snapshot_protected_files(
            project, node, ledger, extra_guard_paths, args.config_file
        )
        save_ledger(project, ledger)

        dispatch_header = "\n".join(
            [
                f"Node: {node} | Intent: {intent} | Task-ID: {task_id}",
                f"Research Question: {ledger['research_question']}",
                f"Question to Answer / Scope: {task_record['question_scope']}",
                f"Expected Output & Gate Context: {task_record['expected_gate_context']}",
                f"Evidence & Artifacts: {task_record['evidence'] or 'See RESEARCH_BRIEF.md, STATE.md, and findings.md'}",
            ]
        )

    if args.header_only:
        packet = f"## Dispatch\n\n```text\n{dispatch_header}\n```\n"
    else:
        prompt_text = load_verbatim_prompt(node)
        packet = (
            f"<!-- LTRO VERBATIM NODE PROMPT: prompts/{NODE_PROMPT_FILES[node]} -->\n"
            f"{prompt_text.rstrip()}\n\n"
            f"---\n\n"
            f"## Dispatch\n\n"
            f"```text\n{dispatch_header}\n```\n"
        )
    if out_path is not None:
        atomic_write_text(out_path, packet)
        print(f"Dispatched {task_id} ({node}, {status}) -> packet written to {out_path}")
    else:
        print(packet)
    return 0


def cmd_mark(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        task = ledger["dispatches"].get(args.task)
        if not task:
            return fail(f"Unknown Task-ID: {args.task}")

        cur = task["status"]
        nxt = args.status
        if args.discard_reason:
            if (cur, nxt) != ("PLANNED", "COLLECTED") or not args.discard_reason.strip() or args.deliverable:
                return fail("Discard only a PLANNED task with --status COLLECTED and a reason, without a deliverable.")
            task.update(status=nxt, discarded_reason=args.discard_reason.strip(), updated_at=utc_now())
            ledger["current_position"] = "SELECTING"
            save_ledger(project, ledger)
            print(f"Discarded plan {args.task} without recording a run or verdict.")
            return 0
        if nxt not in ALLOWED_MARK_TRANSITIONS.get(cur, set()):
            return fail(f"Illegal status transition for `{args.task}`: `{cur}` -> `{nxt}`.")

        if cur == "COLLECTED" and nxt == "COLLECTED":
            if task.get("discarded_reason") and args.deliverable:
                return fail("A discarded plan cannot receive a deliverable.")
            if args.deliverable and not task.get("deliverable"):
                task["deliverable"] = args.deliverable
                save_ledger(project, ledger)
            print(f"Task {args.task} already COLLECTED (no-op).")
            return 0

        if nxt == "IN_PROGRESS":
            check_dependencies(project, ledger, task)
            if task["node"] == "gate-f":
                verified_freeze(project, ledger, task["freeze_id"])
            verify_task_e(project, ledger, task)
        if nxt == "IN_PROGRESS" or (nxt in ("PENDING_COLLECTION", "COLLECTED") and not args.skip_guard_check):
            violations = verify_snapshot_guards(project, task)
            if violations:
                return fail("Protected-file guard violation detected:\n  - " + "\n  - ".join(violations))

        task["status"] = nxt
        if args.deliverable:
            task["deliverable"] = args.deliverable
        task["updated_at"] = utc_now()

        if cur == "PLANNED" and nxt == "IN_PROGRESS":
            ledger["current_position"] = f"NODE_RUNNING:{task['node']}"
        elif nxt == "COLLECTED":
            ledger["current_position"] = "SELECTING"
        elif nxt == "PENDING_COLLECTION":
            ledger["current_position"] = f"PENDING_COLLECTION:{task['node']}"
        save_ledger(project, ledger)
    print(f"Marked {args.task} -> {nxt}")
    return 0


def cmd_record_t(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        task = ledger["dispatches"].get(args.task)
        _check_active_task(task, "gate-t", args.task)
        check_dependencies(project, ledger, task)

        target_id = validate_safe_id(args.target_id, "target-id")
        if target_id != task.get("target_id"):
            return fail(
                f"Target mismatch: task `{args.task}` was dispatched for `{task.get('target_id')}`, not `{target_id}`."
            )

        violations = verify_snapshot_guards(project, task)
        if violations:
            return fail("Protected-file guard violation before recording gate-t:\n  - " + "\n  - ".join(violations))

        diagnostics = load_json_file(Path(args.diagnostics_json), schema_name="t-diagnostics")
        if not isinstance(diagnostics, dict):
            return fail("`--diagnostics-json` must be a JSON object. Hint: run `ltro.py schema t-diagnostics`.")

        r = int(task.get("rereview_round", 0))
        existing_thread = ledger["gate_t_threads"].get(target_id)
        if existing_thread is None and r != 0:
            return fail(f"Round mismatch: new `gate-t` thread `{target_id}` expects round 0, got {r}.")
        if existing_thread is not None and r != int(existing_thread["last_round"]) + 1:
            return fail(
                f"Round mismatch for `{target_id}`: expected {int(existing_thread['last_round']) + 1}, got {r}."
            )

        if r == 0:
            missing_diag = [k for k in T_REQUIRED_DIAGNOSTICS if not _is_nonempty_str(diagnostics.get(k))]
            if missing_diag:
                return fail(
                    "Gate T Round 0 MUST include all 4 mandatory non-blocking diagnostics (non-empty strings); missing: "
                    + ", ".join(missing_diag)
                    + ". Hint: run `ltro.py schema t-diagnostics`."
                )
        else:
            for k, v in diagnostics.items():
                if k in T_REQUIRED_DIAGNOSTICS and not _is_nonempty_str(v):
                    return fail(
                        f"Diagnostic `{k}` must be a non-empty string. Hint: run `ltro.py schema t-diagnostics`."
                    )

        blocking: list[dict[str, Any]] = []
        if args.blocking_json:
            loaded = load_json_file(Path(args.blocking_json), schema_name="t-blocking")
            if not isinstance(loaded, list):
                return fail("`--blocking-json` must be a JSON array. Hint: run `ltro.py schema t-blocking`.")
            blocking = loaded

        if args.verdict == "REJECT":
            if not blocking:
                return fail(
                    "Gate T `REJECT` requires at least one verifiable hard-flaw item in `--blocking-json`. "
                    "Hint: run `ltro.py schema t-blocking`."
                )
            for idx, item in enumerate(blocking):
                if not isinstance(item, dict):
                    return fail(
                        f"Blocking item #{idx + 1} must be a JSON object. Hint: run `ltro.py schema t-blocking`."
                    )
                cat = item.get("category")
                if cat not in T_BLOCKING_CATEGORIES:
                    return fail(
                        f"Blocking item #{idx + 1} has invalid category `{cat}`. "
                        f"Allowed hard-flaw categories ONLY: {', '.join(T_BLOCKING_CATEGORIES)} "
                        "(never reject on motivation, novelty, or unexhausted competing explanations). "
                        "Hint: run `ltro.py schema t-blocking`."
                    )
                if not _is_nonempty_str(item.get("location")) or not _is_nonempty_str(item.get("fix")):
                    return fail(
                        f"Blocking item #{idx + 1} must include non-empty string `location` and minimal `fix`. "
                        "Hint: run `ltro.py schema t-blocking`."
                    )
        elif blocking:
            return fail("Gate T `ACCEPT` cannot include non-empty `--blocking-json`.")

        thread = ledger["gate_t_threads"].setdefault(
            target_id,
            {"target_id": target_id, "rounds": [], "latest_diagnostics": {}, "status": "OPEN_RE_REVIEW", "last_round": 0},
        )
        merged_diag = dict(thread.get("latest_diagnostics", {}))
        for k, v in diagnostics.items():
            if _is_nonempty_str(v):
                merged_diag[k] = v

        receipt_path = project / "gates" / "t" / f"{target_id}-r{r}.json"
        receipt = {
            "task_id": args.task,
            "target_id": target_id,
            "round": r,
            "verdict": args.verdict,
            "blocking": blocking,
            "diagnostics_delta": diagnostics,
            "diagnostics_merged": merged_diag,
            "verification_targets": args.targets or "",
            "reviewer_model": args.reviewer_model or "unspecified",
            "artifact": args.artifact or "",
            "timestamp": utc_now(),
        }
        atomic_write_json(receipt_path, receipt)

        thread["rounds"].append(str(receipt_path.relative_to(project).as_posix()))
        thread["latest_diagnostics"] = merged_diag
        thread["last_round"] = r
        thread["last_blocking"] = blocking
        if args.verdict == "ACCEPT":
            thread["status"] = "ACCEPTED"
        elif r >= MAX_REREVIEW_ROUNDS:
            thread["status"] = "EXHAUSTED_NEEDS_ACTION"
        else:
            thread["status"] = "OPEN_RE_REVIEW"

        task["status"] = "COLLECTED"
        task["deliverable"] = str(receipt_path.relative_to(project).as_posix())
        ledger["current_position"] = "SELECTING"
        save_ledger(project, ledger)
    print(f"Recorded Gate T `{target_id}` round {r}/{MAX_REREVIEW_ROUNDS} -> {args.verdict} (thread={thread['status']})")
    return 0


def cmd_downgrade_t(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        if ledger["program_status"] != "ACTIVE":
            return fail(f"Program is closed (`{ledger['program_status']}`); cannot downgrade Gate T thread.")
        target_id = validate_safe_id(args.target_id, "target-id")
        th = ledger["gate_t_threads"].get(target_id)
        if not th:
            return fail(f"Unknown Gate T target: {target_id}")
        if th["status"] not in ("OPEN_RE_REVIEW", "EXHAUSTED_NEEDS_ACTION"):
            return fail(
                f"Cannot downgrade Gate T `{target_id}` with status `{th['status']}`; "
                "only `OPEN_RE_REVIEW` or `EXHAUSTED_NEEDS_ACTION` threads may be downgraded or archived."
            )
        for existing in ledger["dispatches"].values():
            if existing["node"] == "gate-t" and existing.get("target_id") == target_id and existing["status"] != "COLLECTED":
                return fail(
                    f"Cannot downgrade Gate T `{target_id}` while dispatch `{existing['task_id']}` is still `{existing['status']}`."
                )
        new_status = "DOWNGRADED_EMPIRICAL" if args.action == "empirical_trial" else "ARCHIVED_PIVOT"
        th["status"] = new_status
        th["downgrade_reason"] = args.reason.strip()
        save_ledger(project, ledger)
    print(f"Gate T `{target_id}` -> {new_status}")
    return 0


def cmd_record_e(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        task = ledger["dispatches"].get(args.task)
        _check_active_task(task, "gate-e", args.task)
        check_dependencies(project, ledger, task)

        target_id = validate_safe_id(args.target_id, "target-id")
        if target_id != task.get("target_id"):
            return fail(
                f"Target mismatch: task `{args.task}` was dispatched for `{task.get('target_id')}`, not `{target_id}`."
            )
        if args.level != task.get("e_level"):
            return fail(f"Level mismatch: task `{args.task}` was dispatched for `{task.get('e_level')}`, not `{args.level}`.")

        violations = verify_snapshot_guards(project, task)
        if violations:
            return fail(
                "Gate E violated independence by mutating protected code/state files:\n  - "
                + "\n  - ".join(violations)
            )

        r = int(task.get("rereview_round", 0))
        existing_thread = ledger["gate_e_threads"].get(target_id)
        if existing_thread is None and r != 0:
            return fail(f"Round mismatch: new `gate-e` thread `{target_id}` expects round 0, got {r}.")
        if existing_thread is not None and r != int(existing_thread["last_round"]) + 1:
            return fail(
                f"Round mismatch for `{target_id}`: expected {int(existing_thread['last_round']) + 1}, got {r}."
            )

        verify_task_e(project, ledger, task)
        plan = task["e_plan"]
        branches = plan["branches"]
        fp = next(iter(branches.values()))
        keys = _parse_seed_keys_arg(args.seed_keys)
        if keys is not None and set(keys) != set(fp["seed_keys"]):
            return fail("Cannot change --seed-keys after Gate E dispatch.")
        if plan["matrix"] and args.config_file:
            return fail("Cannot replace the dispatched matrix with --config-file.")
        configs = plan["configs"] if plan["matrix"] else {"default": args.config_file or ""}
        if branches != plan_e(project, args.code_paths, configs, fp["seed_keys"], args.data_ref, args.eval_ref):
            return fail("Recorded Gate E scope differs from the dispatch plan.")
        evidence = experiments.read_object(project / args.branch_evidence) if args.branch_evidence else {}
        if plan["matrix"] and args.verdict == "ACCEPT":
            if evidence.keys() != branches.keys() or not all(map(_is_nonempty_str, evidence.values())):
                return fail("Matrix ACCEPT requires --branch-evidence for every dispatched branch.")

        blocking: list[dict[str, Any]] = []
        if args.blocking_json:
            loaded = load_json_file(Path(args.blocking_json), schema_name="e-blocking")
            if not isinstance(loaded, list):
                return fail("`--blocking-json` must be a JSON array. Hint: run `ltro.py schema e-blocking`.")
            blocking = loaded

        if args.verdict == "REJECT":
            if not blocking:
                return fail(
                    "Gate E `REJECT` requires at least one reproducible failing case in `--blocking-json`. "
                    "Hint: run `ltro.py schema e-blocking`."
                )
            for idx, item in enumerate(blocking):
                if not isinstance(item, dict):
                    return fail(
                        f"Blocking item #{idx + 1} must be a JSON object. Hint: run `ltro.py schema e-blocking`."
                    )
                if not _is_nonempty_str(item.get("case")) or not _is_nonempty_str(item.get("detail")):
                    return fail(
                        f"Blocking item #{idx + 1} must include non-empty string `case` and `detail`. "
                        "Hint: run `ltro.py schema e-blocking`."
                    )
        elif blocking:
            return fail("Gate E `ACCEPT` cannot include non-empty `--blocking-json`.")

        thread = ledger["gate_e_threads"].setdefault(
            target_id,
            {"target_id": target_id, "level": args.level, "rounds": [], "status": "OPEN_RE_REVIEW", "last_round": 0},
        )

        e_accept_id = ""
        if args.verdict == "ACCEPT":
            e_accept_id = next_id(ledger, "e_accept", "E")

        receipt_path = project / "gates" / "e" / f"{target_id}-r{r}.json"
        receipt = {
            "task_id": args.task,
            "target_id": target_id,
            "e_accept_id": e_accept_id,
            "level": args.level,
            "round": r,
            "verdict": args.verdict,
            "slice": args.slice.strip(),
            "fingerprint": fp,
            "branches": branches,
            "branch_evidence": evidence,
            "evidence": args.evidence.strip(),
            "blocking": blocking,
            "advisory": args.advisory or "",
            "reviewer_model": args.reviewer_model or "unspecified",
            "timestamp": utc_now(),
        }
        atomic_write_json(receipt_path, receipt)

        thread["rounds"].append(str(receipt_path.relative_to(project).as_posix()))
        thread["last_round"] = r
        thread["last_blocking"] = blocking
        if args.verdict == "ACCEPT":
            thread["status"] = "ACCEPTED"
            ledger["e_accepts"][e_accept_id] = {
                "e_accept_id": e_accept_id,
                "target_id": target_id,
                "level": args.level,
                "status": "VALID",
                "slice": args.slice.strip(),
                "fingerprint": fp,
                "branches": branches,
                "receipt_path": str(receipt_path.relative_to(project).as_posix()),
                "timestamp": utc_now(),
            }
        elif r >= MAX_REREVIEW_ROUNDS:
            thread["status"] = "EXHAUSTED_MUST_ROLLBACK"
        else:
            thread["status"] = "OPEN_RE_REVIEW"

        task["status"] = "COLLECTED"
        task["deliverable"] = str(receipt_path.relative_to(project).as_posix())
        ledger["current_position"] = "SELECTING"
        save_ledger(project, ledger)
    suffix = f" -> issued `{e_accept_id}`" if e_accept_id else f" (thread={thread['status']})"
    print(f"Recorded Gate E `{target_id}` ({args.level}) round {r}/{MAX_REREVIEW_ROUNDS}: {args.verdict}{suffix}")
    return 0


def cmd_check_e(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    seed_keys = _parse_seed_keys_arg(args.seed_keys)
    with project_lock(project, shared=True):
        ledger = load_ledger(project)
        ok, msg, _ = check_e_coverage(
            project,
            ledger,
            args.e_accept_id,
            args.required_level,
            args.code_paths or [],
            args.config_file,
            seed_keys,
            args.data_ref,
            args.eval_ref,
        )
    if not ok:
        return fail(msg)
    print(f"[OK] {msg}")
    return 0


def cmd_revoke_e(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        rec = ledger["e_accepts"].get(args.e_accept_id)
        if not rec:
            return fail(f"Unknown Gate E ACCEPT id: {args.e_accept_id}")
        if rec["status"] == "REVOKED":
            return fail(f"Gate E ACCEPT `{args.e_accept_id}` is already REVOKED.")

        rec["status"] = "REVOKED"
        rec["revoked_reason"] = args.reason.strip()
        rec["revoked_evidence"] = args.evidence.strip()
        rec["revoked_at"] = utc_now()

        th = ledger["gate_e_threads"].get(rec.get("target_id", ""))
        if th and th.get("status") == "ACCEPTED":
            th["status"] = "REVOKED"

        inv_runs, inv_findings = knowledge.revoke(ledger, args.e_accept_id)
        affected_holdouts = {ledger["runs"][rid]["holdout_split"] for rid in inv_runs
                             if ledger["runs"][rid].get("holdout_split")}

        inv_freezes: list[str] = []
        for fid, fr in ledger["freezes"].items():
            if fr.get("e_accept_id") == args.e_accept_id or fr.get("benchmark_run_id") in inv_runs:
                fr["invalidated"] = True
                fr["invalidated_by"] = args.e_accept_id
                inv_freezes.append(fid)

        inv_gate_f: list[str] = []
        evaluated_splits: set[str] = set()
        for gfid, gv in ledger["gate_f_verdicts"].items():
            fr = ledger["freezes"].get(gv.get("freeze_id", ""), {})
            if fr.get("holdout_split"):
                evaluated_splits.add(fr["holdout_split"])
            if gv.get("freeze_id") in inv_freezes:
                gv["invalidated"] = True
                gv["invalidated_by"] = args.e_accept_id
                inv_gate_f.append(gfid)
                if ledger.get("delivered_gate_f_id") == gfid:
                    ledger["program_status"] = "ACTIVE"
                    ledger["delivered_gate_f_id"] = ""
                    ledger["current_position"] = "SELECTING"

        for split in affected_holdouts:
            sp = ledger["holdout_splits"].get(split)
            if not sp or sp["status"] == "DOWNGRADED_TO_EXPLORE":
                continue
            if split in evaluated_splits:
                sp["status"] = "DOWNGRADED_TO_EXPLORE"
                sp["note"] = f"Downgraded after Gate E `{args.e_accept_id}` revocation (post-Gate-F)"
            else:
                sp["status"] = "FRESH"
                sp["sealed_path"] = ""
                sp["note"] = f"Reset to FRESH after pre-Gate-F revocation of `{args.e_accept_id}`"

        msg = (
            f"Revoked {args.e_accept_id}: {args.reason.strip()} | "
            f"invalidated runs={inv_runs or 'none'}, findings={inv_findings or 'none'}, "
            f"freezes={inv_freezes or 'none'}, gate-f={inv_gate_f or 'none'}"
        )
        ledger.setdefault("alerts", []).append({"timestamp": utc_now(), "message": msg})

        fid = next_id(ledger, "finding", "F")
        ledger["findings"].append(
            {
                "finding_id": fid,
                "source": "revoke-e",
                "target": args.e_accept_id,
                "kind": "invalidation",
                "expectation": "Previously accepted implementation",
                "observation": msg,
                "strength": "local_empirical",
                "status": "CONFLICTED",
                "evidence_path": args.evidence.strip(),
                "invalidated": False,
                "timestamp": utc_now(),
            }
        )
        save_ledger(project, ledger)
    print(f"[REVOKED] {msg}")
    return 0


def check_dependencies(project, ledger, task):
    graph = knowledge.Evidence(ledger, project, sha256_file)
    if task.get("re_analysis_only") and not task.get("source_runs"):
        raise GuardError("Missing original runs for re-analysis. Dispatch with --source-run.")
    graph.verify_runs(task.get("source_runs", []))
    graph.require(task.get("finding_ids", []))
    split = task.get("holdout_split")
    if task["node"] == "experiment" and split and ledger["holdout_splits"].get(split, {}).get("status") != "FRESH":
        raise GuardError(f"Holdout {split} is no longer fresh.")
    eid = task.get("e_accept_id")
    if eid and ledger["e_accepts"].get(eid, {}).get("status") != "VALID":
        raise GuardError(f"Gate E {eid} is no longer valid.")


def cmd_record_run(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        task = ledger["dispatches"].get(args.task)
        _check_active_task(task, "experiment", args.task)

        run_id = validate_safe_id(args.run_id, "run-id")
        if run_id in ledger["runs"]:
            return fail(f"Duplicate `--run-id`: `{run_id}` already exists.")

        violations = verify_snapshot_guards(project, task)
        if violations:
            return fail(
                "Experiment runner mutated protected code/state files (zero hot-fixing rail):\n  - "
                + "\n  - ".join(violations)
            )

        if args.status in ("COMPLETED", "EARLY_STOPPED"):
            if args.bug_note:
                return fail("Use HALTED_BUG or FAILED for a run with --bug-note.")
            check_dependencies(project, ledger, task)
        task_split = task.get("holdout_split", "")
        arg_split = validate_safe_id(args.holdout_split, "holdout-split") if args.holdout_split else ""
        if task.get("re_analysis_only"):
            if arg_split or args.e_accept_id:
                return fail("`re-analysis-only` task cannot attach `--holdout-split` or `--e-accept-id`.")
        else:
            if arg_split and arg_split != task_split:
                return fail(
                    f"Holdout split mismatch: task `{args.task}` was dispatched for `{task_split or 'dev'}`, not `{arg_split}`."
                )
            if args.e_accept_id and args.e_accept_id != task.get("e_accept_id", ""):
                return fail(
                    f"E-ACCEPT mismatch: task `{args.task}` was dispatched with `{task.get('e_accept_id')}`, not `{args.e_accept_id}`."
                )

        split = task_split
        is_holdout = bool(split or task["intent"] == "final-gate")
        sealed_path_rel = ""

        if args.status == "EARLY_STOPPED":
            if is_holdout or task.get("re_analysis_only") or not args.stop_reason.strip():
                return fail("EARLY_STOPPED requires a development run, --stop-reason and partial --artifact.")
        elif args.stop_reason:
            return fail("--stop-reason applies only to EARLY_STOPPED.")
        if not is_holdout and (args.artifact or args.status in ("COMPLETED", "EARLY_STOPPED")):
            knowledge.dev_file(project, args.artifact)
        if is_holdout:
            if not split:
                return fail("Holdout / `final-gate` runs require a dispatched `--holdout-split`.")
            sp = ledger["holdout_splits"].get(split)
            if not sp:
                return fail(f"Unknown holdout split `{split}`.")
            if sp["status"] == "DOWNGRADED_TO_EXPLORE":
                return fail(f"Holdout split `{split}` is DOWNGRADED_TO_EXPLORE and cannot be sealed for Gate F.")
            if args.summary:
                return fail(
                    "Holdout sealing rail: do NOT pass `--summary` (scores/breakdowns) on holdout/`final-gate` runs. "
                    "Write outputs under `sealed-holdout/` and pass `--sealed-output` only."
                )
            if args.status == "COMPLETED":
                if not args.sealed_output:
                    return fail("Completed holdout/`final-gate` runs require `--sealed-output <path inside sealed-holdout/>`.")
                sealed_abs = ensure_inside_sealed_holdout(project, args.sealed_output)
                if not sealed_abs.exists():
                    return fail(f"Sealed holdout output does not exist on disk: {sealed_abs}")
                sealed_path_rel = sealed_abs.relative_to(project.resolve()).as_posix()
                sp["status"] = "SEALED"
                sp["sealed_path"] = sealed_path_rel
                sp["note"] = f"Sealed output from run `{run_id}` (COMPLETED)"
            elif args.sealed_output:
                sealed_abs = ensure_inside_sealed_holdout(project, args.sealed_output)
                sealed_path_rel = sealed_abs.relative_to(project.resolve()).as_posix()

        e_id = task.get("e_accept_id", "")
        if not task.get("re_analysis_only"):
            e_rec = ledger["e_accepts"].get(e_id)
            if not e_rec or e_rec["status"] != "VALID":
                return fail(f"Linked Gate E ACCEPT `{e_id}` is missing or not VALID.")

        run_record = {
            "run_id": run_id,
            "task_id": args.task,
            "e_accept_id": e_id,
            "re_analysis_only": bool(task.get("re_analysis_only")),
            "source_runs": task.get("source_runs", []),
            "stop_reason": args.stop_reason.strip(),
            "status": args.status,
            "is_holdout": is_holdout,
            "holdout_split": split,
            "summary": "" if is_holdout else (args.summary or ""),
            "artifact": sealed_path_rel if is_holdout else (args.artifact or ""),
            "bug_flag": bool(args.status == "HALTED_BUG" or args.bug_note),
            "bug_note": args.bug_note or "",
            "invalidated": False,
            "timestamp": utc_now(),
        }
        verify_task_e(project, ledger, task)
        if not task.get("re_analysis_only"):
            run_record["e_binding"] = task["e_binding"]
        artifact = run_record["artifact"]
        run_record["artifact_sha256"] = sha256_path(project, artifact) if artifact else ""
        if args.manifest:
            if is_holdout or task.get("re_analysis_only"):
                return fail("--manifest is restricted to new development runs.")
            run_record["manifest"], run_record["artifact_files"] = experiments.read_manifest(
                project, args.manifest, task["e_binding"], sha256_file
            )
        ledger["runs"][run_id] = run_record

        if run_record["bug_flag"]:
            ledger.setdefault("alerts", []).append(
                {
                    "timestamp": utc_now(),
                    "message": f"Run `{run_id}` flagged suspected bug ({args.bug_note or args.status}); inspect and run `revoke-e` if confirmed.",
                }
            )

        task["status"] = "COLLECTED"
        task["deliverable"] = run_record["artifact"] or run_id
        ledger["current_position"] = "SELECTING"
        save_ledger(project, ledger)
    mode_tag = (
        f"SEALED holdout={split} -> {sealed_path_rel or 'none'}"
        if is_holdout
        else f"artifact={run_record['artifact'] or '-'}"
    )
    print(f"Recorded run `{run_id}` ({args.status}; {mode_tag})")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    runs = []
    exclusions = []
    with project_lock(project, shared=True):
        ledger = load_ledger(project)
        graph = knowledge.Evidence(ledger, project, sha256_file)
        for run in ledger["runs"].values():
            if run.get("is_holdout") or run.get("re_analysis_only") or run.get("manifest", {}).get("group") != args.group:
                continue
            if (run["status"] != "COMPLETED" or run.get("invalidated") or run.get("bug_flag")
                    or ledger["e_accepts"].get(run["e_accept_id"], {}).get("status") != "VALID"):
                exclusions.append(f"Excluded {run['run_id']} ({run['status']} or invalid evidence).")
                continue
            graph.verify_runs([run["run_id"]])
            runs.append(run)
    report = experiments.compare(args.group, runs)
    report["limitations"].extend(exclusions)
    print(json.dumps(report, indent=2 if not args.json else None, ensure_ascii=False))
    return 0


def cmd_downgrade_holdout(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        split = validate_safe_id(args.split, "holdout-split")
        sp = ledger["holdout_splits"].get(split)
        if not sp:
            return fail(f"Unknown holdout split: {split}")
        sp["status"] = "DOWNGRADED_TO_EXPLORE"
        sp["note"] = args.reason.strip()

        inv_freezes: list[str] = []
        for fid, fr in ledger["freezes"].items():
            if fr.get("holdout_split") == split:
                fr["invalidated"] = True
                fr["invalidated_by"] = f"downgrade-holdout:{split}"
                inv_freezes.append(fid)

        inv_gate_f: list[str] = []
        for gfid, gv in ledger["gate_f_verdicts"].items():
            if gv.get("freeze_id") in inv_freezes:
                gv["invalidated"] = True
                gv["invalidated_by"] = f"downgrade-holdout:{split}"
                inv_gate_f.append(gfid)
                if ledger.get("delivered_gate_f_id") == gfid:
                    ledger["program_status"] = "ACTIVE"
                    ledger["delivered_gate_f_id"] = ""
                    ledger["current_position"] = "SELECTING"

        fid = next_id(ledger, "finding", "F")
        obs = (
            f"Holdout split `{split}` downgraded to exploration data: {args.reason.strip()} "
            f"(invalidated freezes={inv_freezes or 'none'}, gate-f={inv_gate_f or 'none'})"
        )
        ledger["findings"].append(
            {
                "finding_id": fid,
                "source": "holdout-seal",
                "target": f"holdout:{split}",
                "kind": "holdout",
                "expectation": "Independent holdout isolation",
                "observation": obs,
                "strength": "local_empirical",
                "status": "CONFLICTED",
                "evidence_path": sp.get("sealed_path") or "STATE.md",
                "invalidated": False,
                "timestamp": utc_now(),
            }
        )
        save_ledger(project, ledger)
    print(f"Downgraded holdout split `{split}` -> DOWNGRADED_TO_EXPLORE")
    return 0


def cmd_freeze_f(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)

        freeze_id = validate_safe_id(args.freeze_id, "freeze-id")
        if freeze_id in ledger["freezes"]:
            return fail(f"Freeze `{freeze_id}` already exists and is immutable; create a new freeze-id.")

        run_id = validate_safe_id(args.benchmark_run_id, "benchmark-run-id")
        split = validate_safe_id(args.holdout_split, "holdout-split")

        e_rec = ledger["e_accepts"].get(args.e_accept_id)
        if not e_rec or e_rec["status"] != "VALID" or e_rec["level"] != "FULL_E":
            return fail(f"Gate F freeze requires a VALID `FULL_E` ACCEPT; got `{args.e_accept_id}`.")

        run_rec = ledger["runs"].get(run_id)
        if not run_rec or run_rec["status"] != "COMPLETED" or run_rec.get("invalidated"):
            return fail(f"Benchmark run `{run_id}` must be COMPLETED and non-invalidated.")
        if run_rec.get("bug_flag") or run_rec.get("legacy_unverified"):
            return fail("A flagged or unverified benchmark run cannot be frozen.")
        if run_rec.get("re_analysis_only") or not run_rec.get("is_holdout"):
            return fail(f"Benchmark run `{run_id}` is not a sealed holdout run (dev/re-analysis runs cannot freeze for Gate F).")
        if run_rec.get("e_accept_id") != args.e_accept_id:
            return fail(f"Benchmark run `{run_id}` used `{run_rec.get('e_accept_id')}`, not freeze `FULL_E` `{args.e_accept_id}`.")
        if run_rec.get("holdout_split") != split:
            return fail(f"Benchmark run `{run_id}` ran on `{run_rec.get('holdout_split')}`, not `{split}`.")

        sp = ledger["holdout_splits"].get(split)
        if not sp:
            return fail(f"Unknown holdout split `{split}`.")
        if sp["status"] not in ("SEALED", "SEALED_REJECTED"):
            return fail(
                f"Holdout split `{split}` has status `{sp['status']}` (must be `SEALED` from a completed holdout run, "
                "or `SEALED_REJECTED` for claim-narrowing only)."
            )
        candidate_ref = args.candidate_ref.strip()
        config_ref = args.config_ref.strip()
        rubrics_ref = args.rubrics_ref.strip()
        seeds_str = (args.seeds or "").strip()
        sel_rules = (args.selection_rules or "").strip()
        if not candidate_ref or not config_ref or not rubrics_ref:
            return fail("`--candidate-ref`, `--config-ref`, and `--rubrics-ref` must be non-empty.")

        if sp["status"] == "SEALED_REJECTED":
            prev_fr = ledger["freezes"].get(sp.get("last_rejected_freeze", ""))
            if not prev_fr or prev_fr.get("invalidated"):
                return fail(
                    f"Prior rejected freeze `{sp.get('last_rejected_freeze')}` is missing or invalidated; "
                    "downgrade this split and use a fresh holdout split."
                )
            prev_errs = verify_freeze_integrity(project, prev_fr)
            if prev_errs:
                return fail(
                    "Prior rejected freeze failed integrity check (artifacts/Rubrics/config mutated in place):\n  - "
                    + "\n  - ".join(prev_errs)
                )
            if (
                prev_fr["benchmark_run_id"] != run_id
                or prev_fr["e_accept_id"] != args.e_accept_id
                or prev_fr["candidate_ref"] != candidate_ref
                or prev_fr["config_ref"] != config_ref
                or prev_fr["rubrics_ref"] != rubrics_ref
                or prev_fr.get("seeds", "") != seeds_str
                or prev_fr.get("selection_and_calibration_rules", "") != sel_rules
            ):
                return fail(
                    f"Holdout split `{split}` was previously REJECTED (`{sp.get('last_rejected_freeze')}`); "
                    "re-freezing on it is allowed ONLY to narrow claims on the exact same candidate, config, Rubrics, "
                    "seeds, selection rules, and run. To change any of those, downgrade this split and use a fresh holdout split."
                )

        claims = load_json_file(Path(args.claims_json), schema_name="f-claims")
        if not isinstance(claims, list) or not claims:
            return fail("`--claims-json` must be a non-empty JSON array of frozen claims. Hint: run `ltro.py schema f-claims`.")
        for idx, c in enumerate(claims):
            if not isinstance(c, dict):
                return fail(f"Frozen claim #{idx + 1} must be a JSON object. Hint: run `ltro.py schema f-claims`.")
            if c.get("claim_type") not in CLAIM_TYPES or not _is_nonempty_str(c.get("claim")):
                return fail(
                    f"Frozen claim #{idx + 1} must specify non-empty string `claim` and `claim_type` in {', '.join(CLAIM_TYPES)}. "
                    "Hint: run `ltro.py schema f-claims`."
                )

        # Compute cryptographic SHA-256 freeze hashes over all frozen artifacts, code, config, Rubrics, candidate, and claims
        bench_art = run_rec.get("artifact", "")
        if not bench_art:
            return fail(f"Benchmark run `{run_id}` has no recorded artifact path.")
        bench_sha = sha256_path(project, bench_art)
        rubrics_sha = sha256_path(project, rubrics_ref)

        binding = run_rec.get("e_binding")
        if not binding or bench_sha != run_rec.get("artifact_sha256") or bench_art != sp.get("sealed_path"):
            return fail("Missing Gate E run binding or sealed artifact SHA-256 mismatch.")
        e_fp = e_branches(e_rec).get(binding["branch"])
        if not e_fp or e_fp["combined"] != binding["fingerprint"]["combined"]:
            return fail("Benchmark run was not verified under this FULL_E branch.")
        cur_code_hash, _ = hash_code_paths(project, e_fp.get("code_files", []), require_nonempty=True)
        if cur_code_hash != e_fp["code_hash"]:
            return fail(
                f"Code files drifted since `FULL_E` `{args.e_accept_id}`; re-verify via Gate E before freezing."
            )
        e_cfg_file = e_fp.get("config_file", "")
        e_cfg_sha = "NONE"
        e_seed_keys = e_fp.get("seed_keys", list(DEFAULT_SEED_KEYS))
        if e_cfg_file or e_fp.get("config_hash", "NONE") != "NONE":
            if config_ref == "NONE":
                return fail(
                    f"`FULL_E` `{args.e_accept_id}` verified config `{e_cfg_file}`; `--config-ref NONE` is forbidden."
                )
            cfg_seed_stripped = hash_config_without_seeds(project, config_ref, e_seed_keys)
            if cfg_seed_stripped != e_fp["config_hash"]:
                return fail(
                    f"`--config-ref` `{config_ref}` non-seed config does not match `FULL_E` `{args.e_accept_id}`."
                )
            config_sha = sha256_path(project, config_ref)
            if (config_sha != binding["config_sha256"]
                    or sha256_path(project, binding["fingerprint"]["config_file"]) != config_sha):
                return fail("Configuration SHA-256 differs from the actual run, including seeds.")
            if e_cfg_file:
                cur_e_cfg_hash = hash_config_without_seeds(project, e_cfg_file, e_seed_keys)
                if cur_e_cfg_hash != e_fp["config_hash"]:
                    return fail(
                        f"Non-seed config `{e_cfg_file}` drifted since `FULL_E` `{args.e_accept_id}`; re-verify via Gate E before freezing."
                    )
                e_cfg_sha = sha256_path(project, e_cfg_file)
        else:
            if config_ref != "NONE":
                return fail("The actual benchmark run had no configuration file.")
            config_sha = "NONE"

        cand_path = Path(candidate_ref) if Path(candidate_ref).is_absolute() else project / candidate_ref
        candidate_sha = sha256_path(project, candidate_ref) if cand_path.exists() else "NONE"

        code_files_sha = {rel: sha256_path(project, rel) for rel in e_fp.get("code_files", [])}
        claims_sha = hashlib.sha256(
            json.dumps(claims, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()

        manifest_path = project / "gates" / "f" / f"{freeze_id}-freeze.json"
        manifest = {
            "freeze_id": freeze_id,
            "candidate_ref": candidate_ref,
            "claims": claims,
            "config_ref": config_ref,
            "e_config_file": e_cfg_file,
            "e_binding": binding,
            "rubrics_ref": rubrics_ref,
            "e_accept_id": args.e_accept_id,
            "benchmark_run_id": run_id,
            "benchmark_artifact": bench_art,
            "holdout_split": split,
            "seeds": seeds_str,
            "selection_and_calibration_rules": sel_rules,
            "frozen_hashes": {
                "benchmark_artifact_sha256": bench_sha,
                "rubrics_sha256": rubrics_sha,
                "config_sha256": config_sha,
                "e_config_sha256": e_cfg_sha,
                "candidate_artifact_sha256": candidate_sha,
                "code_files_sha256": code_files_sha,
                "claims_sha256": claims_sha,
            },
            "manifest_path": str(manifest_path.relative_to(project).as_posix()),
            "invalidated": False,
            "timestamp": utc_now(),
        }
        atomic_write_json(manifest_path, manifest)
        manifest_entry = dict(manifest)
        manifest_entry["manifest_sha256"] = sha256_file(manifest_path)
        ledger["freezes"][freeze_id] = manifest_entry
        save_ledger(project, ledger)
    print(f"Created immutable Gate F freeze manifest `{freeze_id}` (SHA-256 locked) -> {manifest_path}")
    return 0


def cmd_record_f(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        task = ledger["dispatches"].get(args.task)
        _check_active_task(task, "gate-f", args.task)
        check_dependencies(project, ledger, task)

        freeze_id = validate_safe_id(args.freeze_id, "freeze-id")
        if freeze_id != task.get("freeze_id"):
            return fail(
                f"Freeze mismatch: task `{args.task}` was dispatched for `{task.get('freeze_id')}`, not `{freeze_id}`."
            )

        violations = verify_snapshot_guards(project, task)
        if violations:
            return fail("Gate F violated guard by mutating protected code/state files:\n  - " + "\n  - ".join(violations))

        fr, _, sp = verified_freeze(project, ledger, freeze_id)
        sealed_abs = ensure_inside_sealed_holdout(project, args.sealed_details_path)
        if not sealed_abs.is_file():
            return fail(f"Sealed item-level holdout file does not exist on disk: {sealed_abs}")
        sealed_rel = sealed_abs.relative_to(project.resolve()).as_posix()

        if sealed_rel == fr["benchmark_artifact"]:
            return fail("The item-level review must be separate from the sealed run artifact.")

        rubrics = load_json_file(Path(args.rubrics_json), schema_name="f-rubrics")
        if not isinstance(rubrics, list) or not rubrics:
            return fail("`--rubrics-json` must be a non-empty JSON array. Hint: run `ltro.py schema f-rubrics`.")
        for idx, row in enumerate(rubrics):
            if not isinstance(row, dict):
                return fail(f"Rubric row #{idx + 1} must be a JSON object. Hint: run `ltro.py schema f-rubrics`.")
            for req_key in ("rubric", "criterion", "evidence"):
                if not _is_nonempty_str(row.get(req_key)):
                    return fail(
                        f"Rubric row #{idx + 1} missing non-empty string `{req_key}`. Hint: run `ltro.py schema f-rubrics`."
                    )
            grade = row.get("grade")
            if grade not in RUBRIC_GRADES:
                return fail(
                    f"Rubric row #{idx + 1} has invalid grade `{grade}`. Hint: run `ltro.py schema f-rubrics`."
                )
            art_val = row.get("artifact_path", "")
            if not isinstance(art_val, str):
                return fail(
                    f"Rubric row #{idx + 1} `artifact_path` must be a string. Hint: run `ltro.py schema f-rubrics`."
                )
            art_raw = art_val.strip()
            if grade in ("PASS", "FAIL"):
                if not art_raw:
                    return fail(
                        f"Rubric row #{idx + 1} (`{grade}`) missing `artifact_path`. Hint: run `ltro.py schema f-rubrics`."
                    )
                resolve_existing_artifact(project, art_raw)

        claims_audit = load_json_file(Path(args.claims_audit_json), schema_name="f-claims-audit")
        if not isinstance(claims_audit, list) or not claims_audit:
            return fail(
                "`--claims-audit-json` must be a non-empty JSON array. Hint: run `ltro.py schema f-claims-audit`."
            )
        for idx, c in enumerate(claims_audit):
            if not isinstance(c, dict):
                return fail(
                    f"Claim audit row #{idx + 1} must be a JSON object. Hint: run `ltro.py schema f-claims-audit`."
                )
            if c.get("claim_type") not in CLAIM_TYPES or not _is_nonempty_str(c.get("claim")):
                return fail(
                    f"Claim audit row #{idx + 1} must specify valid non-empty string `claim` and `claim_type`. "
                    "Hint: run `ltro.py schema f-claims-audit`."
                )
            if not isinstance(c.get("evidence_type_matched"), bool) or not isinstance(c.get("supported"), bool):
                return fail(
                    f"Claim audit row #{idx + 1} must specify boolean `evidence_type_matched` and `supported`. "
                    "Hint: run `ltro.py schema f-claims-audit`."
                )
            if "rival_distinguished" in c and not isinstance(c["rival_distinguished"], bool):
                return fail(
                    f"Claim audit row #{idx + 1} `rival_distinguished` must be a boolean. "
                    "Hint: run `ltro.py schema f-claims-audit`."
                )

        frozen_pairs = Counter((c["claim"].strip(), c["claim_type"]) for c in fr.get("claims", []))
        audited_pairs = Counter((c["claim"].strip(), c["claim_type"]) for c in claims_audit)
        if audited_pairs != frozen_pairs:
            return fail(
                "Claims audit must match every frozen `(claim, claim_type)` in the freeze manifest verbatim "
                "(cannot omit frozen claims or alter their `claim_type`)."
            )

        failures: list[str] = []
        non_pass_rubrics = [r.get("rubric", f"#{i+1}") for i, r in enumerate(rubrics) if r["grade"] != "PASS"]
        if non_pass_rubrics:
            failures.append(f"non-PASS Rubrics: {', '.join(non_pass_rubrics)}")

        for i, c in enumerate(claims_audit):
            label = c.get("claim", f"claim#{i+1}")
            if c.get("evidence_type_matched") is not True or c.get("supported") is not True:
                failures.append(f"claim `{label}` failed Claim-to-Evidence type matching")
            if c["claim_type"] == "mechanistic_attribution" and c.get("rival_distinguished") is not True:
                failures.append(
                    f"mechanistic claim `{label}` lacks rival-distinguishing evidence (code check + perf gain is insufficient)"
                )

        if args.verdict == "ACCEPT" and failures:
            return fail("Gate F zero-compromise biconditional REFUSED `ACCEPT`:\n  - " + "\n  - ".join(failures))

        gf_id = next_id(ledger, "gate_f", "GF")
        receipt_path = project / "gates" / "f" / f"{gf_id}-{freeze_id}.json"
        receipt = {
            "gate_f_id": gf_id,
            "task_id": args.task,
            "freeze_id": freeze_id,
            "verdict": args.verdict,
            "rationale": args.rationale.strip(),
            "rubrics": rubrics,
            "claims_audit": claims_audit,
            "sealed_details_path": sealed_rel,
            "reviewer_model": args.reviewer_model or "unspecified",
            "invalidated": False,
            "timestamp": utc_now(),
        }
        atomic_write_json(receipt_path, receipt)
        ledger["gate_f_verdicts"][gf_id] = {
            "gate_f_id": gf_id,
            "freeze_id": freeze_id,
            "verdict": args.verdict,
            "rationale": args.rationale.strip(),
            "sealed_details_path": sealed_rel,
            "receipt_path": str(receipt_path.relative_to(project).as_posix()),
            "invalidated": False,
            "timestamp": utc_now(),
        }
        if sp and sp["status"] != "DOWNGRADED_TO_EXPLORE":
            sp["sealed_details_path"] = sealed_rel
            if args.verdict == "REJECT":
                sp["status"] = "SEALED_REJECTED"
                sp["last_rejected_freeze"] = freeze_id
                sp["note"] = f"Rejected by `{gf_id}`; re-freeze allowed only for claim-narrowing on same run"
            else:
                sp["status"] = "SEALED"

        task["status"] = "COLLECTED"
        task["deliverable"] = str(receipt_path.relative_to(project).as_posix())
        ledger["current_position"] = "SELECTING"
        save_ledger(project, ledger)
    print(f"Recorded Gate F `{gf_id}` ({freeze_id}) -> {args.verdict} (sealed details: {sealed_rel})")
    return 0


def cmd_append_finding(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)
        fid = next_id(ledger, "finding", "F")
        graph = knowledge.Evidence(ledger, project, sha256_file)
        linked = list(dict.fromkeys(args.linked_run))
        relations = {k: list(dict.fromkeys(getattr(args, k))) for k in knowledge.RELATIONS if getattr(args, k)}
        graph.require([key for ids in relations.values() for key in ids])
        full = args.strength == "broadened_check"
        graph.verify_runs(linked, partial=args.strength == "clue", full=full)
        if full:
            graph.require(relations.get("depends_on", []), full=True)
        if args.status == "SYNTHESIS_CLUE" and args.strength != "clue":
            return fail("Synthesis produces clues only.")
        if args.strength != "clue":
            if not linked and not relations.get("depends_on"):
                return fail("Empirical support requires --linked-run or --depends-on.")
            if any(graph.findings[i]["strength"] == "clue" for i in relations.get("depends_on", [])):
                return fail("Do not promote a clue without independently verified evidence.")
        if not all(v.strip() for v in (args.source, args.target, args.expectation, args.observation)):
            return fail("Source, target, expectation and observation must be nonempty.")
        evidence_file = knowledge.dev_file(project, args.evidence_path)
        linked_e = ledger["runs"][linked[0]].get("e_accept_id", "") if len(linked) == 1 else ""

        entry = {
            "finding_id": fid,
            "source": args.source.strip(),
            "target": args.target.strip(),
            "kind": args.kind,
            "expectation": args.expectation.strip(),
            "observation": args.observation.strip(),
            "strength": args.strength,
            "status": args.status,
            "evidence_path": args.evidence_path.strip(),
            "topic": args.topic.strip(),
            "linked_run": linked[0] if len(linked) == 1 else "",
            "linked_runs": linked,
            "relations": relations,
            "evidence_sha256": sha256_file(evidence_file),
            "linked_e_accept": linked_e,
            "invalidated": False,
            "timestamp": utc_now(),
        }
        ledger["findings"].append(entry)
        if args.pin:
            ledger.setdefault("focus", {})[args.pin] = fid
        save_ledger(project, ledger)
    print(f"Appended finding `{fid}` to findings.md")
    return 0


def cmd_knowledge(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=args.command != "focus"):
        ledger = load_ledger(project)
        graph = knowledge.Evidence(ledger, project, sha256_file)
        if args.command == "trace":
            result = graph.trace(args.finding)
        elif args.command == "focus":
            focus = ledger.setdefault("focus", {})
            for role in knowledge.FOCUS:
                key = getattr(args, role)
                if key == "-":
                    focus.pop(role, None)
                elif key:
                    graph.require([key])
                    focus[role] = key
            save_ledger(project, ledger)
            result = graph.context()
        else:
            if not 1 <= args.limit <= 100:
                return fail("--limit must be between 1 and 100")
            result = graph.context(args.topic, limit=args.limit)
    if args.command == "trace" or args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("\n".join(knowledge.describe(result)) or "No matching evidence.")
    return 0


def cmd_close(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    with project_lock(project, shared=False):
        ledger = load_ledger(project)

        if args.mode == "delivered":
            if not args.gate_f_id:
                return fail("`close --mode delivered` requires `--gate-f-id <GF-XXXX>`.")
            gv = ledger["gate_f_verdicts"].get(args.gate_f_id)
            if not gv or gv["verdict"] != "ACCEPT" or gv.get("invalidated"):
                return fail(f"Gate F verdict `{args.gate_f_id}` is missing, not ACCEPT, or invalidated.")
            verified_freeze(project, ledger, gv["freeze_id"])
            ledger["program_status"] = "DELIVERED_F_ACCEPTED"
            ledger["delivered_gate_f_id"] = args.gate_f_id
            ledger["close_reason"] = args.reason.strip()
            ledger["current_position"] = "FINISHED"
            save_ledger(project, ledger)
            print(f"Program CLOSED -> DELIVERED_F_ACCEPTED ({args.gate_f_id})")
            return 0

        ledger["program_status"] = "STOPPED_UNVERIFIED"
        ledger["close_reason"] = args.reason.strip()
        ledger["current_position"] = "FINISHED_UNVERIFIED"
        save_ledger(project, ledger)
    print(f"Program CLOSED -> STOPPED_UNVERIFIED (**NOT FINAL-GATE APPROVED**): {args.reason.strip()}")
    return 0


# --- Parser ------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ltro.py",
        description="Deterministic state-machine & hard-rail CLI for Long Trace Research Orchestration.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("schema", help="Print JSON Schema & minimal example for structured CLI inputs.")
    sp.add_argument(
        "name",
        choices=(*INPUT_SCHEMAS.keys(), "list", "all"),
        help="Schema name, `list`, or `all`.",
    )
    sp.add_argument("--example", action="store_true", help="Print only the ready-to-use JSON example.")
    sp.add_argument("--json", action="store_true", help="JSON output for `list`.")
    sp.set_defaults(func=cmd_schema)

    sp = sub.add_parser("init", help="Initialize a new research workspace.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--question", required=True)
    sp.add_argument("--budget", default="TBD")
    sp.add_argument("--rubrics-ref", default="RESEARCH_BRIEF.md")
    sp.add_argument("--holdout-splits", default="confirm-1,confirm-2")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(func=cmd_init)

    for command, func in (("migrate", cmd_migrate), ("rebuild", cmd_rebuild), ("export", cmd_export)):
        sp = sub.add_parser(command, help=func.__doc__)
        sp.add_argument("--project", required=True)
        if command == "export":
            sp.add_argument("--out", help="New JSON file relative to the project (default: stdout).")
        sp.set_defaults(func=func)

    sp = sub.add_parser("status", help="Show recovery-first status dashboard.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("budget", help="Update remaining budget.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--set", required=True)
    sp.set_defaults(func=cmd_budget)

    sp = sub.add_parser("dispatch", help="Validate hard gates, snapshot guards, and emit verbatim dispatch packet.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--node", required=True, choices=DISPATCH_NODES)
    sp.add_argument("--intent", required=True, choices=INTENTS)
    sp.add_argument("--question-scope", required=True)
    sp.add_argument("--evidence", default="")
    sp.add_argument("--mode", default="")
    sp.add_argument("--target-id", default="")
    sp.add_argument("--e-level", choices=E_LEVELS, default=None)
    sp.add_argument("--e-slice", default="")
    sp.add_argument("--e-accept-id", default="")
    sp.add_argument("--re-analysis-only", action="store_true")
    sp.add_argument("--formal", action="store_true")
    sp.add_argument("--code-paths", nargs="*", default=[])
    sp.add_argument("--config-file", default=None)
    sp.add_argument("--config-matrix", default="")
    sp.add_argument("--seed-keys", default=None)
    sp.add_argument("--data-ref", default="")
    sp.add_argument("--eval-ref", default="")
    sp.add_argument("--freeze-id", default="")
    sp.add_argument("--holdout-split", default="")
    sp.add_argument("--diff-summary", default="")
    sp.add_argument("--decision-at-stake", default="")
    sp.add_argument("--source-run", action="append", default=[], help="Required input for re-analysis. Repeat for joint analyses.")
    sp.add_argument("--cite", action="append", default=[], help="Finding ID used in this decision. Repeatable.")
    sp.add_argument("--topic", default="", help="Retrieve related evidence for the packet.")
    sp.add_argument("--theory", default="", help="Gate T target providing rival explanations and controls.")
    sp.add_argument("--plan-only", action="store_true")
    sp.add_argument("--header-only", action="store_true", help="Emit only the 5-line Dispatch block (when SystemPrompt already loads prompts/0X-*.md).")
    sp.add_argument("--out", default="")
    sp.set_defaults(func=cmd_dispatch)

    sp = sub.add_parser("mark", help="Transition Task-ID lifecycle status and check protected-file guards.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--task", required=True)
    sp.add_argument("--status", required=True, choices=DISPATCH_STATUSES)
    sp.add_argument("--deliverable", default="")
    sp.add_argument("--discard-reason", default="", help="Withdraw an unstarted plan with --status COLLECTED.")
    sp.add_argument("--skip-guard-check", action="store_true")
    sp.set_defaults(func=cmd_mark)

    sp = sub.add_parser("record-t", help="Validate and record a Gate T verdict + mandatory diagnostics.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--task", required=True)
    sp.add_argument("--target-id", required=True)
    sp.add_argument("--verdict", required=True, choices=VERDICTS)
    sp.add_argument("--diagnostics-json", required=True)
    sp.add_argument("--blocking-json", default="")
    sp.add_argument("--targets", default="")
    sp.add_argument("--reviewer-model", default="")
    sp.add_argument("--artifact", default="")
    sp.set_defaults(func=cmd_record_t)

    sp = sub.add_parser("downgrade-t", help="Downgrade or archive a Gate T thread after circuit breaker.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--target-id", required=True)
    sp.add_argument("--action", required=True, choices=("empirical_trial", "archive_pivot"))
    sp.add_argument("--reason", required=True)
    sp.set_defaults(func=cmd_downgrade_t)

    sp = sub.add_parser("record-e", help="Validate and record a Gate E verdict + scope fingerprint.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--task", required=True)
    sp.add_argument("--target-id", required=True)
    sp.add_argument("--level", required=True, choices=E_LEVELS)
    sp.add_argument("--verdict", required=True, choices=VERDICTS)
    sp.add_argument("--code-paths", nargs="*", default=[])
    sp.add_argument("--config-file", default=None)
    sp.add_argument("--seed-keys", default=None)
    sp.add_argument("--data-ref", required=True)
    sp.add_argument("--eval-ref", required=True)
    sp.add_argument("--branch-evidence", default="")
    sp.add_argument("--slice", required=True)
    sp.add_argument("--evidence", required=True)
    sp.add_argument("--blocking-json", default="")
    sp.add_argument("--advisory", default="")
    sp.add_argument("--reviewer-model", default="")
    sp.set_defaults(func=cmd_record_e)

    sp = sub.add_parser("check-e", help="Verify whether a Gate E ACCEPT covers code/config(seed-stripped)/data/eval.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--e-accept-id", required=True)
    sp.add_argument("--required-level", required=True, choices=E_LEVELS)
    sp.add_argument("--code-paths", nargs="*", default=[])
    sp.add_argument("--config-file", default=None)
    sp.add_argument("--seed-keys", default=None)
    sp.add_argument("--data-ref", required=True)
    sp.add_argument("--eval-ref", required=True)
    sp.set_defaults(func=cmd_check_e)

    sp = sub.add_parser("revoke-e", help="Revoke a buggy Gate E ACCEPT and cascade-invalidate downstream artifacts.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--e-accept-id", required=True)
    sp.add_argument("--reason", required=True)
    sp.add_argument("--evidence", required=True)
    sp.set_defaults(func=cmd_revoke_e)

    sp = sub.add_parser("record-run", help="Record an experiment run (enforcing holdout sealing on final-gate runs).")
    sp.add_argument("--project", required=True)
    sp.add_argument("--task", required=True)
    sp.add_argument("--run-id", required=True)
    sp.add_argument("--status", required=True, choices=("COMPLETED", "EARLY_STOPPED", "HALTED_BUG", "FAILED"))
    sp.add_argument("--stop-reason", default="")
    sp.add_argument("--e-accept-id", default="")
    sp.add_argument("--holdout-split", default="")
    sp.add_argument("--summary", default="")
    sp.add_argument("--artifact", default="")
    sp.add_argument("--sealed-output", default="")
    sp.add_argument("--manifest", default="")
    sp.add_argument("--bug-note", default="")
    sp.set_defaults(func=cmd_record_run)

    sp = sub.add_parser("compare", help="Compare paired completed development runs.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--group", required=True)
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_compare)

    sp = sub.add_parser("downgrade-holdout", help="Downgrade a contaminated holdout split to exploration data.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--split", required=True)
    sp.add_argument("--reason", required=True)
    sp.set_defaults(func=cmd_downgrade_holdout)

    sp = sub.add_parser("freeze-f", help="Create an immutable SHA-256 locked pre-Gate-F freeze manifest.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--freeze-id", required=True)
    sp.add_argument("--candidate-ref", required=True)
    sp.add_argument("--claims-json", required=True)
    sp.add_argument("--config-ref", required=True)
    sp.add_argument("--rubrics-ref", default="RESEARCH_BRIEF.md")
    sp.add_argument("--e-accept-id", required=True)
    sp.add_argument("--benchmark-run-id", required=True)
    sp.add_argument("--holdout-split", required=True)
    sp.add_argument("--seeds", default="")
    sp.add_argument("--selection-rules", default="")
    sp.set_defaults(func=cmd_freeze_f)

    sp = sub.add_parser("record-f", help="Validate zero-compromise Gate F biconditional and record verdict.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--task", required=True)
    sp.add_argument("--freeze-id", required=True)
    sp.add_argument("--verdict", required=True, choices=VERDICTS)
    sp.add_argument("--rubrics-json", required=True)
    sp.add_argument("--claims-audit-json", required=True)
    sp.add_argument("--rationale", required=True)
    sp.add_argument("--sealed-details-path", required=True)
    sp.add_argument("--reviewer-model", default="")
    sp.set_defaults(func=cmd_record_f)

    for name, help_text in (("recall", "Recall development evidence and counterexamples."),
                            ("trace", "Trace a finding, source runs and decisions as JSON."),
                            ("focus", "Pin findings for resume and dispatch. Use - to clear a pin.")):
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument("--project", required=True)
        sp.add_argument("--json", action="store_true")
        if name == "trace":
            sp.add_argument("--finding", required=True)
        elif name == "focus":
            for role in knowledge.FOCUS:
                sp.add_argument("--" + role, metavar="FINDING_ID")
        else:
            sp.add_argument("--topic", default="")
            sp.add_argument("--limit", type=int, default=6)
        sp.set_defaults(func=cmd_knowledge)

    sp = sub.add_parser("append-finding", help="Append an immutable finding entry to findings.md.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--source", required=True)
    sp.add_argument("--target", required=True)
    sp.add_argument("--kind", default="empirical", choices=FINDING_KINDS)
    sp.add_argument("--expectation", required=True)
    sp.add_argument("--observation", required=True)
    sp.add_argument("--strength", required=True, choices=EVIDENCE_STRENGTHS)
    sp.add_argument("--status", required=True, choices=FINDING_STATUSES)
    sp.add_argument("--evidence-path", required=True)
    sp.add_argument("--linked-run", action="append", default=[], help="Necessary source run. Repeatable.")
    sp.add_argument("--pin", choices=knowledge.FOCUS)
    sp.add_argument("--topic", default="")
    for relation in knowledge.RELATIONS:
        sp.add_argument("--" + relation.replace("_", "-"), action="append", default=[], metavar="FINDING_ID")
    sp.set_defaults(func=cmd_append_finding)

    sp = sub.add_parser("close", help="Close the program as delivered (requires valid Gate F ACCEPT) or early_stop.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--mode", required=True, choices=("delivered", "early_stop"))
    sp.add_argument("--reason", required=True)
    sp.add_argument("--gate-f-id", default="")
    sp.set_defaults(func=cmd_close)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (GuardError, knowledge.EvidenceError, experiments.ExperimentError, storage.StorageError, sqlite3.Error, OSError) as exc:
        return fail(str(exc), code=2)


if __name__ == "__main__":
    raise SystemExit(main())
