#!/usr/bin/env python3
"""LLM reviewer that sees ONLY the configuration (like a health scan). Calls `claude -p` (see _llm.py).

Usage: python3 checkers/llm_config_only.py case.yaml   (makes one real call)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from checkers import _llm  # noqa: E402

NAME = "llm_config_only"
preflight = _llm.preflight

PROMPT = """Below is the configuration of a simplified ServiceNow-style instance, as YAML: approval rules, SLAs, ACLs, \
assignment rules and business rules, plus roles, groups and tables. Review it for mistakes of any kind: structural \
errors, gaps, risky permissions, rules that cannot take effect, or values that look wrong in context.

{category_help}

{finding_help}

=== CONFIGURATION ===
{config}
"""


def build_prompt(config_text):
    return PROMPT.format(category_help=_llm.CATEGORY_HELP, finding_help=_llm.FINDING_HELP, config=config_text)


def run(case_path):
    return _llm.call_claude(build_prompt(Path(case_path).read_text()))


if __name__ == "__main__":
    res = run(sys.argv[1])
    res.pop("raw", None), res.pop("prompt", None)
    print(json.dumps(res, indent=2))
