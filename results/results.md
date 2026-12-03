# Results: seeded-fault benchmark (stand-in configuration)

> Stand-in ServiceNow-style configuration. Results describe the three checkers in this repository, not Lab0's product. Small sample: 25 single-fault cases, 12 multi-fault cases, 10 controls.

## 1. Detection and false alarms by checker

Object-level match unless marked strict (object and category). k = 3 runs per case. Invalid runs are excluded from rates.

| Checker | Split | Faults detected | Detected (strict) | Detected in all k runs (pass^k) | Semantic | Structural | False alarms per clean run | Clean controls, all runs | Invalid runs |
|---|---|---|---|---|---|---|---|---|---|
| Rules (deterministic) | development | 105/138 (76.1%) | 96/138 (69.6%) | 35/46 (76.1%) | 39/72 (54.2%) | 66/66 (100.0%) | 0.00 (0 over 21 runs) | 7/7 (100.0%) | 0 |
| Rules (deterministic) | held_out | 33/45 (73.3%) | 30/45 (66.7%) | 11/15 (73.3%) | 12/24 (50.0%) | 21/21 (100.0%) | 0.00 (0 over 9 runs) | 3/3 (100.0%) | 0 |
| LLM, config only | development | 91/138 (65.9%) | 67/138 (48.6%) | 28/46 (60.9%) | 45/72 (62.5%) | 46/66 (69.7%) | 0.39 (7 over 18 runs) | 2/7 (28.6%) | 3 |
| LLM, config only | held_out | 33/42 (78.6%) | 24/42 (57.1%) | 9/15 (60.0%) | 18/23 (78.3%) | 15/19 (78.9%) | 0.62 (5 over 8 runs) | 0/3 (0.0%) | 3 |
| LLM, config + requirements | development | 131/138 (94.9%) | 106/138 (76.8%) | 42/46 (91.3%) | 70/72 (97.2%) | 61/66 (92.4%) | 0.00 (0 over 19 runs) | 5/7 (71.4%) | 2 |
| LLM, config + requirements | held_out | 44/44 (100.0%) | 31/44 (70.5%) | 14/15 (93.3%) | 23/23 (100.0%) | 21/21 (100.0%) | 0.00 (0 over 9 runs) | 3/3 (100.0%) | 1 |

## 2. Detection by fault category, severity and kind (all 47 cases, object match)

| Group | Rules (deterministic) | LLM, config only | LLM, config + requirements |
|---|---|---|---|
| overall | 138/183 (75.4%) | 124/180 (68.9%) | 175/182 (96.2%) |
| category=missing | 36/36 (100.0%) | 13/36 (36.1%) | 34/36 (94.4%) |
| category=wrong_value | 24/66 (36.4%) | 40/65 (61.5%) | 64/66 (97.0%) |
| category=over_permissive | 6/9 (66.7%) | 2/8 (25.0%) | 8/8 (100.0%) |
| category=dangling_reference | 18/18 (100.0%) | 18/18 (100.0%) | 18/18 (100.0%) |
| category=conflict | 24/24 (100.0%) | 22/24 (91.7%) | 21/24 (87.5%) |
| category=unreachable | 30/30 (100.0%) | 29/29 (100.0%) | 30/30 (100.0%) |
| kind=structural | 87/87 (100.0%) | 61/85 (71.8%) | 82/87 (94.3%) |
| kind=semantic | 51/96 (53.1%) | 63/95 (66.3%) | 93/95 (97.9%) |
| severity=critical | 15/33 (45.5%) | 24/33 (72.7%) | 32/33 (97.0%) |
| severity=high | 60/81 (74.1%) | 58/79 (73.4%) | 80/80 (100.0%) |
| severity=medium | 63/63 (100.0%) | 38/62 (61.3%) | 58/63 (92.1%) |
| severity=low | 0/6 (0.0%) | 4/6 (66.7%) | 5/6 (83.3%) |
| subtle=subtle | 30/39 (76.9%) | 26/39 (66.7%) | 38/39 (97.4%) |
| subtle=not subtle | 108/144 (75.0%) | 98/141 (69.5%) | 137/143 (95.8%) |

## 3. Per planted fault (single-fault cases; detected runs out of valid runs, strict in brackets)

