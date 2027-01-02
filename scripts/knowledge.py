"""Evidence lineage and bounded research context. Decisions remain with Center."""

from __future__ import annotations

from collections import defaultdict, deque
import re
from pathlib import Path

RELATIONS = ("supports", "contradicts", "refines", "depends_on")
FOCUS = ("finding", "counterexample", "unknown")


class EvidenceError(ValueError):
    pass


def dev_file(project: Path, raw: str) -> Path:
    """Use the same origin check for all development artifacts and evidence."""
    path = (project / raw).resolve()
    if not raw or not path.is_file() or path.is_relative_to((project / "sealed-holdout").resolve()):
        raise EvidenceError(f"Expected an existing unsealed development file: {raw!r}")
    return path


def run_ids(entry):
    return entry.get("linked_runs") or ([entry["linked_run"]] if entry.get("linked_run") else [])


def descendants(roots, parents):
    children = defaultdict(list)
    for key, sources in parents.items():
        for source in sources:
            children[source].append(key)
    affected = set(roots)
    queue = deque(roots)
    while queue:
        for key in children[queue.popleft()]:
            if key not in affected:
                affected.add(key)
                queue.append(key)
    return affected


def revoke(ledger, e_id):
    """Only necessary dependencies propagate invalidation. Never erase counterevidence."""
    runs = ledger["runs"]
    findings = {f["finding_id"]: f for f in ledger["findings"]}
    affected = descendants(
        {k for k, r in runs.items() if r.get("e_accept_id") == e_id},
        {k: r.get("source_runs", []) for k, r in runs.items()},
    )
    impacted = descendants(
        {k for k, f in findings.items() if f.get("linked_e_accept") == e_id or affected.intersection(run_ids(f))},
        {k: f.get("relations", {}).get("depends_on", []) for k, f in findings.items()},
    )
    for table, ids in ((runs, affected), (findings, impacted)):
        for key in ids:
            table[key].update(invalidated=True, invalidated_by=e_id)
    return sorted(affected), sorted(impacted)


def compact(text, limit=240):
    line = " ".join(str(text).split())
    return line if len(line) <= limit else line[:limit-1] + "…"


def _terms(text):
    # CJK substrings support topic recall without a tokenizer dependency.
    text = text.casefold()
    words = re.findall(r"[a-z0-9]{3,}", text)
    for segment in re.findall(r"[\u3400-\u9fff]+", text):
        words.extend(segment[i:i+2] for i in range(len(segment)-1))
    return set(words) - {"and", "for", "the", "with", "from", "how", "what", "this", "that"}


