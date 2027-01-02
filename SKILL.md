---
name: long-trace-research-orchestration
description: >-
  Cross-harness hub-and-spoke long-horizon AI/ML research orchestration with hard
  deterministic gates (T theory review + deep diagnostics, E tiered hands-on engineering
  verification, F zero-compromise real Benchmark + Rubrics acceptance) and breathable
  exploration. Antigravity-first and natively compatible with Codex CLI, Claude Code,
  Cursor, and OpenCode. Use when running multi-round autonomous research, iterative
  method/theory exploration, rigorous engineering sanity gating, empirical rebuttal,
  cross-round synthesis, or final benchmark certification.
---

# Long Trace Research Orchestration (`ltro`)

Orchestrate long-horizon research with a **Center Agent** steering 8 fresh-context specialist nodes while deterministic Python tooling ([`scripts/ltro.py`](./scripts/ltro.py)) enforces every hard rail on disk.

> **Prompt Immutability Rule**: The 9 English node prompts live verbatim in [`prompts/`](./prompts/). **Never rewrite, paraphrase, or summarize away their contents.** Always load the exact file via [`scripts/ltro.py`](./scripts/ltro.py) or `read_file`.

---

## 1. Roles & Cross-Harness Subagent Mapping

You (the primary conversation agent) act as **Center** after reading [`prompts/00-center.md`](./prompts/00-center.md). All other nodes run in **fresh subagent contexts** mapped cleanly to your active harness (full harness recipes in [`references/harness-adapters.md`](./references/harness-adapters.md)):

| Node Token | Verbatim Prompt File | Antigravity (Primary) | Codex CLI | Claude Code | Mechanical Guard (`ltro.py`) |
|---|---|---|---|---|---|
| `explore` | [`prompts/01-explore.md`](./prompts/01-explore.md) | `EnableWriteTools: false` | `spawn_agent` (read-only) | `Explore` / `Plan` subagent | Read-only + SHA-256 snapshot |
| `gate-t` | [`prompts/02-gate-t-theory-review.md`](./prompts/02-gate-t-theory-review.md) | `EnableWriteTools: false` | `spawn_agent` (`xhigh`) | Read-only / external MCP | Read-only + blocking-category & 4-diag check |
| `eng-implement` | [`prompts/03-eng-implement.md`](./prompts/03-eng-implement.md) | `EnableWriteTools: true` | `spawn_agent` (workspace write) | `general-purpose` subagent | `STATE.md`/`findings.md`/`RESEARCH_BRIEF.md` untouched |
| `gate-e` | [`prompts/04-gate-e-verify.md`](./prompts/04-gate-e-verify.md) | `EnableWriteTools: true` (runs fixtures) | `spawn_agent` (`xhigh`, runs fixtures) | `general-purpose` / MCP | Code/eval/config/state untouched + fixture verification |
| `experiment` | [`prompts/05-experiment.md`](./prompts/05-experiment.md) | `EnableWriteTools: true` (runs jobs) | `spawn_agent` (runs jobs) | `general-purpose` subagent | Pre-run `E-ACCEPT` check + zero code/state edits + holdout seal |
| `rebuttal` | [`prompts/06-rebuttal.md`](./prompts/06-rebuttal.md) | `EnableWriteTools: false` | `spawn_agent` (read-only) | `Explore` / `Plan` subagent | Read-only + SHA-256 snapshot |
| `synthesis` | [`prompts/07-synthesis.md`](./prompts/07-synthesis.md) | `EnableWriteTools: false` | `spawn_agent` (read-only) | `Explore` / `Plan` subagent | Read-only (gate-free) |
| `gate-f` | [`prompts/08-gate-f-final-review.md`](./prompts/08-gate-f-final-review.md) | `EnableWriteTools: true` (recomputes & seals) | `spawn_agent` (`xhigh`, recomputes & seals) | `general-purpose` / MCP | Freeze SHA-256 + `FULL_E` + holdout isolation + zero code/state edits |

**Execution discipline across harnesses**:
- **Fresh context per dispatch**: Always launch a fresh subagent per task or re-review round (`1/2`, `2/2`).
  - **Antigravity**: Pass verbatim `prompts/0X-*.md` as `SystemPrompt` on `define_subagent`, then pass `ltro.py dispatch --header-only` as `Prompt` on `invoke_subagent` (no duplicated prompt text). Wait reactively—never poll.
  - **Codex CLI / Claude Code / Cursor / OpenCode**: Run `ltro.py dispatch` (without `--header-only`) and pass the full verbatim packet to `spawn_agent` / `Agent` (`Task`) / fresh review session.
