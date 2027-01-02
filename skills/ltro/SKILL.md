---
name: ltro
description: Run or resume multi-round AI/ML research with LTRO. Use for hypothesis exploration, theory and implementation reviews, experiment comparisons, cross-round evidence recall, or final benchmark review.
---

# Long Trace Research Orchestration

1. Resolve the plugin root two levels above the directory containing this file (`skills/ltro/`). Use that root as `<SKILL_DIR>`.
2. Read and follow the [full LTRO instructions](../../SKILL.md). Resolve their relative paths from the plugin root and load the original prompts there.
3. Run the [shared CLI](../../scripts/ltro.py) with Python 3.10 or later. Use the user's research workspace as `<PROJECT>`. Keep project state outside the plugin cache. To resume, run `python3 "<SKILL_DIR>/scripts/ltro.py" status --project "<PROJECT>"`.
