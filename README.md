# How good is ERP configuration validation? A test with planted mistakes

An AI agent configures a customer's system, then validates its own work before sign-off. If that validation misses a mistake, the customer signs off on a broken system. If it cries wolf, people stop trusting it.

**Goal:** find out how far you can trust an AI validation step, and what makes it more trustworthy. Plant known mistakes in a correct config, run a checker, score what it finds and what it falsely flags.

It runs on a ServiceNow-style stand-in config with three checkers I wrote, so it proves the method, not any real product's numbers. The answer key and scorer are separate from the checkers, so a real validation step can be scored the same way.

## Results

47 test configs (25 with one mistake, 12 with two to four, 10 clean), 3 runs each.

| Checker | Mistakes found | Semantic | Structural | False alarms on clean configs |
|---|---|---|---|---|
| Fixed rules | 75% | 53% | 100% | 0 in 30 runs |
| LLM, config only | 69% | 66% | 72% | 12 in 26 runs |
| LLM, config + requirements | 96% | 98% | 94% | 0 in 28 runs |

Structural: the config contradicts itself. Semantic: consistent but wrong (a threshold ten times too high).

- Fixed rules catch every structural mistake but only about half the semantic ones.
- The config-only LLM missed things that were deleted and raised false alarms.
- Given the requirements, the same LLM found 96% with no false alarms.
- A first run scored the config-only LLM 97% on semantic mistakes because object names leaked the answer. After neutralising names: 66%.

## Takeaways

- Run exact structural checks first.
- Give an LLM reviewer the requirements, not just the config.
- Measure misses and false alarms on planted mistakes before trusting a pass.

Limits: stand-in config, my own checkers and mistakes, small sample. The linter's rules were written after the mistakes, so its semantic score is generous.

Details: [TECHNICAL.md](TECHNICAL.md), [NOTE.md](NOTE.md), [results/results.md](results/results.md). `bash demo.sh` reproduces it without paid calls (the full run was 282 LLM calls, about $4.60).

I can run the same mistakes against your validation step in a sandbox and give you a score by mistake type, including false alarms.
