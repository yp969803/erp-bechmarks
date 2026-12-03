# Technical notes

Stand-in configuration and checkers written by the author. Nothing here tests a vendor product. Summary: [NOTE.md](NOTE.md). All tables: [results/results.md](results/results.md).

## Reproduce

```bash
bash demo.sh              # tests, baseline check, regenerate cases, rules checker, score, results.md (no paid calls)
RUN_LLM=1 bash demo.sh    # also re-runs both LLM checkers: 282 `claude -p` calls, about $5
```

Single steps:

```bash
python3 -m unittest discover -s tests -v
python3 integrity.py                                       # baseline must print {"findings": []}
python3 generate.py                                        # cases/, deterministic (seed 42)
python3 run_checkers.py --checker rules --split all --k 3  # or llm_config_only, llm_with_requirements
python3 score.py --checker rules --split development      # held-out: --split held_out
python3 make_results.py --k 3 --compare results/archive_names_leak/findings
```

Needs Python 3 and PyYAML. The LLM checkers also need the `claude` CLI, logged in; without it they stop with a message and the rest still runs. Existing run files are kept; `--force` redoes them.

## Layout
- `baseline/config.yaml`, `baseline/requirements.yaml`: 29 objects, 16 requirements
- `integrity.py`: 14 structural checks
- `faults/catalog.yaml`, `patching.py`: 25 faults and the patch language
- `generate.py`: writes `cases/case_XX.yaml`, `cases/ground_truth.json` (answer key), `cases/split.json`
- `checkers/rules.py`: linter. `checkers/llm_*.py`, `checkers/_llm.py`: LLM reviewers (`claude -p`, Claude Sonnet 5.5 = `claude-sonnet-5-5`, effort medium, tools off, empty temp dir, JSON schema)
- `run_checkers.py`, `score.py`, `analysis.py`, `make_results.py`
- `results/findings/` findings per checker, case and run; `results/raw/` raw CLI output and prompts
- `tests/`

## Decisions
- Business-rule order ties are a semantic fault, so `integrity.py` checks duplicate order for assignment rules only.
- For faults on a pair of objects, checkers report both; the unmatched one counts as a spurious finding in the scorer. A missing object is reported under the id it would have had.
- Amount tiers are half-open `[min, max)`, stated in `meta.conventions` in every case.
- Case files hold only the config. Object lists are sorted by id and case numbers are shuffled.
- Controls: one copy of the baseline, the rest differ only in names, uniformly scaled order numbers and an unused role and group.
- Multi-fault mixes only combine faults on different objects.
- Split (seed 42): 12 of 47 held out (6 single, 3 multi, 3 control).
- An LLM call is invalid if the CLI reports more than 2 turns (a structured answer is normally 2), an error, a permission denial, another model or no structured output. Invalid runs are excluded from rates. The 9 excluded all had a third turn with a normal answer; `results/results.md` section 4b scores them as valid.

## History that affects comparisons
1. A pilot showed false alarms from baseline ambiguity. I added `meta.conventions` and made the fulfillment SLA description consistent.
2. After the pilot, both prompts gained "do not list anything you conclude is fine". Not re-piloted.
3. The first full run had object names that repeated values, which gave semantic faults away. Names are now neutral labels, a test enforces it, and the LLM checkers were re-run. The earlier findings are in `results/archive_names_leak/findings/`.

## Limits
- The linter's best-practice rules were written after the fault catalog. Structural scores are high partly by construction, since the category labels match the catalog.
- Object ids still hint at intent.
- 25 distinct faults, 12 held-out cases, one model, 3 runs per case.