- **Heterogeneous review (recommended)**: When multiple model families are available, route `gate-t`, `gate-e`, and `gate-f` to a distinct model family from the executor and pass `--reviewer-model` when recording verdicts.

---

## 2. Center Control Loop

```mermaid
flowchart LR
    S0["0. init or status (Resume-First)"] --> S1["1. Center Picks Next Step (Strongest Finding vs Counterexample)"]
    S1 --> S2["2. ltro.py dispatch (Hard Gate Check + SHA-256 Snapshots)"]
    S2 --> S3["3. Fresh Subagent (Antigravity / Codex / Claude)"]
    S3 --> S4["4. mark + record-* (Guard Audit + State Sync)"]
    S4 -->|"Continue"| S1
    S4 -->|"Gate F ACCEPT or Early Stop"| S5["5. ltro.py close"]
```

Resolve `<SKILL_DIR>` to the directory containing this `SKILL.md` and `<PROJECT>` to the active research workspace.

### Step 0 — Initialize or Resume

Use Python 3.10+ with SQLite. For older projects containing only `.ltro/ledger.json`, run `ltro.py migrate --project "<PROJECT>"` once before resume. See [evidence and recovery](references/evidence.md).
- **New research project**:
  ```bash
  python3 "<SKILL_DIR>/scripts/ltro.py" init --project "<PROJECT>" \
    --question "<verbatim research question>" \
    --budget "<time & compute budget>" \
    --holdout-splits "confirm-1,confirm-2"
  ```
  Have the user confirm `RESEARCH_BRIEF.md` (Rubrics, Benchmark, Dev/Holdout splits, and pre-embedded `fixtures/`).
- **Resuming an existing project**:
  ```bash
  python3 "<SKILL_DIR>/scripts/ltro.py" status --project "<PROJECT>"
  ```
  Read the active context and `STATE.md`. Use `recall --topic` for older evidence and `trace --finding` to check provenance. Handle in-flight tasks, pending T/E re-reviews (checking round count `1/2` or `2/2`), revoked scopes, and remaining budget before scheduling new work.

### Step 1 — Select Next Step
Follow [`prompts/00-center.md`](./prompts/00-center.md):
- Read strongest current conclusion beside its strongest counterexample.
- Name the exact decision this step could change.
- Match rigor to intent: stay fast in `explore` (no premature proof burden, `TBD` hypothesis welcome), tighten controls only in `broaden-claim`, enforce zero compromise in `final-gate`.

### Step 2 — Guarded Dispatch (`ltro.py dispatch`)
Record the decision with `--decision-at-stake`. Use `--topic` for automatic recall, `--cite F-…` for each decisive finding and `--theory <target>` for a Gate T rival control. Keep the original expectation or open question in `--question-scope`. For pure re-analysis supply `--re-analysis-only` and one `--source-run` per development input.

For Gate E supply `--code-paths`, `--data-ref`, `--eval-ref` and the exact config or [configuration matrix](references/matrix.md). Test every branch and return branch evidence. Preserve the seed policy. Each new run binds one accepted configuration, including its actual seeds.

Generate the exact fresh-context dispatch packet and atomically lock state (`PLANNED` → `IN_PROGRESS`) + protected-file SHA-256 snapshots:

```bash
python3 "<SKILL_DIR>/scripts/ltro.py" dispatch --project "<PROJECT>" \
  --node <explore|gate-t|eng-implement|gate-e|experiment|rebuttal|synthesis|gate-f> \
  --intent <explore|broaden-claim|final-gate> \
  --question-scope "<specific task>" \
  --evidence "<versions, prior verdicts/T diagnostics, counterexamples, raw paths>" \
  [node-specific gate flags...]
```

The CLI **mechanically blocks** illegal transitions before any subagent launches:
- Blocks `experiment` (unless `--re-analysis-only`) if no valid `gate-e` `ACCEPT` covers the required level and exact code/config(seed-stripped)/data/eval fingerprint (same-scope seed-only changes reuse `ACCEPT` automatically).
- Blocks `gate-t` / `gate-e` re-reviews beyond **2 rounds** and auto-injects `round (1/2) + prior blocking items + diff/affected slice` into the 5-line header.
- Blocks `gate-f` unless a valid SHA-256-verified freeze manifest, valid `FULL_E` `ACCEPT`, `COMPLETED` holdout Benchmark run, and uncontaminated holdout split exist.

Invoke the corresponding fresh subagent for your harness with the emitted packet.