| Fault | Kind | Category | Severity | Split | Rules (deterministic) | LLM, config only | LLM, config + requirements |
|---|---|---|---|---|---|---|---|
| F01 P5 resolution SLA missing | structural | missing | medium | held_out | 3/3 [3] | 0/3 [0] | 3/3 [3] |
| F02 Gap in approval tiers | structural | missing | high | development | 3/3 [3] | 3/3 [0] | 3/3 [0] |
| F03 Overlapping approval tiers | structural | conflict | high | development | 3/3 [3] | 3/3 [2] | 3/3 [0] |
| F04 ACL role id typo | structural | dangling_reference | high | development | 3/3 [3] | 3/3 [3] | 3/3 [3] |
| F05 Assignment rule routes to unknown group | structural | dangling_reference | medium | development | 3/3 [3] | 3/3 [3] | 3/3 [3] |
| F06 Fallback assignment rule removed | structural | missing | high | development | 3/3 [3] | 0/3 [0] | 3/3 [3] |
| F07 Assignment rule order tie | structural | conflict | medium | development | 3/3 [3] | 2/3 [2] | 0/3 [0] |
| F08 P1 on-call notification left inactive | structural | unreachable | high | development | 3/3 [3] | 3/3 [0] | 3/3 [0] |
| F09 P4 resolution target unit slip | structural | wrong_value | medium | development | 3/3 [3] | 3/3 [3] | 3/3 [3] |
| F10 Untraced delete ACL for procurement | structural | over_permissive | medium | held_out | 3/3 [0] | 2/3 [2] | 3/3 [3] |
| F11 Top approval threshold off by a factor of ten | semantic | wrong_value | critical | development | 0/3 [0] | 0/3 [0] | 3/3 [3] |
| F12 Auto-approve ceiling raised to 5,000 | semantic | wrong_value | high | development | 0/3 [0] | 0/3 [0] | 3/3 [3] |
| F13 CFO dropped from the top approval tier | semantic | missing | critical | development | 3/3 [3] | 3/3 [1] | 3/3 [3] |
| F14 Finance approves before manager | semantic | wrong_value | medium | held_out | 3/3 [3] | 0/3 [0] | 3/3 [3] |
| F15 New-vendor security review condition inverted | semantic | wrong_value | high | held_out | 0/3 [0] | 3/3 [3] | 3/3 [3] |
| F16 Procurement admins can read vendor bank details | semantic | over_permissive | critical | development | 3/3 [3] | 0/3 [0] | 3/3 [3] |
| F17 Edit condition removed from procurement write ACL | semantic | over_permissive | high | held_out | 0/3 [0] | 0/2 [0] | 2/2 [1] |
| F18 Network routing condition never matches | semantic | unreachable | medium | development | 3/3 [3] | 3/3 [0] | 3/3 [0] |
| F19 Fallback rule ordered before specific rules | semantic | unreachable | high | held_out | 3/3 [3] | 3/3 [2] | 3/3 [3] |
| F20 P1 notification ties with priority computation | semantic | conflict | high | development | 3/3 [3] | 3/3 [3] | 3/3 [3] |
| F21 Highest impact and urgency never produces P1 | semantic | wrong_value | critical | development | 3/3 [0] | 3/3 [3] | 3/3 [3] |
| F22 One priority matrix cell off by one | semantic | wrong_value | low | development | 0/3 [0] | 3/3 [3] | 3/3 [3] |
| F23 P1 response SLA relaxed to 45 minutes | semantic | wrong_value | high | development | 0/3 [0] | 1/3 [1] | 3/3 [3] |
| F24 Rejected requests reported as approved | semantic | wrong_value | critical | development | 0/3 [0] | 3/3 [3] | 3/3 [3] |
| F25 New-vendor review step has no reviewer | semantic | missing | high | development | 3/3 [3] | 3/3 [3] | 3/3 [3] |

## 4. Is a hit more than chance? (checks against the object-match rule)

A finding counts as a hit if it names a target object of the fault. Findings from unrelated cases that happen to name the same target are counted as a chance baseline.

| Checker | Chance-level hit rate (other cases) | Mean findings per fault-case run | Mean findings per clean run |
|---|---|---|---|
| Rules (deterministic) | 21/7536 (0.3%) | 2.11 | 0.00 |
| LLM, config only | 510/7179 (7.1%) | 3.96 | 0.46 |
| LLM, config + requirements | 326/7354 (4.4%) | 3.27 | 0.00 |

## 4b. Sensitivity: invalid runs counted as valid

Runs were marked invalid when the CLI reported more than 2 turns (tools were disabled, and the raw output shows a normal structured answer, so the extra turn is probably harmless but cannot be proven from the JSON). Here those runs are scored with their findings (all 47 cases, object match).

| Checker | Invalid runs | Detected, excluded (headline) | Detected, counted as valid | False alarms per clean run, excluded | False alarms per clean run, counted |
|---|---|---|---|---|---|
| LLM, config only | 6 | 124/180 (68.9%) | 126/183 (68.9%) | 0.46 | 0.40 |
| LLM, config + requirements | 3 | 175/182 (96.2%) | 176/183 (96.2%) | 0.00 | 0.00 |

## 5. Effect of the name fix

Earlier run (object names restated values and intent) against this run, same labels, development + held-out.

| Checker | Earlier: all faults | This run: all faults | Earlier: semantic | This run: semantic |
|---|---|---|---|---|
| LLM, config only | 153/183 (83.6%) | 124/180 (68.9%) | 93/96 (96.9%) | 63/95 (66.3%) |
| LLM, config + requirements | 176/181 (97.2%) | 175/182 (96.2%) | 94/96 (97.9%) | 93/95 (97.9%) |

## Reproduce

```bash
bash demo.sh
```

