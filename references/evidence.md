# Research evidence in LTRO 2

Keep the raw files under each run. The CLI stores structured state in `.ltro/ledger.sqlite3` and publishes two views. `findings.md` preserves the sequence of observations, including later invalidations. `STATE.md` highlights selected findings, counterexamples, open questions and Gate T diagnostics. Use the CLI for writes.

## Migrate and recover

Run these from the repository or installed plugin root. Set P to the research project. Use `migrate` only for an existing schema 3 project. Finish active v3 experiments and reviews with their original CLI first. Version 3 did not bind runs to a particular verified matrix cell or record a digest of the collected output.

```bash
P=/path/to/project
python3 scripts/ltro.py migrate --project "$P"
python3 scripts/ltro.py status --project "$P" --json
python3 scripts/ltro.py export --project "$P" --out snapshot.json
python3 scripts/ltro.py rebuild --project "$P"
```

Migration checks the old ledger and finding rows and retains the original JSON. Resolve reported discrepancies against the original evidence before retrying. Use the new CLI after migration. Records without verifiable origins remain in the history for audit. Repeat the relevant measurement if you need fresh evidence. Export writes a snapshot for inspection. If a queued task loses its sources, withdraw the unstarted plan with `mark --task <id> --status COLLECTED --discard-reason "<reason>"`. Its audit record stays in the ledger and the reserved split becomes available to a replacement plan when still fresh. Back up the project together with its artifacts when no work is active.

After an interrupted Markdown publication the next normal read retries publication of committed bytes. If an external edit conflicts, inspect it before explicitly rebuilding. Check the existing task or finding ID before retrying a write. A new append is a new ID.

## Work from an observation

The following examples assume completed development runs `mask` and `matched`, with immutable reports at the indicated paths. Substitute IDs returned by the CLI. Keep each report at a stable path.

```bash
python3 scripts/ltro.py append-finding --project "$P" --source center --target mask-v1 \
  --topic gradient --kind empirical --expectation "Does the mask change recall?" \
  --observation "Recall rose under the fixed dev threshold" --linked-run mask \
  --strength local_empirical --status SUPPORTED --evidence-path runs/mask/metrics.json --pin finding

python3 scripts/ltro.py append-finding --project "$P" --source synthesis --target norm-v1 \
  --topic gradient --kind explanation --expectation TBD --observation "Norm matching might reproduce the gain" \
  --strength clue --status SYNTHESIS_CLUE --evidence-path notes/norm-v1.md --pin unknown

python3 scripts/ltro.py append-finding --project "$P" --source center --target norm-test \
  --topic gradient --kind empirical --expectation "Norm matching reproduces the gain" \
  --observation "Norms matched but recall stayed at baseline" --linked-run mask --linked-run matched \
  --contradicts F-0002 --strength local_empirical --status SUPPORTED \
  --evidence-path runs/matched/report.json --pin counterexample

python3 scripts/ltro.py recall --project "$P" --topic gradient
python3 scripts/ltro.py trace --project "$P" --finding F-0002
python3 scripts/ltro.py focus --project "$P" --finding F-0001 --counterexample F-0003 --unknown -
```

- A record's status describes its own statement. An observed counterexample can be supported while a proposed explanation is in conflict. Append revisions to preserve original wording and conditions.
- Use repeated `--linked-run` for all necessary measurements and `--depends-on` for required prior conclusions. Revoking a source invalidates dependent runs and conclusions. Links via `--supports`, `--contradicts` or `--refines` describe the relationship only. Include both forms when both apply.
- Pin the most useful finding, strongest counterexample and key unknown by ID. Clear a slot with `-`. Search ranks topic matches and related challenges, retaining valid pins. Center judges research significance.
- Trace shows historical provenance, including availability flags. Use `status` or `recall` to get active evidence. Sealed benchmark details belong to Gate F. A partial trajectory can motivate a clue but cannot establish a completed result. A `broadened_check` requires formal `FULL_E` runs throughout its necessary evidence chain. For formal development comparisons pass `--formal` when dispatching each run under a verified `FULL_E` scope.

## Decide and re-analyze

Use existing raw measurements when they can answer the question. The following command creates one task. Its question and citations preserve the decision context before the analyst sees the results.

```bash
python3 scripts/ltro.py dispatch --project "$P" --node experiment --intent explore \
  --re-analysis-only --source-run mask --source-run matched --topic gradient \
  --cite F-0001 --cite F-0003 --decision-at-stake "Keep the mask or isolate direction" \
  --question-scope "Which samples flipped in opposite directions?"
```

Add `--theory <target-id>` to include rival explanations and controls from an earlier Gate T review. Save the new analysis as its own file and collect it with `record-run --task <task> --run-id flips --status COMPLETED --artifact runs/flips/report.json`. Link a finding to `flips` only if the analysis changes a decision. For a new intervention, dispatch a new verified experiment. See [matrix examples](matrix.md).

## Extension points

- `scripts/storage.py` owns schema versions, entity and dependency persistence, and recoverable publication. The CLI holds the project lock for a read/modify/commit cycle.
- `scripts/knowledge.py` owns validity, lineage and research context selection. Explicit citations represent decisions. Automatic context is recorded separately.
- `scripts/experiments.py` validates comparable measurements and computes descriptive contrasts. Keep task-specific telemetry in files and add analyses over those files.
- Plugin entry points delegate to the shared instructions and runtime. Changing hosts leaves the project data layout unchanged.
