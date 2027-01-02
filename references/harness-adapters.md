# Cross-Harness Adapter Guide

`long-trace-research-orchestration` is **Antigravity-first** and natively portable across **Codex CLI**, **Claude Code**, **Cursor**, **OpenCode**, and any `agentskills.io`-compatible coding agent.

Every harness shares the **exact same immutable prompts** ([`prompts/00-center.md`](../prompts/00-center.md) .. [`prompts/08-gate-f-final-review.md`](../prompts/08-gate-f-final-review.md)) and the **exact same deterministic CLI** ([`scripts/ltro.py`](../scripts/ltro.py)). Only the subagent dispatch primitive and skill installation path change.

---

## 1. Unified Harness Mapping

| Capability | Antigravity (Primary) | Codex CLI | Claude Code | Cursor / OpenCode / Generic |
|---|---|---|---|---|
| **Skill path (workspace)** | `<ws>/.agents/skills/<skill>` | `<ws>/.codex/skills/<skill>` | `<ws>/.claude/skills/<skill>` | `<ws>/.cursor/skills/<skill>` or `.agents/skills/<skill>` |
| **Skill path (global)** | `~/.gemini/config/skills/<skill>` | `~/.codex/skills/<skill>` | `~/.claude/skills/<skill>` | `~/.config/opencode/skills/<skill>` |
| **Center agent** | Primary conversation reading `prompts/00-center.md` | Primary Codex session reading `prompts/00-center.md` | Primary Claude session (`/long-trace-research-orchestration`) | Primary agent reading `prompts/00-center.md` |
| **Spawn fresh worker/gate** | `define_subagent` + `invoke_subagent` | `spawn_agent` (fresh agent per task/round) | `Agent` / `Task` tool (fresh subagent per task/round) | Harness subagent tool or fresh review session via `dispatch --out` |
| **Dispatch packet flag** | `--header-only` when `SystemPrompt` already holds `prompts/0X-*.md` | Full packet (default `ltro.py dispatch`) | Full packet (default `ltro.py dispatch`) | Full packet (default `ltro.py dispatch`) |
| **Read-only node sandbox** | `EnableWriteTools: false` | Read-only sandbox + `ltro.py` SHA-256 guard | `Explore` / `Plan` subagent (or read-only custom agent) + `ltro.py` guard | Read-only mode (if available) + `ltro.py` SHA-256 guard |
| **Cross-family reviewer** | Pass distinct `Model` on `invoke_subagent` | Pass distinct `model` / MCP reviewer on `spawn_agent` | Pass distinct `model` or external MCP reviewer (Codex/Gemini) | Route gate packet to external reviewer model/session |
| **Waiting / long runs** | Reactive wakeup (`NotificationTimeoutSeconds`, never poll) | `wait` on agent IDs / background shell logs | Background agent / shell task notification | Async wait or resumable `ltro.py status` |

*(Here `<skill>` = `long-trace-research-orchestration`.)*

---

## 2. Antigravity (Primary Harness)

1. **Install**:
   ```bash
   python3 scripts/install.py --target antigravity-workspace --workspace /path/to/workspace --force
   # or global:
   python3 scripts/install.py --target antigravity-global --force
   ```
2. **Define subagent types once per session** using verbatim prompt files as `SystemPrompt`:
   - `EnableWriteTools: false`: `ltro-explore` (`01`), `ltro-gate-t` (`02`), `ltro-rebuttal` (`06`), `ltro-synthesis` (`07`).
   - `EnableWriteTools: true`: `ltro-eng-implement` (`03`), `ltro-gate-e` (`04`), `ltro-experiment` (`05`), `ltro-gate-f` (`08`).
3. **Dispatch**:
   ```bash
   python3 "<SKILL_DIR>/scripts/ltro.py" dispatch --project "<PROJECT>" \
     --node gate-t --intent explore --target-id theory-v1 \
     --question-scope "Review theory-v1" --header-only
   ```
   Call `invoke_subagent` with `Prompt` set to the emitted `## Dispatch` block, then end the turn to wait reactively.

