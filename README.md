# Gated Research Orchestrator

A hub-and-spoke long-horizon AI research orchestration design and standalone English prompt suite built on one craft principle: **Hard Invariants, Breathable Prose** (*iron rails, open sky*).

Instead of pushing a research agent down a fixed linear pipeline with subjective 1–10 review scores, a **Center Orchestrator** dynamically routes work across 8 specialized fresh-context nodes, enforces three calibrated gates (**T / E / F**), keeps exploration fast and bold, and tightens evidentiary proof strictly when **broadening claims** or entering **final Benchmark + Rubrics acceptance**.

## Core Principles

- **Explore freely; prove strictly at claim boundaries & delivery.** Early exploration welcomes intuition, candidate formulas, and `TBD` mechanisms without premature proof burdens. Evidence requirements tighten strictly for `broaden-claim` and `final-gate`.
- **Gate T (`gate-t`) catches hard flaws and maps blind spots—never polices motivation.** Triggered only for formal theories, core innovations, or new methodologies. Rejects strictly on verifiable logical/math breaks, definition–implementation degeneracy, or head-on contradictions; always delivers four non-blocking diagnostics (*Blind Areas*, *Innovation Standard*, *Orthogonality to Prior Work*, *Competing Explanations & Simplification/Broadening Controls*).
- **Gate E (`gate-e`) verifies real code on real fixtures before compute is spent.** Tiered into `LIGHT_E` (probes) and `FULL_E` (formal runs, `broaden-claim`, `final-gate`), with incremental slice checks, same-scope multi-seed reuse, pragmatic anti-nitpick limits, regression-aware 2-round re-review, and post-hoc bug revocation.
- **Gate F (`gate-f`) is zero compromise.** Independent recomputation of real Benchmark artifacts on disk against pre-registered Rubrics, sealed holdout isolation, explicit ban on probe/score proxies, and strict **Claim-to-Evidence Type Matching** (effectiveness ↔ controlled Benchmark, broadened scope ↔ new-boundary empirical checks, mechanistic attribution ↔ rival-distinguishing evidence).

## Repository Layout

| Path | Description |
|---|---|
| [`outputs/科研编排方案.md`](outputs/科研编排方案.md) | Master orchestration specification (Chinese): Center Agent, state machine, T/E/F gates, Rebuttal/Synthesis, `STATE.md`/`findings.md` protocol, ARIS reuse map, worked example |
| [`outputs/prompt-design-plan.md`](outputs/prompt-design-plan.md) | Concise prompt architecture blueprint (Chinese): shared vocabulary, ARIS adaptation boundaries, per-node writing & closing budgets |
| [`prompts/`](prompts/) | Complete suite of 9 standalone, directly injectable English node prompts (3,534 words total) |

## Prompt Suite (`prompts/`)

| Prompt | Role | Budget / Actual |
|---|---|---:|
| [`00-center.md`](prompts/00-center.md) | **Center Orchestrator** — sole `STATE.md`/`findings.md` owner, dynamic routing, T/E circuit breakers, post-hoc bug revocation, holdout sealing | 576 / 580 w |
| [`01-explore.md`](prompts/01-explore.md) | **Exploration & Method Design (`explore`)** — literature maps, single-mechanism ideas, probes, ablation plans, formal proposals | 375 / 400 w |
| [`02-gate-t-theory-review.md`](prompts/02-gate-t-theory-review.md) | **Theoretical Review (`gate-t`)** — hard-flaw gate + mandatory non-blocking diagnostics (Blind Areas, Innovation Standard, Orthogonality, Rivals) | 444 / 450 w |
| [`03-eng-implement.md`](prompts/03-eng-implement.md) | **Engineering Implementation (`eng-implement`)** — minimal runnable path, pre-embedded fixtures, no pre-gate runs, env-blocker reporting | 320 / 350 w |
| [`04-gate-e-verify.md`](prompts/04-gate-e-verify.md) | **Engineering Verification (`gate-e`)** — hands-on `LIGHT_E`/`FULL_E` fixture checks, incremental slice & regression-aware re-review | 426 / 450 w |
| [`05-experiment.md`](prompts/05-experiment.md) | **Experiment Execution & Analysis (`experiment`)** — pre-run `gate-e` check, zero hot-fixing, holdout sealing, raw numbers before commentary | 336 / 340 w |
| [`06-rebuttal.md`](prompts/06-rebuttal.md) | **Theoretical Rebuttal (`rebuttal`)** — 3-layer attribution autopsy (implementation → intervention fidelity → property-to-effect) | 337 / 350 w |
| [`07-synthesis.md`](prompts/07-synthesis.md) | **Evidence & Theory Synthesis (`synthesis`)** — gate-free lateral pattern finding, anti-patch simplification, strongest counterexample (`≤ 300 w` memo) | 252 / 280 w |
| [`08-gate-f-final-review.md`](prompts/08-gate-f-final-review.md) | **Final Acceptance Review (`gate-f`)** — adversarial disk recomputation, Rubrics table, Claim-to-Evidence type matching, sealed holdout details | 468 / 500 w |

## Shared Dispatch Contract

Center dispatches every worker or reviewer with one compact 5-line header:

```text
Node: <explore | gate-t | eng-implement | gate-e | experiment | rebuttal | synthesis | gate-f> | Intent: <explore | broaden-claim | final-gate> | Task-ID: <id>
Research Question: <verbatim>
Question to Answer / Scope: <specific task>
Expected Output & Gate Context: <mode/deliverable; T/E re-review: round (1/2) + prior blocking items + diff/affected slice; E: LIGHT_E/FULL_E + slice; Experiment: valid E-ACCEPT ref & scope (or re-analysis-only); F: freeze manifest + Rubrics ref + holdout status>
Evidence & Artifacts: <versions, prior verdicts/T diagnostics, counterexamples, raw paths>
```

## Acknowledgments

Adapted selected judgment-level prompt craft from [ARIS (`wanshuiyin/Auto-claude-code-research-in-sleep`, commit `3c2cf025`)](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/tree/3c2cf025398bf4370ecad0f0ade11c5e1a62de36/skills/skills-codex) while replacing its pipeline control flow, numeric scoring, and legacy infrastructure assumptions with the gated hub-and-spoke architecture above.
