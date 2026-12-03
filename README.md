# Seeded-fault benchmark for validation checkers

Measures how well *checkers I built myself* catch planted configuration mistakes, and how many false alarms they raise.

**Important:** everything uses a simplified stand-in configuration (ServiceNow-style incident management plus procurement intake). It is not a real ServiceNow export, and nothing here tests Lab0's product or any vendor's validation step. Results describe the three checkers in this repo only.

Start with [`NOTE.md`](NOTE.md) (method, results, findings, limits) and [`results/results.md`](results/results.md) (all tables, generated from the saved findings).

## Reproduce

```bash
bash demo.sh                 # tests, baseline check, regenerate cases, rules checker, score, results.md (no paid calls; uses saved LLM findings)
RUN_LLM=1 bash demo.sh       # also re-runs both LLM checkers: 282 `claude -p` calls, about $5 at list price
```

Individual steps:

```bash
python3 -m unittest discover -s tests -v                     # all tests
python3 integrity.py                                         # baseline must print {"findings": []}
python3 generate.py                                          # regenerate cases/ (seed 42; deterministic)
python3 run_checkers.py --checker rules --split all --k 3    # also llm_config_only, llm_with_requirements
python3 score.py --checker rules --split development        # held-out is scored separately: --split held_out
python3 make_results.py --k 3 --compare results/archive_names_leak/findings   # writes results/results.md, scores.json
```

Requires Python 3 and PyYAML. The LLM checkers additionally need the `claude` CLI, logged in; if it is missing they stop with a clear message and everything else still runs. Existing run files are kept, so an interrupted run can resume (`--force` to redo).

## Layout

- `baseline/config.yaml` - 29 objects (5 approval rules, 8 SLAs, 6 ACLs, 5 assignment rules, 5 business rules) plus roles, groups, 2 tables. Object names are neutral labels such as "SLA 3" (see decisions below).
- `baseline/requirements.yaml` - 16 requirements, each listing the object ids that implement it
- `integrity.py` - 14 structural checks (`CHECK_NAMES`)
- `faults/catalog.yaml` - 25 faults (10 structural, 15 semantic, six categories); `patching.py` - the patch language
- `generate.py` - injector: `cases/case_XX.yaml` (47 cases: 25 single, 12 multi, 10 controls), `cases/ground_truth.json` (answer key), `cases/split.json`
- `checkers/rules.py` - deterministic linter (integrity checks + 7 best-practice rules)
- `checkers/llm_config_only.py`, `checkers/llm_with_requirements.py`, `checkers/_llm.py` - LLM reviewers calling `claude -p` (model `claude-sonnet-5-5`, effort medium, tools disabled, empty temp dir, JSON schema output)
- `run_checkers.py` - runs a checker k times per case; `score.py` - scorer; `analysis.py` - chance-level and per-fault analyses; `make_results.py` - builds `results/results.md`
- `results/findings/` - one findings file per checker, case and run; `results/raw/` - raw CLI responses and exact prompts for the LLM runs; `results/archive_names_leak/findings/` - the earlier run described below
- `tests/` - baseline clean, each integrity check fires, faults apply and are flagged as listed, injector leaves unrelated objects unchanged, scorer gives known scores, prompts leak no labels, LLM validity rules (no real calls)

## Design decisions to know about

- Business-rule order ties are not checked in `integrity.py` (duplicate order covers assignment rules only); a tie is a semantic fault in the catalog. `rules.py` can still flag it.
- For faults involving a pair of objects, checkers report both objects; the unmatched partner appears as a "spurious" finding in the scorer.
- A check for a missing object reports the id the object would have had. Amount tiers are half-open `[min, max)`, stated in `meta.conventions` inside every case.
- Case files contain only the configuration; all cases share `baseline/requirements.yaml`. Object lists are sorted by id, and case numbers are shuffled, so neither position nor number hints at the type.
- Clean controls are not all identical: one is a baseline copy, the rest change only names, scale rule order numbers uniformly and sometimes add an unused role and group; each is verified equivalent and integrity-clean.
- Multi-fault mixes only combine faults whose target and touched objects do not overlap.
- Split (seed 42): 12 of 47 cases held out (6 single, 3 multi, 3 control), by stratum. Nothing was tuned on them.
- Validity of LLM calls: a call is invalid if the CLI reports more than 2 turns (a structured-output call is normally 2), an error, a permission denial, another model or no structured answer. Invalid runs are excluded from rates and cannot count toward pass^k. The 9 excluded runs all had a third turn with a normal structured answer; `results/results.md` section 4b scores them as valid to show it changes no headline number.

## What changed along the way (so numbers are not compared wrongly)

1. **Baseline fix before the LLM runs:** a pilot showed recurring false alarms from baseline ambiguity (tier boundaries, an SLA name that disagreed with its value). I added `meta.conventions` and made the SLA description consistent.
2. **Prompt wording changed after the pilot:** both LLM prompts gained "do not list anything you conclude is fine", because the model listed items it then called "no issue". This was not re-piloted.
3. **Name leak found and fixed:** in the first full run, object names restated values and intent ("Respond to P1 in 15m"), so a name-versus-value mismatch gave away many semantic faults. All names are now neutral labels, a test enforces it, and the LLM checkers were re-run. The earlier findings are kept in `results/archive_names_leak/findings/` and compared in `results/results.md` section 5. Labels and split did not change.
4. Earlier pilots (16 calls each) used older baselines and are not published.

## Known limits

- Stand-in configuration; checkers and faults are the author's. `rules.py` best-practice rules were written after the fault catalog existed, so its semantic-fault detection is optimistic.
- Object ids still hint at intent (e.g. `sla_response_p1`).
- Category labels in `integrity.py` were chosen to match the catalog's taxonomy, so strict scores for structural faults are high by construction.
- Small sample: 25 distinct faults, 12 held-out cases, one model, 3 runs per case.
- Nothing has been run against any vendor's product.
