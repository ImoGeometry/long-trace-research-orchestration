---
name: long-trace-research-orchestration
description: >-
  Hub-and-spoke long-horizon AI/ML research orchestration with hard deterministic gates
  (T theory review + deep diagnostics, E tiered hands-on engineering verification,
  F zero-compromise real Benchmark + Rubrics acceptance) and breathable exploration.
  Use when running multi-round autonomous research, iterative method/theory exploration,
  rigorous engineering sanity gating, empirical rebuttal, cross-round synthesis, or
  final benchmark certification in Antigravity (also compatible with Codex and Claude Code).
---

# Long Trace Research Orchestration (`ltro`)

Orchestrate long-horizon research with a **Center Agent** steering 8 fresh-context specialist nodes while deterministic Python tooling ([`scripts/ltro.py`](./scripts/ltro.py)) enforces every hard rail on disk.

> **Prompt Immutability Rule**: The 9 English node prompts live verbatim in [`prompts/`](./prompts/). **Never rewrite, paraphrase, or summarize away their contents.** Always load the exact file via [`scripts/ltro.py`](./scripts/ltro.py) or `read_file`.

---

## 1. Roles & Antigravity Subagent Mapping

You (the primary conversation agent) act as **Center** after reading [`prompts/00-center.md`](./prompts/00-center.md). All other nodes run in **fresh subagent contexts** defined via Antigravity `define_subagent` and launched via `invoke_subagent`:

| Node Token | Verbatim Prompt File | Antigravity Subagent Config | Write / Mutation Guard |
|---|---|---|---|
| `explore` | [`prompts/01-explore.md`](./prompts/01-explore.md) | `EnableWriteTools: false` | Read-only sandbox |
| `gate-t` | [`prompts/02-gate-t-theory-review.md`](./prompts/02-gate-t-theory-review.md) | `EnableWriteTools: false` | Read-only sandbox |
| `eng-implement` | [`prompts/03-eng-implement.md`](./prompts/03-eng-implement.md) | `EnableWriteTools: true` | `ltro.py` verifies `STATE.md`/`findings.md` untouched |
| `gate-e` | [`prompts/04-gate-e-verify.md`](./prompts/04-gate-e-verify.md) | `EnableWriteTools: true` (runs fixtures) | `ltro.py` verifies code/eval/`STATE.md`/`findings.md` untouched |
| `experiment` | [`prompts/05-experiment.md`](./prompts/05-experiment.md) | `EnableWriteTools: true` (runs jobs) | `ltro.py` enforces pre-run `E-ACCEPT` + zero code/state edits |
| `rebuttal` | [`prompts/06-rebuttal.md`](./prompts/06-rebuttal.md) | `EnableWriteTools: false` | Read-only sandbox |
| `synthesis` | [`prompts/07-synthesis.md`](./prompts/07-synthesis.md) | `EnableWriteTools: false` | Read-only sandbox (gate-free) |
| `gate-f` | [`prompts/08-gate-f-final-review.md`](./prompts/08-gate-f-final-review.md) | `EnableWriteTools: true` (recomputes & writes `sealed-holdout/`) | `ltro.py` enforces freeze + `FULL_E` + holdout isolation + zero code/state edits |

**Antigravity execution discipline**:
- **Fresh context per dispatch**: Always launch a fresh subagent per task or re-review round via `invoke_subagent`. Pass the verbatim prompt file (`prompts/0X-*.md`) as `SystemPrompt` on `define_subagent`, then pass `ltro.py dispatch --header-only` as `Prompt` (avoiding duplicate prompt text; omit `--header-only` when invoking a generic subagent without a custom `SystemPrompt`).
- **Heterogeneous review (recommended)**: When multiple model families are available in Antigravity, set `Model` on `gate-t`, `gate-e`, and `gate-f` to a distinct family from the executor, and pass `--reviewer-model` when recording verdicts. Default to `"inherit"` otherwise.
- **Reactive wakeup (no polling)**: Never loop or `sleep` polling a subagent or long GPU command. Launch via `invoke_subagent` (or `run_command` with `NotificationTimeoutSeconds`), stop calling tools when waiting, and resume on system notification.

*(Other harnesses: on Codex CLI map `invoke_subagent` → `spawn_agent`; on Claude Code map to `Agent`/`Task` subagents. All [`scripts/ltro.py`](./scripts/ltro.py) commands stay identical.)*

---

## 2. Center Control Loop

Resolve `<SKILL_DIR>` to the directory containing this `SKILL.md` and `<PROJECT>` to the active research workspace.

### Step 0 — Initialize or Resume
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
  Read `STATE.md` and recent `findings.md`. Handle in-flight tasks, pending T/E re-reviews (checking round count `1/2` or `2/2`), revoked scopes, and remaining budget before scheduling new work.

