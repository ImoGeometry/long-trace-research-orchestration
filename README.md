# Long Trace Research Orchestration

An **Antigravity-first** Agent Skill (`long-trace-research-orchestration`) for hub-and-spoke long-horizon AI/ML research orchestration, built around **Hard Invariants, Breathable Prose** (*iron rails, open sky*).

Instead of marching down a rigid linear pipeline with subjective 1–10 review scores, a **Center Orchestrator** dynamically steers 8 fresh-context specialist subagents while a zero-dependency Python CLI ([`scripts/ltro.py`](scripts/ltro.py)) mechanically enforces every hard gate, re-review cap, code-mutation guard, post-hoc bug invalidation cascade, and holdout seal on disk.

## Core Design

- **Explore freely; prove strictly at claim boundaries & delivery.** Early `explore` stays fast and bold (candidate formulas and `TBD` mechanisms welcome); evidentiary rigor tightens strictly in `broaden-claim` and `final-gate`.
- **Gate T (`gate-t`) catches hard flaws and maps blind spots—never polices motivation.** Triggered only for formal theories, core innovations, or new methodologies; rejects strictly on verifiable logical/math breaks, definition–implementation degeneracy, or head-on contradictions; always produces four non-blocking diagnostics (*Blind Areas*, *Innovation Standard*, *Orthogonality to Prior Work*, *Competing Explanations & Simplification/Broadening Controls*).
- **Gate E (`gate-e`) verifies real code on real fixtures before compute is spent.** Tiered `LIGHT_E` / `FULL_E`, deterministic code + seed-stripped config fingerprinting (same-scope multi-seed reuse), incremental slices, regression-aware 2-round re-review, protected-file mutation guards, and cascading post-hoc bug revocation (`revoke-e`).
- **Gate F (`gate-f`) is zero compromise.** Immutable SHA-256-locked freeze manifest, independent recomputation of real Benchmark artifacts on disk against pre-registered Rubrics (verifying on-disk artifact existence for `PASS`/`FAIL`), sealed holdout isolation (`sealed-holdout/`), strict **Claim-to-Evidence Type Matching**, and hard biconditional enforcement in `ltro.py record-f`.
- **Concurrency-safe & schema-guided CLI.** All `ltro.py` commands synchronize on a cross-platform file lock (`.ltro/ledger.lock`) with collision-proof atomic writes, and expose `ltro.py schema <name> [--example]` for every structured JSON input (`t-diagnostics`, `t-blocking`, `e-blocking`, `f-claims`, `f-rubrics`, `f-claims-audit`).

## Install as an Antigravity Skill

Install directly into your Antigravity workspace `.agents/skills/` (or global `~/.gemini/config/skills/`, or Codex `~/.codex/skills/`):

```bash
# Workspace Antigravity skill (recommended)
python3 scripts/install.py --target antigravity-workspace --workspace /path/to/your/workspace --force

# Or global Antigravity config
python3 scripts/install.py --target antigravity-global --force

# Or Codex CLI
python3 scripts/install.py --target codex --force
```

Then activate `long-trace-research-orchestration` in Antigravity and initialize a research project:

```bash
python3 scripts/ltro.py init --project ./my-research \
  --question "Your verbatim research question" \
  --budget "24 GPU-hours" \
  --holdout-splits "confirm-1,confirm-2"
```

Verify the full deterministic state-machine test suite anytime:

```bash
python3 -m unittest discover -s tests -v
```

## Repository Layout

