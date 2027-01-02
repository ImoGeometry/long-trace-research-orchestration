# Gate E matrices and development comparisons

Use a finite matrix when several configurations share code, data, evaluation and a seed policy. A single configuration still uses `--config-file`. Dispatch each Gate E review with the exact code paths, data and evaluation references. Use `LIGHT_E` for exploration or `FULL_E` for formal checks, broader claims and holdouts. The examples assume an initialized project at `work`. Matrix, evidence and manifest paths resolve relative to the project.

## Review a finite set

Create `matrix.json` with a unique branch ID for each configuration. Each file is a complete configuration. The four files below vary the integer switches `a` and `b`. For example, `a.json` contains `{"a":1,"b":0,"seed":7,"lr":0.1}`.

```json
{"base":"base.json","a":"a.json","b":"b.json","both":"both.json"}
```

```bash
python scripts/ltro.py dispatch --project work --node gate-e --intent explore \
  --target-id ab-v1 --e-level LIGHT_E --question-scope "Check every branch on a fixture" \
  --config-matrix matrix.json --code-paths model.py --data-ref dev-v1 --eval-ref score-v1
```

The reviewer runs each branch on a small fixture and writes `checks.json` keyed by the same branch IDs. Record actual observations, including the intervention check. For example, an evidence entry might say `"a":"toy #2 activated a only, matched reference 0.42"`. Missing branches block acceptance. Use the dispatched task ID in place of the illustrative one below.

```bash
python scripts/ltro.py record-e --project work --task T-0001 --target-id ab-v1 \
  --level LIGHT_E --verdict ACCEPT --slice "switches a and b" --branch-evidence checks.json \
  --evidence "Four fixture runs" --code-paths model.py --data-ref dev-v1 --eval-ref score-v1
```

The matrix enumerates reviewed configurations. No Cartesian product is inferred. The default seed keys are `seed,random_seed,seeds`. Set `--seed-keys` during review dispatch to change this policy, including `--seed-keys ""` for exact configurations. Omit the flag on reuse to inherit the policy. Configurations that differ only in permitted seed values occupy one branch.

## Record development results

Dispatch one run per configuration and seed. Keep the exact run configuration, metrics and relevant intermediate outputs under distinct paths. Use `--manifest` for structured comparison. It is optional and available only on new development runs. Re-analysis cites the source runs separately.

```bash
python scripts/ltro.py dispatch --project work --node experiment --intent explore \
  --e-accept-id E-0001 --question-scope "Estimate the effect of a" --config-file a.json \
  --code-paths model.py --data-ref dev-v1 --eval-ref score-v1
python scripts/ltro.py record-run --project work --task T-0002 --run-id a-7 \
  --status COMPLETED --artifact runs/a-7/result.json --manifest runs/a-7/manifest.json
python scripts/ltro.py compare --project work --group ab-v1 --json
```

Example `runs/a-7/manifest.json`

```json
{
  "group": "ab-v1",
  "baseline": {"a": 0, "b": 0},
  "factors": {"a": 1, "b": 0},
  "seed": 7,
  "fixed": {"split": "dev-v1", "lr": 0.1},
  "metrics": {"recall": 0.64, "latency_ms": 12.3},
  "predictions": "runs/a-7/predictions.jsonl",
  "threshold_source": "dev-calibration-v1 at 1% FPR",
  "telemetry": ["runs/a-7/activations.json"]
}
```

- Structured comparisons use JSON configs. Factor names and the integer seed must match top-level keys in the actual configuration. Use `"seed_key":"random_seed"` for a different approved seed field. The remaining configuration is hashed as a control. List other fixed conditions explicitly.
- For prediction tasks save one JSONL object per sample with unique `sample_id`, `label` and finite continuous `score`. Include `threshold_source` with `predictions`. Omit both for tasks without predictions. Optional `telemetry` lists files useful for checking interventions or re-analyzing outcomes. Paths must identify existing project files outside `sealed-holdout/`.
- The CLI hashes the manifest and referenced files. It checks declared values and file integrity. Reviewers still need to verify execution, fixture behavior and metric computation.

## Read the comparison

Only completed, valid development runs enter the calculation. Check `limitations` for incompatible controls, missing baselines, duplicate cells or incomplete interactions. Each pair reports the raw metric difference from the baseline at the same seed. When several factors change, the pair measures the joint change. Metric direction and practical relevance depend on the question.

For exactly two factors, each complete four-cell block yields `Y11 - Y10 - Y01 + Y00` per metric, per seed, with source run IDs. Missing cells remain missing. Results are descriptive and do not establish a mechanism or significance.

For a holdout run, keep outputs sealed and omit the development manifest. Gate F checks the actual branch, the full configuration including seeds, and the recorded sealed artifact digest before freezing. A different accepted branch cannot replace the recorded run.