class Evidence:
    def __init__(self, ledger, project=None, digest=None):
        self.ledger = ledger
        self.project = project
        self.digest = digest
        self.runs = ledger["runs"]
        self.findings = {f["finding_id"]: f for f in ledger["findings"]}
        self.checked = set()

    def verify_runs(self, ids, *, partial=False, full=False):
        """Walk the full parent chain. Cache checks only inside this command."""
        queue = list(ids)
        verified = set()
        while queue:
            key = queue.pop()
            if (key, partial, full) in self.checked or (key, partial, full) in verified:
                continue
            run = self.runs.get(key)
            if not run or run.get("invalidated") or run.get("legacy_unverified") or run.get("bug_flag"):
                raise EvidenceError(f"Unknown, invalidated or unverified run: {key}")
            if run.get("is_holdout") or run.get("holdout_split"):
                raise EvidenceError(f"Sealed run cannot enter research context: {key}")
            if run["status"] != "COMPLETED" and not (partial and run["status"] == "EARLY_STOPPED"):
                raise EvidenceError(f"Run {key} is {run['status']}")
            if run.get("re_analysis_only"):
                if not run.get("source_runs"):
                    raise EvidenceError(f"Missing re-analysis provenance: {key}")
            elif self.ledger["e_accepts"].get(run.get("e_accept_id"), {}).get("status") != "VALID":
                raise EvidenceError(f"Run {key} lacks valid Gate E coverage")
            elif full and (run.get("e_binding", {}).get("required_level") != "FULL_E"
                           or self.ledger["e_accepts"][run["e_accept_id"]]["level"] != "FULL_E"):
                raise EvidenceError(f"Broadening requires formal FULL_E evidence: {key}")
            if self.digest:
                paths = {**run.get("artifact_files", {}), run["artifact"]: run.get("artifact_sha256")}
                for raw, expected in paths.items():
                    path = dev_file(self.project, raw)
                    if not expected or self.digest(path) != expected:
                        raise EvidenceError(f"Artifact missing digest or changed for {key}: {raw}")
            verified.add((key, partial, full))
            queue.extend(run.get("source_runs", []))
        # A failed parent must leave every tentative descendant untrusted.
        self.checked.update(verified)

    def require(self, ids, *, full=False):
        seen = set()
        queue = list(ids)
        while queue:
            key = queue.pop()
            if key in seen:
                continue
            seen.add(key)
            f = self.findings.get(key)
            if (not f or f["kind"] in ("invalidation", "holdout") or f.get("invalidated")
                    or f.get("legacy_unverified") or f["strength"] == "final_benchmark"):
                raise EvidenceError(f"Unknown or unavailable research finding: {key}")
            self.verify_runs(run_ids(f), partial=f["strength"] == "clue", full=full or f["strength"] == "broadened_check")
            if self.digest and f.get("evidence_sha256"):
                path = dev_file(self.project, f["evidence_path"])
                if self.digest(path) != f["evidence_sha256"]:
                    raise EvidenceError(f"Finding evidence changed: {key}")
            queue.extend(f.get("relations", {}).get("depends_on", []))

    def available(self, key):
        try:
            self.require([key])
            return True
        except (EvidenceError, OSError):
            return False

    def context(self, topic="", cited=(), limit=6):
        """Prefer explicit evidence, exact topics and counterexamples over recency."""
        self.require(cited)
        focus = self.ledger.get("focus", {})
        anchors = {role: key for role, key in focus.items() if self.available(key)}
        topic = topic.strip().casefold()
        terms = _terms(topic)
        ranked = []
        for key, f in reversed(self.findings.items()):
            text = " ".join(f.get(k, "") for k in ("target", "topic", "observation", "expectation")).casefold()
            score = (3 if topic and topic in text else 0) + len(terms & _terms(text))
            if score or not topic:
                ranked.append((score, key))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        # Stable sorting keeps newest first within equal scores.
        order = list(dict.fromkeys([*cited, *anchors.values()]))
        for _, key in ranked:
            if len(order) >= limit:
                break
            if key not in order and self.available(key):
                order.append(key)
        # A challenge may use completely different vocabulary from the original theory.
        related = []
        for key, f in reversed(self.findings.items()):
            for other in f.get("relations", {}).get("contradicts", []):
                if key in order or other in order:
                    related.extend([key, other])
        priority = [*cited, *anchors.values(), *order[:1], *related, *order]
        selected = []
        for key in priority:
            if key not in selected and self.available(key):
                selected.append(key)
                if len(selected) == limit:
                    break
        rows = []
        for key in selected:
            f = self.findings[key]
            rows.append({
                "id": key, "target": compact(f["target"], 80), "kind": f["kind"],
                "status": f["status"], "strength": f["strength"],
                "observation": compact(f["observation"]), "runs": run_ids(f),
                "expectation": compact(f["expectation"]), "evidence_path": f["evidence_path"],
                "relations": {rel: [i for i in ids if i in selected] for rel, ids in f.get("relations", {}).items()},
            })
        return {"focus": anchors, "findings": rows}

    def trace(self, key):
        if key not in self.findings:
            raise EvidenceError(f"Unknown finding: {key}")
        queue = [key]
        graph = {}
        while queue:
            fid = queue.pop()
            if fid in graph:
                continue
            f = self.findings[fid]
            if f["kind"] == "holdout" or f["strength"] == "final_benchmark":
                raise EvidenceError("Sealed evidence is outside development trace")
            graph[fid] = {**f, "available": self.available(fid)}
            for ids in f.get("relations", {}).values():
                queue.extend(ids)
        incoming = [{"from": k, "relation": rel, "available": self.available(k)}
                    for k, item in self.findings.items()
                    for rel, ids in item.get("relations", {}).items() if key in ids]
        runs = {}
        queue = [rid for item in graph.values() for rid in run_ids(item)]
        while queue:
            rid = queue.pop()
            if rid in runs:
                continue
            r = self.runs[rid]
            if r.get("is_holdout"):
                raise EvidenceError("Sealed run is outside development trace")
            task = self.ledger["dispatches"][r["task_id"]]
            runs[rid] = {**r, "original_question": task.get("question_scope", ""),
                         "decision_at_stake": task.get("decision_at_stake", ""),
                         "theory_id": task.get("theory_id", "")}
            queue.extend(r.get("source_runs", []))
        decisions = [{"task": tid, "decision": task.get("decision_at_stake", ""), "cited": task["finding_ids"]}
                     for tid, task in self.ledger["dispatches"].items()
                     if key in task.get("finding_ids", [])]
        return {"root": key, "findings": graph, "incoming": incoming, "runs": runs, "decisions": decisions}


def describe(context):
    roles = {k: r for r, k in context["focus"].items()}
    return [
        f"{f['id']} {roles.get(f['id'], f['kind'])} [{f['status']} / {f['strength']}] "
        f"{f['target']} — {f['observation']} ({compact(f['evidence_path'], 120)})"
        + "".join(f" {rel} {','.join(ids)}" for rel, ids in f["relations"].items() if ids)
        for f in context["findings"]
    ]