| Path | Description |
|---|---|
| [`SKILL.md`](SKILL.md) | Antigravity-native Skill entry point (YAML frontmatter, subagent routing table, reactive wakeup, guarded Center control loop) |
| [`scripts/ltro.py`](scripts/ltro.py) | Zero-dependency stdlib Python CLI enforcing file-locked state ledger, Task-ID lifecycle, Gate T/E/F hard rails, seed-normalized E fingerprinting, protected-file guards, cascading `revoke-e`, holdout sealing/downgrade, SHA-256 freeze integrity, `schema` introspection, and strict Gate F biconditional |
| [`scripts/install.py`](scripts/install.py) | Cross-platform installer for Antigravity workspace/global, Codex, or custom skill destinations |
| [`LICENSE`](LICENSE) | MIT License |
| [`prompts/`](prompts/) | Complete immutable suite of 9 standalone English node prompts (3,534 words total; loaded verbatim by `ltro.py`) |
| [`resources/`](resources/) | Workspace templates (`RESEARCH_BRIEF`, `STATE`, `findings`) |
| [`tests/test_ltro.py`](tests/test_ltro.py) | End-to-end & regression unittest suite covering every gate, guard, cascade, and installer path |
| [`outputs/科研编排方案.md`](outputs/科研编排方案.md) | Master orchestration specification (Chinese) |
| [`outputs/prompt-design-plan.md`](outputs/prompt-design-plan.md) | Concise prompt design blueprint (Chinese) |

## Immutable Prompt Suite (`prompts/`)

| Prompt | Node / Role | Antigravity Sandbox | Words / Budget |
|---|---|---|---:|
| [`00-center.md`](prompts/00-center.md) | **Center Orchestrator** (primary agent) | Sole `STATE.md`/`findings.md` owner | 576 / 580 |
| [`01-explore.md`](prompts/01-explore.md) | `explore` — Literature, ideas, probes, formal proposals | `EnableWriteTools: false` | 375 / 400 |
| [`02-gate-t-theory-review.md`](prompts/02-gate-t-theory-review.md) | `gate-t` — Hard-flaw gate + 4 mandatory diagnostics | `EnableWriteTools: false` | 444 / 450 |
| [`03-eng-implement.md`](prompts/03-eng-implement.md) | `eng-implement` — Minimal runnable path & fixtures | `EnableWriteTools: true` (state guarded) | 320 / 350 |
| [`04-gate-e-verify.md`](prompts/04-gate-e-verify.md) | `gate-e` — Hands-on `LIGHT_E`/`FULL_E` verification | `EnableWriteTools: true` (code & state guarded) | 426 / 450 |
| [`05-experiment.md`](prompts/05-experiment.md) | `experiment` — Approved runs, holdout sealing, analysis | `EnableWriteTools: true` (code & state guarded) | 336 / 340 |
| [`06-rebuttal.md`](prompts/06-rebuttal.md) | `rebuttal` — 3-layer attribution autopsy | `EnableWriteTools: false` | 337 / 350 |
| [`07-synthesis.md`](prompts/07-synthesis.md) | `synthesis` — Gate-free lateral synthesis (`≤ 300 w` memo) | `EnableWriteTools: false` | 252 / 280 |
| [`08-gate-f-final-review.md`](prompts/08-gate-f-final-review.md) | `gate-f` — Adversarial disk recomputation & Rubrics | `EnableWriteTools: true` (manifest/code/state guarded) | 468 / 500 |

## Shared Dispatch Header

```text
Node: <explore | gate-t | eng-implement | gate-e | experiment | rebuttal | synthesis | gate-f> | Intent: <explore | broaden-claim | final-gate> | Task-ID: <id>
Research Question: <verbatim>
Question to Answer / Scope: <specific task>
Expected Output & Gate Context: <mode/deliverable; T/E re-review: round (1/2) + prior blocking items + diff/affected slice; E: LIGHT_E/FULL_E + slice; Experiment: valid E-ACCEPT ref & scope (or re-analysis-only); F: freeze manifest + Rubrics ref + holdout status>
Evidence & Artifacts: <versions, prior verdicts/T diagnostics, counterexamples, raw paths>
```

## Contributors

- **[ImoGeometry](https://github.com/ImoGeometry)** — Research orchestration design, gate architecture, domain specifications, and direction.
- **[Gemini](https://github.com/gemini-code-assist)** — Prompt engineering, independent adversarial auditing, deterministic CLI & Antigravity skill implementation.

## Acknowledgments

Adapted selected judgment-level prompt craft from [ARIS (`wanshuiyin/Auto-claude-code-research-in-sleep`, commit `3c2cf025`)](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/tree/3c2cf025398bf4370ecad0f0ade11c5e1a62de36/skills/skills-codex) while replacing its linear pipeline, numeric 1–10 scoring, and legacy infrastructure assumptions with the gated hub-and-spoke skill architecture above.