### Step 3 — Collect, Verify Guards & Record
When the subagent replies:
1. Mark collection and **verify protected-file guards** (fails loudly if a worker touched `STATE.md`, `findings.md`, or code/eval/manifest files it was forbidden to edit):
   ```bash
   python3 "<SKILL_DIR>/scripts/ltro.py" mark --project "<PROJECT>" --task <Task-ID> --status PENDING_COLLECTION --deliverable "<path>"
   ```
2. Record the structured outcome using the node's deterministic command:
   - **Gate T**: `record-t` (validates blocking categories + mandatory 4 diagnostics on Round 0) or `downgrade-t` (after rejection/2-round cap: `empirical_trial` or `archive_pivot`).
   - **Gate E**: `record-e` (records `LIGHT_E`/`FULL_E` scope fingerprint + test evidence). Beyond 2 rounds, never run buggy code—roll back, shrink scope, or switch implementation.
   - **Experiment**: Use `record-run --artifact <file>` on completed development runs. For paired comparisons include `--manifest <file>` and inspect `compare --group <name>`. Keep prediction rows and relevant telemetry. For a partial trajectory use `EARLY_STOPPED` with an artifact and `--stop-reason`. On holdouts use `record-run --sealed-output <file>` (seals `final-gate`/holdout outputs so scores never leak to Center; flags `HALTED_BUG` if broken).
   - **Confirmed post-hoc bug** (from `experiment` or `rebuttal` Layer 1): run `revoke-e` immediately—cascades `INVALIDATED` across all downstream runs, linked findings, freezes, and dependent verdicts.
   - **Belief update**: Append decision-relevant observations with `append-finding`. Link every necessary run or finding. Use `--contradicts` for a counterexample and `--depends-on` for a necessary premise. Pin changed priorities with `--pin` or `focus`. The CLI regenerates Markdown from SQLite.
   - **Holdout hygiene**: If Center ever reads a sealed holdout artifact or steers from holdout feedback, run `downgrade-holdout` immediately.
3. Close the dispatch: `record-t`, `record-e`, `record-run`, and `record-f` automatically mark the task `COLLECTED` (subsequent `mark --status COLLECTED` is a safe no-op); for `explore`, `eng-implement`, `rebuttal`, and `synthesis`, close via `mark --status COLLECTED`, then return to Step 1.

### Step 4 — Final Delivery or Early Stop
- **Final Gate F sequence**:
  1. Ensure candidate, claim wording, config, seeds, splits, and Rubrics are ready, with valid `FULL_E` `ACCEPT`.
  2. Run the frozen Benchmark via `experiment` with `--holdout-split <split>` (outputs are sealed; Center receives only completion status and sealed paths).
  3. Run `ltro.py freeze-f` to lock the immutable SHA-256 freeze manifest.
  4. Dispatch `gate-f` → record via `ltro.py record-f` (mechanically enforces the full `ACCEPT` biconditional: preconditions + SHA-256 integrity + complete verified runs + all Rubrics `PASS` with existing artifacts + Claim-to-Evidence type matching + separate sealed item-level holdout file).
  5. Only on valid `gate-f` `ACCEPT`: run `ltro.py close --mode delivered --gate-f-id <GF-ID>`.
- **Early stop** (budget exhausted, missing data, no decision-changing step): run `ltro.py close --mode early_stop --reason "<reason>"`, which explicitly stamps **`NOT FINAL-GATE APPROVED`** on deliverables.

---

## 3. References & Helpers

- [Evidence, decisions and migration](references/evidence.md) · [Diagnostic matrices](references/matrix.md) · [Native plugins](references/plugins.md)

- Cross-harness adapter recipes (Antigravity, Codex CLI, Claude Code, Cursor, OpenCode): [`references/harness-adapters.md`](./references/harness-adapters.md)
- CLI reference & subcommand help: `python3 "<SKILL_DIR>/scripts/ltro.py" --help`
- Structured JSON input schemas & examples: `python3 "<SKILL_DIR>/scripts/ltro.py" schema list` / `schema <t-diagnostics|t-blocking|e-blocking|f-claims|f-rubrics|f-claims-audit> [--example]`
- Concurrency & integrity: all `ltro.py` commands acquire a cross-platform lock on `.ltro/ledger.lock`; `freeze-f` locks SHA-256 hashes over frozen manifests, Benchmark artifacts, Rubrics, verified config, code, candidate, and claims.
- Templates: [`resources/`](./resources/) (`RESEARCH_BRIEF`, `STATE`, `findings`)
- Master orchestration spec & prompt design blueprint: [`outputs/科研编排方案.md`](./outputs/科研编排方案.md), [`outputs/prompt-design-plan.md`](./outputs/prompt-design-plan.md)
- Multi-harness installation helper: [`scripts/install.py`](./scripts/install.py)
