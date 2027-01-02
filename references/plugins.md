# LTRO plugins for Codex and Claude Code

Install `ltro@ltro-marketplace` once per host. Both plugins use the same [LTRO instructions](../SKILL.md), [prompts](../prompts/) and [Python CLI](../scripts/ltro.py). The CLI needs Python 3.10 or later with SQLite support. Keep each research project in its own workspace so its evidence and state survive plugin updates.

## Codex

```bash
codex plugin marketplace add ImoGeometry/long-trace-research-orchestration
codex plugin add ltro@ltro-marketplace
codex plugin list --marketplace ltro-marketplace
```

Open a new session in your research workspace and select `ltro:ltro` from the skill picker. For an existing project, try this prompt.

> $ltro:ltro Resume this project. Show the strongest result and its strongest counterexample before choosing the next experiment.

## Claude Code

```bash
claude plugin marketplace add ImoGeometry/long-trace-research-orchestration
claude plugin install ltro@ltro-marketplace
claude plugin details ltro@ltro-marketplace
```

Open a new session in your research workspace. Use the [namespaced skill command](https://code.claude.com/docs/en/plugins/components#skills) with your question, compute budget and constraints. Here is a prompt for a new project.

```text
/ltro:ltro Test whether the gain survives a matched baseline. Use CPU only for 30 minutes. Draft the research brief before running experiments.
```

## Local checkout and other hosts

To install from a checkout, run the commands above from its root, substituting `./` for `ImoGeometry/long-trace-research-orchestration` in the marketplace command. Keep the trailing slash for Claude Code. Use a clean checkout because the marketplace packages the repository root.

For hosts without plugin support, use [the standalone skill installer](../scripts/install.py). It installs `long-trace-research-orchestration`. Choose one installation method per host to avoid duplicate skill suggestions.

## Verify a release

The [plugin entry](../skills/ltro/SKILL.md) resolves the runtime two directories above `skills/ltro/`. Keep the version synchronized in [Codex](../.codex-plugin/plugin.json) and [Claude Code](../.claude-plugin/plugin.json). The [Codex marketplace](../.agents/plugins/marketplace.json) and [Claude Code marketplace](../.claude-plugin/marketplace.json) both point at `./`.

Run the following checks from a checkout using Bash. The first checks the manifests and runs the installed standalone skill. The second also requires both host CLIs on PATH. It registers each local marketplace under a temporary `CODEX_HOME` or `CLAUDE_CONFIG_DIR`, installs the plugin and runs `init` and `status` from each installed copy against a temporary project.

```bash
python3 -m unittest discover -s tests -p 'test_plugin.py' -v
LTRO_TEST_NATIVE_PLUGINS=1 python3 -m unittest discover -s tests -p 'test_plugin.py' -v
```
