"""SQLite ledger and recoverable Markdown publication. CLI callers hold project_lock."""

from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Iterator
import uuid


VERSION = 4
TABLES = {
    "dispatches": "task_id",
    "gate_t_threads": "target_id",
    "gate_e_threads": "target_id",
    "e_accepts": "e_accept_id",
    "holdout_splits": None,
    "runs": "run_id",
    "freezes": "freeze_id",
    "gate_f_verdicts": "gate_f_id",
    "findings": "finding_id",
    "alerts": None,
}
EDGES = {
    "run_sources": ("runs", "runs"),
    "finding_runs": ("findings", "runs"),
    "finding_relations": ("findings", "findings"),
}
VIEWS = ("STATE.md", "findings.md")


class StorageError(Exception):
    pass


def path(project: Path) -> Path:
    return project / ".ltro" / "ledger.sqlite3"


def legacy_path(project: Path) -> Path:
    return project / ".ltro" / "ledger.json"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_digest(fp: Path) -> str | None:
    return digest(fp.read_bytes()) if fp.is_file() else None


def _schema(db: sqlite3.Connection) -> None:
    db.execute(f"PRAGMA user_version = {VERSION}")
    db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    for name in TABLES:
        db.execute(f"CREATE TABLE {name} (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    for name, (source, target) in EDGES.items():
        constraint = ", CHECK(owner != target)" if source == target else ""
        db.execute(f"""CREATE TABLE {name} (
            owner TEXT NOT NULL REFERENCES {source}(id),
            kind TEXT NOT NULL,
            target TEXT NOT NULL REFERENCES {target}(id),
            PRIMARY KEY(owner, kind, target){constraint}
        )""")
        db.execute(f"CREATE INDEX {name}_reverse ON {name}(target)")
    db.execute("""CREATE TABLE pending_views (
        name TEXT PRIMARY KEY, previous_sha256 TEXT, expected_sha256 TEXT NOT NULL, content BLOB NOT NULL
    )""")


@contextmanager
def _open(fp: Path, create: bool = False) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(fp, timeout=15)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        if not create and db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            raise StorageError(f"Unsupported SQLite schema in {fp}")
        yield db


def _items(ledger: dict, name: str):
    if name == "alerts":
        return ((str(i), entry) for i, entry in enumerate(ledger[name]))
    if name == "findings":
        return ((entry["finding_id"], entry) for entry in ledger[name])
    return ledger[name].items()


def _store(db: sqlite3.Connection, ledger: dict) -> None:
    """Preserve insertion order via rowid. Edge destinations live only in the edge tables."""
    # Retired entities and their edges may be removed in either order within this transaction.
    db.execute("PRAGMA defer_foreign_keys = ON")
    metadata = {key: value for key, value in ledger.items() if key not in TABLES}
    _sync_rows(db, "metadata", metadata.items())
    edges = {name: {} for name in EDGES}

    def link(table, owner, kind, targets):
        if not isinstance(targets, list) or not all(isinstance(t, str) and t for t in targets):
            raise StorageError(f"Invalid {table} for {owner}")
        if targets:
            edges[table][owner, kind] = targets
        return []

    def records(table, id_key):
        for key, entry in _items(ledger, table):
            if not isinstance(key, str) or not key or (id_key and entry.get(id_key) != key):
                raise StorageError(f"Inconsistent {table} ID: {key}")
            row = dict(entry)
            if table == "runs" and "source_runs" in row:
                row["source_runs"] = link("run_sources", key, "", row["source_runs"])
            elif table == "findings":
                if "linked_runs" in row:
                    row["linked_runs"] = link("finding_runs", key, "", row["linked_runs"])
                if "relations" in row:
                    row["relations"] = {
                        kind: link("finding_relations", key, kind, targets)
                        for kind, targets in row["relations"].items()
                    }
            yield key, row

    for table, id_key in TABLES.items():
        _sync_rows(db, table, records(table, id_key))
    for table, groups in edges.items():
        old = {}
        for owner, kind, target in db.execute(f"SELECT * FROM {table} ORDER BY rowid"):
            old.setdefault((owner, kind), []).append(target)
        for owner, kind in old.keys() | groups.keys():
            targets = groups.get((owner, kind), [])
            if old.get((owner, kind)) != targets:
                db.execute(f"DELETE FROM {table} WHERE owner=? AND kind=?", (owner, kind))
                db.executemany(f"INSERT INTO {table} VALUES (?, ?, ?)", ((owner, kind, t) for t in targets))


def _sync_rows(db: sqlite3.Connection, table: str, items) -> None:
    key_col, value_col = ("key", "value") if table == "metadata" else ("id", "payload")
    previous = dict(db.execute(f"SELECT * FROM {table}"))
    seen = set()
    for key, entry in items:
        if key in seen:
            raise StorageError(f"Duplicate {table} ID: {key}")
        seen.add(key)
        value = json.dumps(entry)
        if key not in previous:
            db.execute(f"INSERT INTO {table} VALUES (?, ?)", (key, value))
        elif previous.pop(key) != value:
            db.execute(f"UPDATE {table} SET {value_col}=? WHERE {key_col}=?", (value, key))
    db.executemany(f"DELETE FROM {table} WHERE {key_col}=?", ((key,) for key in previous))


def load(project: Path) -> dict[str, Any]:
    """Read one consistent snapshot without writing files. Recovery is separate."""
    fp = path(project)
    if not fp.is_file():
        if legacy_path(project).is_file():
            raise StorageError("Legacy ledger.json detected. Run `ltro.py migrate --project <path>` first.")
        raise StorageError(f"Not an initialized ltro project (missing {fp}). Run `ltro.py init` first.")
    with _open(fp) as db:
        db.execute("BEGIN")
        ledger = {key: json.loads(value) for key, value in db.execute("SELECT * FROM metadata")}
        for table in TABLES:
            ledger[table] = {k: json.loads(v) for k, v in db.execute(f"SELECT * FROM {table} ORDER BY rowid")}
        for name, (table, _) in EDGES.items():
            for key, kind, target in db.execute(f"SELECT * FROM {name} ORDER BY rowid"):
                row = ledger[table][key]
                if name == "finding_relations":
                    row["relations"][kind].append(target)
                else:
                    row["source_runs" if name == "run_sources" else "linked_runs"].append(target)
        for name in ("alerts", "findings"):
            ledger[name] = list(ledger[name].values())
        return ledger


def _publish(fp: Path, data: bytes) -> None:
    tmp = fp.with_suffix(f".tmp.{uuid.uuid4().hex}")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, fp)
    finally:
        tmp.unlink(missing_ok=True)