---

## 3. Codex CLI

1. **Install**:
   ```bash
   python3 scripts/install.py --target codex --force
   # or workspace-local:
   python3 scripts/install.py --target codex-workspace --workspace /path/to/workspace --force
   ```
2. **Dispatch full packet (verbatim prompt + 5-line header)**:
   ```bash
   python3 "<SKILL_DIR>/scripts/ltro.py" dispatch --project "<PROJECT>" \
     --node gate-e --intent explore --target-id impl-v1 --e-level LIGHT_E \
     --code-paths src/method.py --config-file configs/dev.json \
     --question-scope "Verify LIGHT_E on pre-embedded fixtures" \
     --out ".ltro/dispatch-gate-e.md"
   ```
3. **Invoke fresh subagent**:
   ```text
   spawn_agent:
     model: <distinct-reviewer-model-or-default>
     reasoning_effort: xhigh
     message: <contents of .ltro/dispatch-gate-e.md>
   ```
   - Always spawn a **fresh** agent for each gate and each re-review round (`1/2`, `2/2`)—`ltro.py dispatch` already embeds prior blocking items and diff/slice context cleanly.
   - Wait for completion, then run `ltro.py mark --status PENDING_COLLECTION` + `ltro.py record-*`.

---

## 4. Claude Code

1. **Install**:
   ```bash
   python3 scripts/install.py --target claude --force
   # or project-local:
   python3 scripts/install.py --target claude-workspace --workspace /path/to/workspace --force
   ```
2. **Activate**: Invoke `/long-trace-research-orchestration` (or ask Claude Code to run the skill). Claude reads `SKILL.md` and `prompts/00-center.md` verbatim.
3. **Dispatch fresh subagents via `Agent` / `Task` tool**:
   - Generate the full packet via `ltro.py dispatch` (omit `--header-only`).
   - For read-only nodes (`explore`, `gate-t`, `rebuttal`, `synthesis`), launch a read-only subagent (`Explore` / `Plan`, or a project `.claude/agents/ltro-*.md` definition restricted to read-only tools) with the full packet.
   - For execution nodes (`eng-implement`, `gate-e`, `experiment`, `gate-f`), launch a `general-purpose` subagent with the full packet. `ltro.py`'s protected-file SHA-256 snapshot guard automatically catches any unauthorized edits to `STATE.md`, `findings.md`, or code/eval/manifest files.
   - For **cross-family review** (`gate-t`, `gate-e`, `gate-f`), optionally forward the exact packet to an external reviewer MCP (e.g., Codex or Gemini MCP) and record `--reviewer-model`.

---

## 5. Cursor, OpenCode & Generic Harnesses

1. **Install**:
   ```bash
   python3 scripts/install.py --target cursor --workspace /path/to/workspace --force
   # or OpenCode:
   python3 scripts/install.py --target opencode --force
   # or install to all detected local harnesses at once (Antigravity + Codex + Claude):
   python3 scripts/install.py --target all-local --workspace /path/to/workspace --force
   ```
2. **Fresh-context fallback (single-agent environments)**:
   - Run `ltro.py dispatch ... --out .ltro/dispatch-<Task-ID>.md`.
   - Open a clean session/tab for the gate reviewer, paste `.ltro/dispatch-<Task-ID>.md`, collect its structured output, and return to Center to execute `ltro.py record-*`.
   - Every hard invariant (file locking via `.ltro/ledger.lock`, 2-round caps, Gate E seed-stripped fingerprinting, cascading `revoke-e`, sealed holdout isolation, SHA-256 `freeze-f`, and zero-compromise `record-f`) works identically without relying on harness-specific runtime features.

---

## 6. OS & Shell Portability

- `scripts/ltro.py` and `scripts/install.py` require only **Python 3.10+ stdlib** (zero pip dependencies).
- File locking on `.ltro/ledger.lock` uses `fcntl.flock` on Linux/WSL/macOS and `msvcrt.locking` on native Windows Python (including MSYS2 UCRT64 / PowerShell).
