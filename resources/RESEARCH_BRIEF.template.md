# Research Brief

## Research Question (Verbatim)
{{RESEARCH_QUESTION}}

## Benchmark & Splits
- **Primary Benchmark**: TBD (specify dataset, official evaluator, metric formula, and judgment direction)
- **Dev Splits (Exploration)**: TBD
- **Independent Holdout Splits (Final Gate Only)**: {{HOLDOUT_SPLITS}}
- **Pre-Embedded Verification Fixtures (for Gate E)**: `fixtures/` (place verified minimal samples + expected outputs here before unattended runs)

## Hard Rubrics (Final Acceptance — Gate F)

Every hard criterion must specify baseline, metric definition, pass threshold, and evidence source. `ACCEPT` requires **all** hard rows `PASS` on real frozen Benchmark runs plus strict Claim-to-Evidence type matching.

| Rubric ID | Criterion | Baseline | Metric & Direction | Pass Condition | Evidence Source |
|---|---|---|---|---|---|
| R1 | Primary performance | TBD | TBD | TBD | Frozen real Benchmark run |
| R2 | Scope / generalization | TBD | TBD | TBD | Controlled cross-split Benchmark |
| R3 | Mechanism / anti-patch (if claimed) | TBD | TBD | TBD | Rival-distinguishing control or narrowed empirical claim |

## Budget & Boundaries
- **Remaining Budget**: {{BUDGET}}
- **Non-Goals / Constraints**: TBD
- **Human Escalation Triggers**: Changing research question, changing Rubrics, adding budget, or supplying fresh uncontaminated holdout data.