def recover(project: Path, *, rebuilding: bool = False) -> None:
    """Replay exactly the committed bytes, never replacing an unexpected edit."""
    if not path(project).is_file():
        return
    with _open(path(project)) as db:
        if not db.execute("SELECT 1 FROM pending_views").fetchone():
            return
        # Concurrent shared-lock readers may both have observed a pending publication.
        with db:
            db.execute("BEGIN IMMEDIATE")
            for name, previous, expected, data in db.execute("SELECT * FROM pending_views"):
                if name not in VIEWS or digest(data) != expected:
                    raise StorageError(f"Damaged pending view: {name}")
                fp = project / name
                actual = file_digest(fp)
                if actual == expected:
                    continue
                if actual != previous:
                    if rebuilding:
                        continue  # Leave the change visible to the snapshot guards.
                    raise StorageError(f"External edit during publication of {name}. Inspect it and run `rebuild`.")
                _publish(fp, data)
            db.execute("DELETE FROM pending_views")


def save(project: Path, ledger: dict, views: dict[str, tuple[str | None, bytes]]) -> None:
    """Commit all entities, edges, guard hashes and publication intents together."""
    fp = path(project)
    new = not fp.exists()
    target = fp.with_suffix(f".tmp.{uuid.uuid4().hex}") if new else fp
    try:
        with _open(target, create=new) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if new:
                _schema(db)
            _store(db, ledger)
            db.execute("DELETE FROM pending_views")
            for name, (previous, data) in views.items():
                if digest(data) != previous:
                    db.execute("INSERT INTO pending_views VALUES (?, ?, ?, ?)", (name, previous, digest(data), data))
        if new:
            os.replace(target, fp)
    finally:
        if new:
            target.unlink(missing_ok=True)
    try:
        recover(project)
    except (OSError, sqlite3.Error, StorageError) as exc:
        raise StorageError(f"Ledger committed. Markdown publication interrupted: {exc}") from exc


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise StorageError(f"Duplicate key in ledger.json: {key}")
        obj[key] = value
    return obj


def read_legacy(project: Path) -> dict:
    """Validate v3 identities and references before creating the database."""
    if path(project).exists():
        raise StorageError("SQLite ledger already exists. Migration never overwrites it.")
    ledger = json.loads(legacy_path(project).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_object)
    if not isinstance(ledger, dict) or ledger.get("schema_version") != 3:
        raise StorageError("Migration requires a v3 ledger.json")
    for table in TABLES:
        expected = list if table in ("alerts", "findings") else dict
        if not isinstance(ledger.get(table), expected):
            raise StorageError(f"Missing or malformed v3 table: {table}")
    for table, counter, prefix in (
        ("dispatches", "task", "T"), ("findings", "finding", "F"),
        ("e_accepts", "e_accept", "E"), ("gate_f_verdicts", "gate_f", "GF"),
    ):
        ids = [k for k, _ in _items(ledger, table)]
        if ledger["counters"].get(counter, 0) != len(ids) or set(ids) != {
            f"{prefix}-{i:04d}" for i in range(1, len(ids) + 1)
        }:
            raise StorageError(f"Inconsistent v3 counter or IDs for {table}")
    for run in ledger["runs"].values():
        if run["task_id"] not in ledger["dispatches"]:
            raise StorageError(f"Unknown task for run {run['run_id']}")
        if not run.get("artifact_sha256") or (run.get("re_analysis_only") and not run.get("source_runs")):
            run["legacy_unverified"] = True
        if not run.get("re_analysis_only") and run.get("e_accept_id") not in ledger["e_accepts"]:
            raise StorageError(f"Unknown E for run {run['run_id']}")
    for finding in ledger["findings"]:
        linked = finding.get("linked_run")
        if linked:
            run = ledger["runs"].get(linked)
            if run is None or finding.get("linked_e_accept", "") != run.get("e_accept_id", ""):
                raise StorageError(f"Inconsistent v3 evidence for {finding['finding_id']}")
            finding["linked_runs"] = [linked]
            if run.get("legacy_unverified"):
                finding["legacy_unverified"] = True
        elif not finding.get("linked_runs"):
            finding["legacy_unverified"] = True
    for fr in ledger["freezes"].values():
        if fr["benchmark_run_id"] not in ledger["runs"] or fr["e_accept_id"] not in ledger["e_accepts"]:
            raise StorageError(f"Inconsistent v3 freeze {fr['freeze_id']}")
    for verdict in ledger["gate_f_verdicts"].values():
        if verdict["freeze_id"] not in ledger["freezes"]:
            raise StorageError(f"Unknown freeze for {verdict['gate_f_id']}")
    ledger["schema_version"] = VERSION
    return ledger
