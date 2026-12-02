# Seeded-fault benchmark for validation checkers

Measures how well *checkers I build myself* catch planted configuration mistakes, and how many false alarms they raise.

**Important:** everything uses a simplified stand-in configuration (ServiceNow-style incident management plus procurement intake). It is not a real ServiceNow export, and nothing here tests Lab0's product. Results describe the checkers in this repo only.

## Status

| Step | State |
|---|---|
| 1. Baseline + integrity checks + tests | Done, tests pass |
| 2. Fault catalog | Done, tests pass |
| 3. Injector and ground truth | Done, tests pass |
| 4. Checkers | `rules.py` done; LLM checkers written; pilot run (16 calls, 8 dev cases, k=1); full run NOT done |
| 5. Scorer | Done, tests pass |
| 6. Results and NOTE.md | Not started |

## Commands (current)

```bash
python3 integrity.py                         # baseline must print {"findings": []}
python3 generate.py                          # regenerate cases/ (seed 42; deterministic)
python3 run_checkers.py --checker rules --split all --k 3   # writes results/findings/rules/
python3 run_checkers.py --checker llm_config_only --cases $(cat results/pilot_cases.txt) --k 1   # pilot; also llm_with_requirements
python3 score.py --checker rules --split development        # held_out is scored separately: --split held_out
python3 -m unittest discover -s tests -v     # all tests
```

Requires Python 3 and PyYAML. The LLM checkers (later steps) additionally need the `claude` CLI, logged in.

## Layout

- `baseline/config.yaml` - 29 objects: 5 approval rules, 8 SLAs, 6 ACLs, 5 assignment rules, 5 business rules, plus roles, groups, 2 tables
- `baseline/requirements.yaml` - 16 requirements, each listing the object ids that implement it
- `integrity.py` - 14 structural checks (see `CHECK_NAMES`)
- `faults/catalog.yaml` - 25 faults (10 structural, 15 semantic); `patching.py` - the patch language
- `generate.py` - injector: writes `cases/case_XX.yaml` (47 cases: 25 single, 12 multi, 10 controls), `cases/ground_truth.json` (answer key), `cases/split.json`
- `checkers/rules.py` - deterministic linter (integrity.py + 7 best-practice rules); `run_checkers.py` - runs a checker k times per case; `score.py` - scorer
- `checkers/llm_config_only.py`, `checkers/llm_with_requirements.py`, `checkers/_llm.py` - LLM reviewers calling `claude -p` (model claude-sonnet-5-5, effort medium, tools disabled, empty temp dir, JSON schema output; invalid if >2 turns, errors, denials or other model)
- `tests/test_llm_checkers.py` - validity rules, isolation, no label leakage in prompts (no real calls)
- `tests/test_score.py` - known findings give known scores; rules.py behaviour
- `tests/test_generate.py` - fault present, nothing else changed, split, no label leakage into case files
- `tests/test_catalog.py` - faults apply; structural ones are flagged by integrity.py, semantic ones are not
- `tests/test_integrity.py` - baseline is clean; each check fires when its fault is planted

## Design decisions to know about

- Business-rule order ties are not checked in `integrity.py`; the "duplicate order" check covers assignment rules only. Ties between business rules are reserved as a semantic fault (step 2).
- For faults involving a pair of objects (tier gap/overlap, SLA ordering, duplicate order), a finding is emitted for each object in the pair.
- A check for a missing object reports the id the object would have had.
- Amount tiers are half-open `[min, max)`.
- Case files contain only the configuration. All cases share `baseline/requirements.yaml` (no catalog fault edits requirements). Object lists are sorted by id in every case so list position gives no hint.
- Clean controls are not all identical: one is a baseline copy, the rest change only object names, scale rule order numbers uniformly, and sometimes add an unused role and group. Each is verified to be semantically equivalent and to give zero integrity findings.
- Multi-fault mixes only combine faults whose target and touched objects do not overlap. Case numbers are shuffled, so the number does not reveal the type.
- Split (seed 42): 12 of 47 cases held out (6 single, 3 multi, 3 control), chosen by stratum. Do not tune prompts or rules on them.
- `rules.py` best-practice rules were written after the fault catalog existed, so it is not a blind linter; treat its semantic-fault detection as optimistic. Held-out cases limit tuning of the rules to the case level only, since the rule author knew every fault type.
- Category labels in `integrity.py` were chosen to match the catalog's taxonomy, so strict (object+category) scores for structural faults are high by construction.
- For faults on a pair of objects, checkers report both; the unmatched partner shows up as a "spurious" finding in the scorer.
- Pilot v1 (before the baseline fix) is archived in `results/archive_pilot_v1/` and is not comparable to current cases. Pilot v2 (16 calls, 8 dev cases, k=1, $0.49) is in `results/findings/llm_*`. The fix: conventions block in `meta`, fulfillment SLA described as 5 calendar days.
- Observed in pilot v2: the LLM sometimes lists items it then calls "no issue" as findings (low confidence); these count as false alarms. Not yet addressed.

## Repository status
Work in progress. Code, baseline, fault catalog and the 47 generated cases are included. Results of the full LLM run, `results/results.md` and `NOTE.md` are not yet published; no benchmark numbers should be quoted from this repository until they are.
