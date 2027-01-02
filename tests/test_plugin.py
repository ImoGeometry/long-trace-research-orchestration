"""Check the shared LTRO package and, on request, install it with each native CLI."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ID = "ltro@ltro-marketplace"
NATIVE = os.environ.get("LTRO_TEST_NATIVE_PLUGINS") == "1"


class TestPlugin(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()

    def run_command(self, *args: str | Path, cwd: Path = ROOT) -> str:
        result = subprocess.run(
            args,
            cwd=cwd,
            env={**os.environ, "CODEX_HOME": str(self.home), "CLAUDE_CONFIG_DIR": str(self.home)},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def check_runtime(self, root: Path) -> None:
        self.assertTrue(root.resolve().is_relative_to(self.home))
        self.assertTrue((root / "SKILL.md").is_file())
        self.assertTrue((root / "prompts/00-center.md").is_file())
        project = self.home / "test project"
        cli = root / "scripts/ltro.py"
        self.run_command(
            sys.executable, cli, "init", "--project", project,
            "--question", "Can this installation resume a project?",
            "--budget", "CPU only", "--holdout-splits", "confirm-1,confirm-2",
            cwd=self.home,
        )
        status = self.run_command(sys.executable, cli, "status", "--project", project, cwd=self.home)
        self.assertIn("CPU only", status)
        self.assertTrue((project / "STATE.md").is_file())
        self.assertFalse((root / ".ltro").exists())

    def test_shared_entry(self) -> None:
        def load(relative: str) -> dict:
            return json.loads((ROOT / relative).read_text(encoding="utf-8"))

        codex = load(".codex-plugin/plugin.json")
        claude = load(".claude-plugin/plugin.json")
        self.assertEqual(codex["version"], claude["version"])
        for market, manifest in [
            (load(".agents/plugins/marketplace.json"), codex),
            (load(".claude-plugin/marketplace.json"), claude),
        ]:
            entry, = market["plugins"]
            self.assertEqual(entry["name"], manifest["name"])
            self.assertEqual(f"{entry['name']}@{market['name']}", PLUGIN_ID)
            source = entry["source"]
            if manifest is codex:
                self.assertEqual(source["source"], "local")
                source = source["path"]
            self.assertEqual((ROOT / source).resolve(), ROOT)

        skill = ROOT / codex["skills"] / "ltro/SKILL.md"
        self.assertEqual(skill.resolve(), ROOT / "skills/ltro/SKILL.md")
        body = skill.read_text(encoding="utf-8")
        self.assertIn("\nname: ltro\n", body)
        for target in ("SKILL.md", "scripts/ltro.py"):
            self.assertIn(f"](../../{target})", body)
            self.assertTrue((skill.parent / "../.." / target).is_file())

    def test_standalone_skill(self) -> None:
        dest = self.home / "standalone skill"
        self.run_command(sys.executable, ROOT / "scripts/install.py", "--target", "custom", "--dest", dest)
        self.check_runtime(dest)

    @unittest.skipUnless(NATIVE, "set LTRO_TEST_NATIVE_PLUGINS=1 to exercise the Codex CLI")
    def test_codex_install(self) -> None:
        codex = shutil.which("codex")
        self.assertIsNotNone(codex)
        self.run_command(codex, "plugin", "marketplace", "add", "./")
        result = json.loads(self.run_command(codex, "plugin", "add", PLUGIN_ID, "--json"))
        self.assertEqual(result["pluginId"], PLUGIN_ID)
        root = Path(result["installedPath"])
        self.assertTrue((root / "skills/ltro/SKILL.md").is_file())
        self.check_runtime(root)

    @unittest.skipUnless(NATIVE, "set LTRO_TEST_NATIVE_PLUGINS=1 to exercise Claude Code")
    def test_claude_install(self) -> None:
        claude = shutil.which("claude")
        self.assertIsNotNone(claude)
        for name in ("plugin", "marketplace"):
            self.run_command(claude, "plugin", "validate", "--strict", f".claude-plugin/{name}.json")
        self.run_command(claude, "plugin", "marketplace", "add", "./")
        self.run_command(claude, "plugin", "install", PLUGIN_ID)
        installed = json.loads(self.run_command(claude, "plugin", "list", "--json"))
        plugin = next(item for item in installed if item["id"] == PLUGIN_ID)
        self.assertTrue(plugin["enabled"])
        root = Path(plugin["installPath"])
        self.assertTrue((root / "skills/ltro/SKILL.md").is_file())
        self.check_runtime(root)


if __name__ == "__main__":
    unittest.main()
