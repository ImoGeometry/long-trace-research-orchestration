"""Validated development experiment manifests and descriptive paired contrasts."""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from itertools import product
from pathlib import Path


class ExperimentError(ValueError):
    pass


def _unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ExperimentError("Duplicate JSON key in experiment metadata.")
    return obj


def _canonical(value):
    try:
        return json.dumps(value, sort_keys=True, allow_nan=False)
    except ValueError as exc:
        raise ExperimentError("Experiment metadata must contain finite values.") from exc


def _digest(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _number(value):
    return type(value) in (float, int) and (type(value) is int or math.isfinite(value))


def read_object(path: Path) -> dict:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ExperimentError(f"Cannot read JSON object {path}: {exc}") from exc
    if not isinstance(obj, dict) or not obj or not all(map(_text, obj)):
        raise ExperimentError(f"Expected a nonempty JSON object in {path}.")
    _canonical(obj)
    return obj


def _sample_digest(path):
    labels = {}
    try:
        with path.open(encoding="utf-8") as stream:
            for i, line in enumerate(stream, 1):
                row = json.loads(line, object_pairs_hook=_unique)
                if not isinstance(row, dict):
                    raise ExperimentError(f"Invalid prediction row {i}.")
                sample = row.get("sample_id")
                label = row.get("label")
                if not (_text(sample) or type(sample) is int) or sample in labels:
                    raise ExperimentError(f"Missing or duplicate sample_id on row {i}.")
                if not (_text(label) or _number(label) or isinstance(label, bool)) or not _number(row.get("score")):
                    raise ExperimentError(f"Expected label and finite score on row {i}.")
                labels[sample] = label
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ExperimentError(f"Invalid predictions JSONL: {exc}") from exc
    if not labels:
        raise ExperimentError("Empty predictions JSONL.")
    return _digest(sorted(labels.items(), key=lambda item: _canonical(item[0])))


def read_manifest(project, raw_path, binding, sha256_file):
    """Verify factor assignments against actual config and hash all sidecars."""
    files = {}

    def local_file(raw):
        if not _text(raw):
            raise ExperimentError("Expected a non-empty development file path.")
        path = (project / raw).resolve()
        if (not path.is_relative_to(project) or path.is_relative_to((project / "sealed-holdout").resolve())
                or not path.is_file()):
            raise ExperimentError(f"Expected a development file inside the project, outside sealed-holdout: {raw}")
        files[path.relative_to(project).as_posix()] = sha256_file(path)
        return path

    m = read_object(local_file(raw_path))
    if not _text(m.get("group")) or type(m.get("seed")) is not int:
        raise ExperimentError("Manifest requires group and an integer seed.")
    for key in ("baseline", "factors", "metrics", "fixed"):
        if not isinstance(m.get(key), dict) or not m[key] or not all(map(_text, m[key])):
            raise ExperimentError(f"Manifest requires a nonempty {key} object.")
    if not all(map(_number, m["metrics"].values())):
        raise ExperimentError("Metrics must be finite numbers.")
    factors = m["factors"]
    if factors.keys() != m["baseline"].keys() or factors.keys() & m["fixed"].keys():
        raise ExperimentError("Baseline and factors must use identical keys, disjoint from fixed.")
    fp = binding["fingerprint"]
    if not fp["config_file"]:
        raise ExperimentError("Paired comparison requires a JSON configuration file.")
    config = read_object(project / fp["config_file"])
    seed_keys = {key.lower() for key in fp["seed_keys"]}
    seed_key = m.get("seed_key", "seed")
    if (not _text(seed_key) or seed_key.lower() not in seed_keys
            or type(config.get(seed_key)) is not int or config[seed_key] != m["seed"]):
        raise ExperimentError("Manifest seed does not match actual configured seed or Gate E policy.")
    for key, value in factors.items():
        if key.lower() in seed_keys or key not in config or _canonical(value) != _canonical(config[key]):
            raise ExperimentError(f"Manifest factor {key} does not match the actual config or is a seed.")
    for key, value in m["fixed"].items():
        if key in config and _canonical(config[key]) != _canonical(value):
            raise ExperimentError(f"Manifest fixed condition {key} differs from the actual config.")
    m["fixed_config_sha256"] = _digest({k: v for k, v in config.items() if k not in factors and k != seed_key})
    m["sample_sha256"] = None
    if "predictions" in m or "threshold_source" in m:
        if not _text(m.get("threshold_source")):
            raise ExperimentError("Predictions require threshold_source.")
        m["sample_sha256"] = _sample_digest(local_file(m.get("predictions")))
    if not isinstance(m.get("telemetry", []), list):
        raise ExperimentError("telemetry must be an array of file paths.")
    for raw in m.get("telemetry", []):
        local_file(raw)
    return m, files


def compare(group, runs):
    """Only compare unambiguous cells with identical controls and a shared seed."""
    report = {"group": group, "pairs": [], "interactions": [], "limitations": []}
    issues = report["limitations"]
    if not runs:
        issues.append("No eligible completed development runs.")
        return report
    controls = defaultdict(set)
    cells = defaultdict(dict)
    levels = defaultdict(dict)
    baseline = runs[0]["manifest"]["baseline"]
    for run in runs:
        m = run["manifest"]
        fp = run["e_binding"]["fingerprint"]
        for key in ("code_hash", "data_ref", "eval_ref", "seed_keys"):
            controls[key].add(_canonical(fp[key]))
        for key in ("baseline", "fixed", "fixed_config_sha256", "sample_sha256", "threshold_source"):
            controls[key].add(_canonical(m.get(key)))
        controls["seed_key"].add(_canonical(m.get("seed_key", "seed")))
        controls["metrics"].add(_canonical(sorted(m["metrics"])))
        for k, v in m["factors"].items():
            levels[k][_canonical(v)] = v
        row = cells[m["seed"]]
        key = _canonical(m["factors"])
        if key in row:
            issues.append(f"Duplicate cell for seed {m['seed']}: {key}.")
            row[key] = None
        else:
            row[key] = run
    mixed = [key for key, values in controls.items() if len(values) > 1]
    if mixed:
        issues.append("Incomparable controls: " + ", ".join(mixed))
        return report

    base = _canonical(baseline)
    treatments = set().union(*cells.values()) - {base}
    if not treatments:
        issues.append("Missing non-baseline cell.")
    for seed, row in sorted(cells.items()):
        ref = row.get(base)
        if not ref:
            issues.append(f"Missing or ambiguous baseline for seed {seed}.")
            continue
        for key in sorted(treatments):
            candidate = row.get(key)
            if not candidate:
                issues.append(f"Unpaired cell for seed {seed}: {key}.")
                continue
            m = candidate["manifest"]
            report["pairs"].append({
                "seed": seed, "baseline_run": ref["run_id"], "run": candidate["run_id"],
                "factors": m["factors"],
                "changed_factors": [k for k, v in m["factors"].items() if _canonical(v) != _canonical(baseline[k])],
                "delta": {k: v - ref["manifest"]["metrics"][k] for k, v in m["metrics"].items()},
            })
        if len(baseline) != 2:
            continue
        a, b = sorted(baseline)
        alternatives = [[v for key, v in levels[k].items() if key != _canonical(baseline[k])] for k in (a, b)]
        if not all(alternatives):
            issues.append(f"Missing factor levels for interaction at seed {seed}.")
        for x, y in product(*alternatives):
            specs = [baseline, {**baseline, a: x}, {**baseline, b: y}, {a: x, b: y}]
            block = [row.get(_canonical(s)) for s in specs]
            if not all(block):
                issues.append(f"Incomplete interaction for seed {seed}, {a}={x}, {b}={y}.")
                continue
            m00, m10, m01, m11 = [r["manifest"]["metrics"] for r in block]
            report["interactions"].append({
                "seed": seed, "factors": specs[-1], "runs_00_10_01_11": [r["run_id"] for r in block],
                "delta": {k: m11[k] - m10[k] - m01[k] + m00[k] for k in m00},
            })
    if len(baseline) > 2:
        issues.append("Interactions require a group with exactly two factors.")
    report["baseline"] = baseline
    return report
