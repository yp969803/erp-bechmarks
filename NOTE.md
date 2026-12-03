# Seeded-fault test of validation checkers: summary

Goal: measure what a validation step catches, what it misses and how often it raises false alarms, using mistakes planted at known places. I used a stand-in ServiceNow-style config and checkers I wrote. There is no real instance, and the results describe these checkers only.

## Method
- **Baseline:** 29 objects (5 approval rules, 8 SLAs, 6 ACLs, 5 assignment rules, 5 business rules) and 16 requirements tracing to every object. It passes all structural checks.
- **Faults:** 25 in six categories (missing, wrong value, over-permissive, dangling reference, conflict, unreachable). 10 are structural, 15 semantic.
- **Cases:** 47. 25 single-fault, 12 mixes of 2 to 4 faults, 10 clean. 12 are held out and were never tuned on.
- **Checkers:** a linter, an LLM given the config only, an LLM given the config and requirements. LLM calls use `claude -p` with Claude Sonnet 5.5 (`claude-sonnet-5-5`, effort medium, tools off, empty directory), 3 runs per case. 282 calls, $4.62.
- **Scoring:** a fault is found if a finding names one of its target objects (strict: and the right category). False alarms are counted on clean cases. pass^3 means found in all 3 runs.

## Results (object match)

| Checker | Set | Faults found | Semantic | Structural | In all 3 runs | False alarms per clean run |
|---|---|---|---|---|---|---|
| Linter | development | 105/138 (76.1%) | 39/72 (54.2%) | 66/66 (100%) | 35/46 (76.1%) | 0.00 (0/21 runs) |
| Linter | held-out | 33/45 (73.3%) | 12/24 (50.0%) | 21/21 (100%) | 11/15 (73.3%) | 0.00 (0/9) |
| LLM, config only | development | 91/138 (65.9%) | 45/72 (62.5%) | 46/66 (69.7%) | 28/46 (60.9%) | 0.39 (7/18) |
| LLM, config only | held-out | 33/42 (78.6%) | 18/23 (78.3%) | 15/19 (78.9%) | 9/15 (60.0%) | 0.62 (5/8) |
| LLM, config + requirements | development | 131/138 (94.9%) | 70/72 (97.2%) | 61/66 (92.4%) | 42/46 (91.3%) | 0.00 (0/19) |
| LLM, config + requirements | held-out | 44/44 (100%) | 23/23 (100%) | 21/21 (100%) | 14/15 (93.3%) | 0.00 (0/9) |

Counts are fault instances times valid runs. 9 of 282 LLM calls were excluded as invalid (an extra CLI turn); counting them changes no headline figure. All breakdowns are in `results/results.md`.

## Findings
1. **Requirements matter for semantic faults.** Over all 47 cases: 93/95 (97.9%) with requirements, 63/95 (66.3%) config only, 51/96 (53.1%) linter. In a first run, object names repeated the intended values and the config-only LLM scored 93/96 (96.9%) on semantic faults. With neutral names it scored 66.3%.
2. **The linter and the LLM miss different things.** The linter found every structural fault (87/87) with no false alarms but half the semantic ones. The config-only LLM found 61/85 (71.8%) of structural fault runs and missed absent objects: 13/36 (36.1%) for the "missing" category. A deleted P5 SLA and a deleted fallback rule were missed in all 3 runs. With requirements, "missing" was 34/36 (94.4%).
3. **False alarms and category matching.** The config-only LLM raised 0.46 false alarms per clean run (12 over 26 runs); the other two raised none. No held-out control stayed clean in all 3 runs (0/3). With requirements, object match was 94.9% (development) and 100% (held-out), but 76.8% and 70.5% when the category also had to match.

## Recommendation
Run exact structural checks first. Give an LLM reviewer the requirements. Judge any validator on seeded faults with held-out cases, and report misses and false alarms by fault type.

## Limits
- Stand-in config; the schema only approximates ServiceNow's.
- Checkers and faults are mine. The linter's extra rules were written after the fault catalog, so its semantic score is generous.
- Small sample: 25 distinct faults with one single-fault case each, 12 held-out cases (15 fault instances). One held-out fault is about 7 points.
- Object ids still hint at intent (for example `sla_response_p1`).
- One model, 3 runs per case. 9 invalid runs excluded.

