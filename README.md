# Long Trace Research Orchestration

**LTRO 2.0** helps an agent resume a research question across sessions. Center chooses the next experiment, keeps observations separate from explanations and brings conflicting evidence back into view. Eight specialist roles share one Python 3.10+ runtime with SQLite and no third-party dependencies.

[Install the Codex or Claude Code plugin](references/plugins.md) · [Keep using a standalone skill](#quick-install-multi-harness) · [Work with evidence and migrate a v3 ledger](references/evidence.md) · [Run a diagnostic matrix](references/matrix.md)

```bash
# Codex CLI
codex plugin marketplace add ImoGeometry/long-trace-research-orchestration
codex plugin add ltro@ltro-marketplace

# Claude Code
claude plugin marketplace add ImoGeometry/long-trace-research-orchestration
claude plugin install ltro@ltro-marketplace
```

### What survives a failed explanation?

Suppose a gradient mask improves recall, but matching gradient norms fails to reproduce the gain. Keep the observed gain, link the counterexample to the norm hypothesis, then use `recall --topic gradient` to recover both after a restart. `trace --finding F-0003` shows which runs and decisions used that evidence. If a source experiment later proves invalid, dependent analyses leave the active context. Independent observations remain available.

For diagnostics, one engineering review can cover a finite set of verified configurations. `compare --group` computes paired differences and interactions across complete cells. The researcher or Center decides which result warrants a follow-up.

## Architecture Overview

```mermaid
flowchart TD
    Start(["RESEARCH_BRIEF.md + Pre-embedded Fixtures + Holdout Splits"]) --> Center
    Center["Center Orchestrator (prompts/00-center.md | STATE.md + findings.md + ledger.lock)"]

    subgraph OpenZone ["Open Exploration (Fast, Breathable, TBD Mechanism OK)"]
        Explore["explore: Literature, Formulas, Probes, Plans"]
        Synthesis["synthesis: Gate-Free Lateral Clues"]
        Rebuttal["rebuttal: 3-Layer Attribution Autopsy"]
    end

    subgraph SanityGates ["Calibrated Gates (Hard Rails, <= 2-Round Cap)"]
        GateT["Gate T (gate-t): Hard Flaws Only + 4 Mandatory Diagnostics"]
        DowngradeT["Downgrade to Empirical Trial or Archive and Pivot"]
        EngImpl["eng-implement: Minimal Runnable Path"]
        GateE["Gate E (gate-e): LIGHT_E or FULL_E Hands-On Fixtures"]
        RollbackE["Roll Back, Shrink Scope, or Switch Implementation"]
        Experiment["experiment: Seed-Reuse E Check + Zero Hot-Fixing"]
        RevokeE["revoke-e: Cascade INVALIDATED Across Runs, Findings, Freezes"]
    end

    subgraph FinalZone ["Zero-Compromise Delivery (No Downgrade, No Bypass)"]
        Sealed["sealed-holdout/: Holdout Outputs Sealed from Center"]
        FreezeF["freeze-f: SHA-256 Lock Manifest, Code, Config, Rubrics, Claims"]
        GateF["Gate F (gate-f): Disk Recomputation + Rubrics + Claim-Evidence Match"]
        Deliver(["DELIVERED: Gate F ACCEPT"])
        EarlyStop(["STOPPED_UNVERIFIED: Not Final-Gate Approved"])
    end

    Center -->|"explore / broaden-claim"| Explore
    Explore -->|"return artifact"| Center
    Center -->|"cross-round pattern"| Synthesis
    Synthesis -->|"SYNTHESIS_CLUE (no gate)"| Center
    Center -->|"conflict / broaden"| Rebuttal
    Rebuttal -->|"Layer 1 confirmed bug"| RevokeE
    Rebuttal -->|"verdicts + probe"| Center

    Explore -->|"formal theory / innovation / methodology"| GateT
    GateT -->|"REJECT (<= 2 rounds)"| GateT
    GateT -->|"cap reached"| DowngradeT
    DowngradeT --> Center
    GateT -->|"ACCEPT + 4 diagnostics"| Center

    Center -->|"new code / edit"| EngImpl
    EngImpl --> GateE
    GateE -->|"REJECT (<= 2 rounds, regression check)"| EngImpl
    GateE -->|"cap reached (never run buggy code)"| RollbackE
    RollbackE --> Center
    GateE -->|"ACCEPT (E-XXXX fingerprint)"| Experiment

    Center -->|"same-scope seed reuse or re-analysis-only"| Experiment
    Experiment -->|"dev results"| Center
    Experiment -->|"post-hoc bug found"| RevokeE
    RevokeE --> Center

    Experiment -->|"final-gate run (FULL_E + FRESH split)"| Sealed
    Sealed --> FreezeF
    FreezeF --> GateF
    GateF -->|"REJECT (narrow claims or downgrade split)"| Center
    GateF -->|"ACCEPT (all Rubrics PASS + Claims Matched)"| Deliver
    Center -->|"budget / data / no decision-change"| EarlyStop
```

## Cross-Harness Portability

```mermaid
flowchart LR
    AGY["Antigravity (define_subagent / invoke_subagent)"] --> Core
    Codex["Codex CLI (spawn_agent / wait)"] --> Core
    Claude["Claude Code (Agent / Task / MCP)"] --> Core
    Other["Cursor / OpenCode / Generic"] --> Core

    subgraph Core ["Shared Immutable Core"]
        Skill["SKILL.md + references/harness-adapters.md"]
        Prompts["prompts/00..08 (Verbatim, Untouched)"]
        CLI["scripts/ltro.py (File Lock + Gate Guards + SHA-256 Freeze)"]
    end

    Core --> Disk["SQLite ledger → STATE.md and findings.md, gates/, sealed-holdout/"]
```

See [`references/harness-adapters.md`](references/harness-adapters.md) for full harness-specific subagent wiring (Antigravity, Codex CLI, Claude Code, Cursor, OpenCode, and single-agent fallback).

## Core Design

- **Explore freely; prove strictly at claim boundaries & delivery.** Early `explore` stays fast and bold (candidate formulas and `TBD` mechanisms welcome); evidentiary rigor tightens strictly in `broaden-claim` and `final-gate`.
- **Gate T (`gate-t`) catches hard flaws and maps blind spots—never polices motivation.** Triggered only for formal theories, core innovations, or new methodologies; rejects strictly on verifiable logical/math breaks, definition–implementation degeneracy, or head-on contradictions; always produces four non-blocking diagnostics (*Blind Areas*, *Innovation Standard*, *Orthogonality to Prior Work*, *Competing Explanations & Simplification/Broadening Controls*).
- **Gate E (`gate-e`) verifies real code on real fixtures before compute is spent.** Tiered `LIGHT_E` / `FULL_E`, deterministic code + seed-stripped config fingerprinting (same-scope multi-seed reuse), incremental slices, regression-aware 2-round re-review, protected-file mutation guards, and cascading post-hoc bug revocation (`revoke-e`).
- **Gate F (`gate-f`) is zero compromise.** Immutable SHA-256-locked freeze manifest, independent recomputation of real Benchmark artifacts on disk against pre-registered Rubrics (verifying on-disk artifact existence for `PASS`/`FAIL`), sealed holdout isolation (`sealed-holdout/`), strict **Claim-to-Evidence Type Matching**, and hard biconditional enforcement in `ltro.py record-f`.
- **Recoverable project state.** Project operations use a cross-platform lock and SQLite transactions. Markdown views can be rebuilt from committed records. Use `ltro.py schema <name> [--example]` for every structured JSON input (`t-diagnostics`, `t-blocking`, `e-blocking`, `f-claims`, `f-rubrics`, `f-claims-audit`).

## Quick Install (Multi-Harness)

For Antigravity, Cursor, OpenCode or standalone skill users, run the installer from this checkout. Pick the command for your host. The optional `--force` flag replaces an existing installation.

```bash
# Antigravity (workspace or global)
python3 scripts/install.py --target antigravity-workspace --workspace /path/to/workspace --force
python3 scripts/install.py --target antigravity-global --force

# Codex CLI (global or workspace)
python3 scripts/install.py --target codex --force
python3 scripts/install.py --target codex-workspace --workspace /path/to/workspace --force

# Claude Code (global or workspace)
python3 scripts/install.py --target claude --force
python3 scripts/install.py --target claude-workspace --workspace /path/to/workspace --force

# Cursor / OpenCode / install to all detected local harnesses at once
python3 scripts/install.py --target cursor --workspace /path/to/workspace --force
python3 scripts/install.py --target opencode --force
python3 scripts/install.py --target all-local --workspace /path/to/workspace --force
```

Initialize a research project and verify the full test suite:

```bash
python3 scripts/ltro.py init --project ./my-research \
  --question "Your verbatim research question" \
  --budget "24 GPU-hours" \
  --holdout-splits "confirm-1,confirm-2"

python3 scripts/ltro.py schema list
python3 -m unittest discover -s tests -v
```

## Repository Layout

| Path | Description |
|---|---|
| [`SKILL.md`](SKILL.md) | Cross-harness Skill entry point (Antigravity-first + Codex/Claude/Cursor/OpenCode mapping, Mermaid loop, guarded Center workflow) |
| [`references/harness-adapters.md`](references/harness-adapters.md) | Concrete subagent invocation & fresh-context recipes for Antigravity, Codex CLI, Claude Code, Cursor, and OpenCode |
| [`scripts/ltro.py`](scripts/ltro.py) | Zero-dependency stdlib Python CLI enforcing file-locked state ledger, Task-ID lifecycle, Gate T/E/F hard rails, seed-normalized E fingerprinting, protected-file guards, cascading `revoke-e`, holdout sealing/downgrade, SHA-256 freeze integrity, `schema` introspection, and strict Gate F biconditional |
| [`scripts/storage.py`](scripts/storage.py) | SQLite transactions, migration, evidence edges and recoverable views |
| [`scripts/knowledge.py`](scripts/knowledge.py) | Evidence validity, retrieval, dependency tracing and invalidation |
| [`scripts/experiments.py`](scripts/experiments.py) | Experiment manifests, matched comparisons and interactions |
| [`scripts/install.py`](scripts/install.py) | Multi-harness installer (`antigravity`, `codex`, `claude`, `cursor`, `opencode`, `all-local`, `custom`) |
| [`prompts/`](prompts/) | Complete immutable suite of 9 standalone English node prompts (3,509 words total; loaded verbatim by `ltro.py`) |
| [`resources/`](resources/) | Workspace templates (`RESEARCH_BRIEF`, `STATE`, `findings`) |
| [`tests/test_ltro.py`](tests/test_ltro.py) | End-to-end, concurrency, freeze-integrity, and multi-harness installer test suite |
| [`outputs/科研编排方案.md`](outputs/科研编排方案.md) | Master orchestration specification (Chinese) |
| [`outputs/prompt-design-plan.md`](outputs/prompt-design-plan.md) | Concise prompt design blueprint (Chinese) |
| [`LICENSE`](LICENSE) | MIT License |

## Immutable Prompt Suite (`prompts/`)

| Prompt | Node / Role | Sandbox / Guard | Words / Budget |
|---|---|---|---:|
| [`00-center.md`](prompts/00-center.md) | **Center Orchestrator** (primary agent) | Sole `STATE.md`/`findings.md` owner | 578 / 580 |
| [`01-explore.md`](prompts/01-explore.md) | `explore` — Literature, ideas, probes, formal proposals | Read-only | 387 / 400 |
| [`02-gate-t-theory-review.md`](prompts/02-gate-t-theory-review.md) | `gate-t` — Hard-flaw gate + 4 mandatory diagnostics | Read-only | 444 / 450 |
| [`03-eng-implement.md`](prompts/03-eng-implement.md) | `eng-implement` — Minimal runnable path & fixtures | Workspace write (state guarded) | 330 / 350 |
| [`04-gate-e-verify.md`](prompts/04-gate-e-verify.md) | `gate-e` — Hands-on `LIGHT_E`/`FULL_E` verification | Fixture exec (code & state guarded) | 438 / 450 |
| [`05-experiment.md`](prompts/05-experiment.md) | `experiment` — Approved runs, holdout sealing, analysis | Job exec (code & state guarded) | 259 / 340 |
| [`06-rebuttal.md`](prompts/06-rebuttal.md) | `rebuttal` — 3-layer attribution autopsy | Read-only | 342 / 350 |
| [`07-synthesis.md`](prompts/07-synthesis.md) | `synthesis` — Gate-free lateral synthesis (`≤ 300 w` memo) | Read-only | 263 / 280 |
| [`08-gate-f-final-review.md`](prompts/08-gate-f-final-review.md) | `gate-f` — Adversarial disk recomputation & Rubrics | Disk audit (manifest/code/state guarded) | 468 / 500 |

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
- **[Gemini](https://github.com/gemini-code-assist)** — Prompt engineering, independent adversarial auditing, deterministic CLI & multi-harness skill implementation.

## Acknowledgments

Adapted selected judgment-level prompt craft from [ARIS (`wanshuiyin/Auto-claude-code-research-in-sleep`, commit `3c2cf025`)](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/tree/3c2cf025398bf4370ecad0f0ade11c5e1a62de36/skills/skills-codex) while replacing its linear pipeline, numeric 1–10 scoring, and legacy infrastructure assumptions with the gated hub-and-spoke skill architecture above.