### Step 1 — Select Next Step
Read [`prompts/00-center.md`](./prompts/00-center.md) rules:
- Read strongest current conclusion beside its strongest counterexample.
- Name the exact decision this step could change.
- Match rigor to intent: stay fast in `explore` (no premature proof burden, `TBD` hypothesis welcome), tighten controls only in `broaden-claim`, enforce zero compromise in `final-gate`.

### Step 2 — Guarded Dispatch (`ltro.py dispatch`)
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
- Blocks `gate-f` unless a valid freeze manifest, valid `FULL_E` `ACCEPT`, `COMPLETED` Benchmark run, and uncontaminated holdout split exist.

Invoke the corresponding Antigravity subagent with the emitted packet.

### Step 3 — Collect, Verify Guards & Record
When the subagent replies:
1. Mark collection and **verify protected-file guards** (fails loudly if a worker touched `STATE.md`, `findings.md`, or code/eval files it was forbidden to edit):
   ```bash
   python3 "<SKILL_DIR>/scripts/ltro.py" mark --project "<PROJECT>" --task <Task-ID> --status PENDING_COLLECTION --deliverable "<path>"
   ```
2. Record the structured outcome using the node's deterministic command:
   - **Gate T**: `record-t` (validates blocking categories + mandatory 4 diagnostics on Round 0) or `downgrade-t` (after 2-round cap: `empirical_trial` or `archive_pivot`).
   - **Gate E**: `record-e` (records `LIGHT_E`/`FULL_E` scope fingerprint + test evidence). Beyond 2 rounds, never run buggy code—roll back, shrink scope, or switch implementation.
   - **Experiment**: `record-run` (seals `final-gate`/holdout outputs so scores never leak to Center; flags `HALTED_BUG` if broken).
   - **Confirmed post-hoc bug** (from `experiment` or `rebuttal` Layer 1): run `revoke-e` immediately—cascades `INVALIDATED` across all downstream runs, linked findings, freezes, and dependent verdicts.
   - **Belief update**: `append-finding` (strictly append-only to `findings.md` with validated vocabulary).
   - **Holdout hygiene**: If Center ever reads a sealed holdout artifact or steers from holdout feedback, run `downgrade-holdout` immediately.
3. Close the dispatch: `record-t`, `record-e`, `record-run`, and `record-f` automatically mark the task `COLLECTED` (subsequent `mark --status COLLECTED` is a safe no-op); for `explore`, `eng-implement`, `rebuttal`, and `synthesis`, close via `mark --status COLLECTED`, then return to Step 1.

### Step 4 — Final Delivery or Early Stop
- **Final Gate F sequence**:
  1. Ensure candidate, claim wording, config, seeds, splits, and Rubrics are ready, with valid `FULL_E` `ACCEPT`.
  2. Run the frozen Benchmark via `experiment` with `--holdout-split <split>` (outputs are sealed; Center receives only completion status and sealed paths).
  3. Run `ltro.py freeze-f` to lock the immutable freeze manifest.
  4. Dispatch `gate-f` → record via `ltro.py record-f` (mechanically enforces the full `ACCEPT` biconditional: preconditions + complete verified runs + all Rubrics `PASS` + Claim-to-Evidence type matching + separate sealed item-level holdout file).
  5. Only on valid `gate-f` `ACCEPT`: run `ltro.py close --mode delivered --gate-f-id <F-ID>`.
- **Early stop** (budget exhausted, missing data, no decision-changing step): run `ltro.py close --mode early_stop --reason "<reason>"`, which explicitly stamps **`NOT FINAL-GATE APPROVED`** on deliverables.

---

## 3. References & Helpers

- CLI reference & subcommand help: `python3 "<SKILL_DIR>/scripts/ltro.py" --help`
- Structured JSON input schemas & examples (reduces malformed-arg retries): `python3 "<SKILL_DIR>/scripts/ltro.py" schema list` / `schema <t-diagnostics|t-blocking|e-blocking|f-claims|f-rubrics|f-claims-audit> [--example]`
- Concurrency & integrity: all `ltro.py` commands acquire a cross-platform lock on `.ltro/ledger.lock`; `freeze-f` locks SHA-256 hashes over frozen manifests, Benchmark artifacts, Rubrics, config, code, and claims.
- Templates: [`resources/`](./resources/) (`RESEARCH_BRIEF`, `STATE`, `findings`)
- Master orchestration spec & prompt design blueprint: [`outputs/科研编排方案.md`](./outputs/科研编排方案.md), [`outputs/prompt-design-plan.md`](./outputs/prompt-design-plan.md)
- Local installation helper (Antigravity / Codex): [`scripts/install.py`](./scripts/install.py)
