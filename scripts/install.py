#!/usr/bin/env python3
"""Install the long-trace-research-orchestration skill into Antigravity, Codex, Claude Code, Cursor, OpenCode, or custom paths."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

SKILL_NAME = "long-trace-research-orchestration"
REPO_ROOT = Path(__file__).resolve().parent.parent
REQUIRED_FILES = [
    "SKILL.md",
    "LICENSE",
    "scripts/ltro.py",
    "scripts/storage.py",
    "scripts/experiments.py",
    "scripts/knowledge.py",
    "references/harness-adapters.md",
    "prompts/00-center.md",
    "prompts/01-explore.md",
    "prompts/02-gate-t-theory-review.md",
    "prompts/03-eng-implement.md",
    "prompts/04-gate-e-verify.md",
    "prompts/05-experiment.md",
    "prompts/06-rebuttal.md",
    "prompts/07-synthesis.md",
    "prompts/08-gate-f-final-review.md",
    "resources/RESEARCH_BRIEF.template.md",
    "resources/STATE.template.md",
    "resources/findings.template.md",
]
COPY_ITEMS = [
    "SKILL.md",
    "README.md",
    "LICENSE",
    "prompts",
    "scripts",
    "resources",
    "references",
    "outputs",
]
TARGETS = (
    "antigravity-workspace",
    "antigravity-global",
    "codex",
    "codex-workspace",
    "claude",
    "claude-workspace",
    "cursor",
    "opencode",
    "all-local",
    "custom",
)


def default_dest(target: str, workspace: Path | None) -> Path:
    ws = workspace or Path.cwd()
    home = Path.home()
    mapping = {
        "antigravity-workspace": ws / ".agents" / "skills" / SKILL_NAME,
        "antigravity-global": home / ".gemini" / "config" / "skills" / SKILL_NAME,
        "codex": home / ".codex" / "skills" / SKILL_NAME,
        "codex-workspace": ws / ".codex" / "skills" / SKILL_NAME,
        "claude": home / ".claude" / "skills" / SKILL_NAME,
        "claude-workspace": ws / ".claude" / "skills" / SKILL_NAME,
        "cursor": ws / ".cursor" / "skills" / SKILL_NAME,
        "opencode": home / ".config" / "opencode" / "skills" / SKILL_NAME,
    }
    if target not in mapping:
        raise ValueError(f"Unsupported target: {target}")
    return mapping[target]


def detect_local_destinations(workspace: Path | None) -> list[Path]:
    """Return existing harness skill roots under workspace (or home when workspace omitted) for `all-local` installs."""
    if workspace is not None:
        base = workspace.resolve()
        candidates = [
            base / ".agents" / "skills",
            base / ".codex" / "skills",
            base / ".claude" / "skills",
            base / ".cursor" / "skills",
            base / ".config" / "opencode" / "skills",
        ]
    else:
        home = Path.home().resolve()
        candidates = [
            home / ".agents" / "skills",
            home / ".gemini" / "config" / "skills",
            home / ".codex" / "skills",
            home / ".claude" / "skills",
            home / ".cursor" / "skills",
            home / ".config" / "opencode" / "skills",
        ]
    dests: list[Path] = []
    seen: set[Path] = set()
    for root in candidates:
        res = root.resolve()
        if res.is_dir():
            dest = (res / SKILL_NAME).resolve()
            if dest not in seen and dest != REPO_ROOT:
                seen.add(dest)
                dests.append(dest)
    return dests


def verify_source() -> None:
    missing = [rel for rel in REQUIRED_FILES if not (REPO_ROOT / rel).is_file()]
    if missing:
        raise FileNotFoundError(f"Incomplete skill source; missing: {', '.join(missing)}")


def verify_dest(dest: Path) -> None:
    missing = [rel for rel in REQUIRED_FILES if not (dest / rel).is_file()]
    if missing:
        raise RuntimeError(f"Installed skill verification failed; missing: {', '.join(missing)}")


def install(dest: Path, mode: str, force: bool) -> None:
    verify_source()
    dest = dest.resolve()
    if dest == REPO_ROOT:
        raise ValueError("Destination cannot be the repository root itself.")

    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        if not force:
            raise FileExistsError(f"Destination already exists: {dest} (pass --force to replace)")
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        else:
            shutil.rmtree(dest)

    actual_mode = mode
    if actual_mode == "symlink":
        try:
            os.symlink(REPO_ROOT, dest, target_is_directory=True)
        except OSError as exc:
            print(f"[warn] Symlink failed ({exc}); falling back to copy mode.", file=sys.stderr)
            actual_mode = "copy"

    if actual_mode == "copy":
        dest.mkdir(parents=True, exist_ok=True)
        for item in COPY_ITEMS:
            src = REPO_ROOT / item
            dst = dest / item
            if src.is_dir():
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            elif src.is_file():
                shutil.copy2(src, dst)

    verify_dest(dest)
    print(f"Installed '{SKILL_NAME}' ({actual_mode}) -> {dest}")


def main() -> int:
    parser = argparse.ArgumentParser(description=f"Install {SKILL_NAME} skill across agent harnesses.")
    parser.add_argument(
        "--target",
        choices=TARGETS,
        default="antigravity-workspace",
        help="Install target preset (default: antigravity-workspace).",
    )
    parser.add_argument("--workspace", type=Path, help="Workspace or home root for workspace/all-local targets.")
    parser.add_argument("--dest", type=Path, help="Explicit destination path (required when --target custom).")
    parser.add_argument("--mode", choices=["symlink", "copy"], default="copy", help="Install mode (default: copy).")
    parser.add_argument("--force", action="store_true", help="Overwrite existing installation.")
    args = parser.parse_args()

    if args.target == "custom":
        if not args.dest:
            parser.error("--dest is required when --target custom")
        install(args.dest, args.mode, args.force)
        return 0

    if args.target == "all-local":
        dests = detect_local_destinations(args.workspace)
        if not dests:
            print("[warn] No existing harness skill directories detected; pass a specific --target.", file=sys.stderr)
            return 1
        for d in dests:
            install(d, args.mode, args.force)
        return 0

    install(default_dest(args.target, args.workspace), args.mode, args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
