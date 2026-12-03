# What a validation step catches and misses: a seeded-fault test on a stand-in config

**Scope.** Lab0's public pages describe dry runs, ATF tests and health scans before a customer approves a ServiceNow change. In the pages I read, there is no catch rate, no list of what it misses and no false-alarm rate. This note shows how I would measure those, on three checkers **I built myself**. I have no access to Lab0's product or to a real ServiceNow instance. Everything below uses a simplified stand-in configuration, and the results describe my checkers, not Lab0's.

## Method
- **Stand-in baseline:** 29 objects (5 approval rules, 8 SLAs, 6 ACLs, 5 assignment rules, 5 business rules) for IT incidents plus procurement intake from an upstream tool, with 16 plain-language requirements tracing to every object. Structural checks give it zero findings.
- **Faults:** 25 planted faults in six categories (missing, wrong value, over-permissive, dangling reference, conflict, unreachable). 10 are structural and 15 are semantic. Semantic faults leave the config internally consistent, for example a threshold moved 10x with neighbouring tiers re-aligned.
- **Cases:** 47 = 25 single-fault, 12 mixes of 2 to 4 faults (fixed seed), 10 clean controls. 12 cases (about a quarter) are held out. Nothing was tuned on them.
- **Checkers:** (1) a deterministic linter, (2) an LLM that sees only the config, (3) an LLM that sees the config and the requirements. The LLMs run through the `claude -p` CLI (model `claude-sonnet-5-5`, tools disabled, empty working directory, structured output), 3 runs per case; 282 calls, $4.62 at list price.
- **Scoring:** a fault counts as detected if a finding names one of its target objects (strict: and the right category). I also report false alarms per clean run and pass^3 (detected in all 3 runs).

## Results (object match; counts shown)

| Checker | Set | Faults detected | Semantic | Structural | In all 3 runs | False alarms per clean run |
|---|---|---|---|---|---|---|
| Rules | development | 105/138 (76.1%) | 39/72 (54.2%) | 66/66 (100%) | 35/46 (76.1%) | 0.00 (0/21 runs) |
| Rules | held-out | 33/45 (73.3%) | 12/24 (50.0%) | 21/21 (100%) | 11/15 (73.3%) | 0.00 (0/9) |
| LLM, config only | development | 91/138 (65.9%) | 45/72 (62.5%) | 46/66 (69.7%) | 28/46 (60.9%) | 0.39 (7/18) |
| LLM, config only | held-out | 33/42 (78.6%) | 18/23 (78.3%) | 15/19 (78.9%) | 9/15 (60.0%) | 0.62 (5/8) |
| LLM, config + requirements | development | 131/138 (94.9%) | 70/72 (97.2%) | 61/66 (92.4%) | 42/46 (91.3%) | 0.00 (0/19) |
| LLM, config + requirements | held-out | 44/44 (100%) | 23/23 (100%) | 21/21 (100%) | 14/15 (93.3%) | 0.00 (0/9) |

Detected counts are fault instances times valid runs. 9 of 282 LLM calls were excluded as invalid (a third CLI turn; counting them changes no headline figure, see `results/results.md` section 4b). Full breakdowns by category, severity and planted fault are in `results/results.md`.

## Three findings
1. **Requirements matter for semantic faults.** Across all 47 cases, the LLM that sees requirements detected 93/95 semantic fault runs (97.9%). The config-only LLM detected 63/95 (66.3%), and the linter 51/96 (53.1%). A first run had object names that restated values ("Respond to P1 in 15m"), and the config-only LLM scored 93/96 (96.9%) on semantic faults. After neutralising names it dropped to 63/95 (66.3%), while the requirements-aware LLM stayed at 93/95 (97.9%). A config that documents its own intent in names can make a config-only scan look much better than it is.
2. **The exact checks and the LLM miss different things.** The linter caught every structural fault (87/87) with no false alarms, but only 53.1% of semantic ones. The config-only LLM caught 61/85 (71.8%) of structural fault runs and missed absent objects: category "missing" 13/36 (36.1%). A deleted P5 SLA (F01) and a deleted fallback rule (F06) were each missed in all 3 runs. With requirements, "missing" faults were 34/36 (94.4%).
3. **False alarms and the matching rule change the picture.** The config-only LLM raised 0.46 false alarms per clean run (12 findings over 26 valid runs), and no held-out control stayed clean in all 3 runs (0/3). The other two checkers had 0 over 28 and 0 over 30 runs. Also, object-level credit overstates agreement: the requirements-aware LLM scored 94.9% / 100% on object match (development / held-out) but 76.8% / 70.5% when the category must match too.

## Recommendation
For any step that validates configuration before approval: run exact structural checks first, because they are cheap and complete on what they cover; give an LLM reviewer the requirements, not just the config; and judge it on seeded faults with held-out cases, reporting false alarms and misses by fault type, not a single accuracy figure. A "pass" from a reviewer is only as informative as its measured miss rate.

## Limits
- **Stand-in config**, not a real instance; the schema only approximates ServiceNow's.
- **Checkers I built**, with faults I designed. The linter's best-practice rules were written after the catalog existed, so its semantic scores are optimistic. Results describe these checkers, not Lab0's.
- **Small sample:** 25 distinct faults, one single-fault case each, 12 held-out cases (15 held-out fault instances). One fault is about 7 points on a held-out rate.
- **Object ids still hint at intent** (for example `sla_response_p1`); names are neutral, ids are not.
- **One model, 3 runs per case.** Repeating a case measures stability on that case, not generalisation.
- **Invalid runs** (9) are excluded from rates; category labels are a judgement call.
- Nothing here has been run against Lab0.

**Offer.** If useful, I can run the same faults and held-out cases against your validate step in a sandbox. You would supply the sandbox and its interface. I would translate the cases, keep the answer key on my side, and score it with the same rules, including false alarms and misses by fault type.
