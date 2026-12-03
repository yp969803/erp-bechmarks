# How good is ERP configuration validation? A test with planted mistakes

## What this is

An AI agent configures a customer's system, then validates its own work before the customer signs off. This repo measures how good that kind of validation is: how many mistakes it catches, which kinds it misses, and how many false alarms it raises.

Method: take a config known to be correct, plant mistakes at known places, run a checker, score what it finds.

I have no access to your product or a real ServiceNow instance. This runs on a simplified stand-in config and on checkers I wrote, so it shows the method. It does not measure your validation step.

## Results

Three checkers, 47 test configs (25 with one mistake, 12 with two to four, 10 clean), each run three times.

| Checker | Mistakes found | Semantic | Structural | False alarms on clean configs |
|---|---|---|---|---|
| Fixed rules | 138/183 (75%) | 51/96 (53%) | 87/87 (100%) | 0 in 30 runs |
| LLM, config only | 124/180 (69%) | 63/95 (66%) | 61/85 (72%) | 12 in 26 runs |
| LLM, config + requirements | 175/182 (96%) | 93/95 (98%) | 82/87 (94%) | 0 in 28 runs |

Structural: the config contradicts itself (a gap between approval tiers). Semantic: consistent but wrong (a threshold ten times too high, neighbouring tiers adjusted to match). Totals are 61 mistakes times three runs, minus a few dropped runs.

- Fixed rules catch all structural mistakes but about half the semantic ones.
- The config-only LLM missed things that are absent (a deleted deadline rule, a deleted fallback rule) and raised false alarms.
- With the requirements, the same LLM found 96% with no false alarms.
- A first run scored the config-only LLM at 97% on semantic mistakes because object names repeated the intended values. After neutralising the names: 66%.

## How

1. **Stand-in config:** 29 objects (approval rules, deadlines, access rules, assignment rules, business rules) and 16 requirements. Structural checks find nothing wrong with it.
2. **Mistakes:** 25 in six kinds, 10 structural and 15 semantic. Tests confirm the semantic ones pass the structural checks.
3. **Test configs:** one per mistake, 12 mixes, 10 clean. The answer key is a separate file no checker can read. 12 configs are held out and never tuned on.
4. **Checkers:** a linter in plain code, and two LLM checkers using the `claude` CLI with tools off, from an empty folder. Both use Claude Sonnet 5.5 (`claude-sonnet-5-5`) for every call.
5. **Scoring:** a mistake counts as found if a finding names the right object. False alarms are counted on clean configs.

282 LLM calls, about $4.60. Details: [TECHNICAL.md](TECHNICAL.md), [NOTE.md](NOTE.md), [results/results.md](results/results.md). `bash demo.sh` reproduces it without paid calls.

## Conclusion

- Run exact structural checks first.
- Give an LLM reviewer the requirements, not just the config.
- Measure misses and false alarms on planted mistakes before trusting a pass.

Limits: stand-in config, my own checkers and mistakes, small sample (25 distinct mistakes, 12 held-out configs). The linter's extra rules were written after the mistakes, so its semantic score is generous.

I can run the same mistakes against your validation step in a sandbox. I'd need a sandbox and a way to call the step. I keep the answer key, and you get a score by mistake type, including false alarms.
