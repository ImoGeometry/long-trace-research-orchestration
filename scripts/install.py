#!/usr/bin/env python3
"""Install the long-trace-research-orchestration skill into Antigravity, Codex, or a custom path."""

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
    "outputs",
]


def default_dest(target: str, workspace: Path | None) -> Path:
    if target == "antigravity-workspace":
        base = workspace or Path.cwd()
        return base / ".agents" / "skills" / SKILL_NAME
    if target == "antigravity-global":
        return Path.home() / ".gemini" / "config" / "skills" / SKILL_NAME
    if target == "codex":
        return Path.home() / ".codex" / "skills" / SKILL_NAME
    raise ValueError(f"Unsupported target: {target}")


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

    if mode == "symlink":
        try:
            os.symlink(REPO_ROOT, dest, target_is_directory=True)
        except OSError as exc:
            print(f"[warn] Symlink failed ({exc}); falling back to copy mode.", file=sys.stderr)
            mode = "copy"

    if mode == "copy":
        dest.mkdir(parents=True, exist_ok=True)
        for item in COPY_ITEMS:
            src = REPO_ROOT / item
            dst = dest / item
            if src.is_dir():
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            elif src.is_file():
                shutil.copy2(src, dst)

    verify_dest(dest)
    print(f"Installed '{SKILL_NAME}' ({mode}) -> {dest}")


def main() -> int:
    parser = argparse.ArgumentParser(description=f"Install {SKILL_NAME} skill.")
    parser.add_argument(
        "--target",
        choices=["antigravity-workspace", "antigravity-global", "codex", "custom"],
        default="antigravity-workspace",
        help="Install target preset (default: antigravity-workspace).",
    )
    parser.add_argument("--workspace", type=Path, help="Workspace root for antigravity-workspace.")
    parser.add_argument("--dest", type=Path, help="Explicit destination path (required when --target custom).")
    parser.add_argument("--mode", choices=["symlink", "copy"], default="copy", help="Install mode (default: copy).")
    parser.add_argument("--force", action="store_true", help="Overwrite existing installation.")
    args = parser.parse_args()

    if args.target == "custom":
        if not args.dest:
            parser.error("--dest is required when --target custom")
        dest = args.dest
    else:
        dest = default_dest(args.target, args.workspace)

    install(dest, args.mode, args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
