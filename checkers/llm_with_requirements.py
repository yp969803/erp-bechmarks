#!/usr/bin/env python3
"""LLM reviewer that sees the configuration AND baseline/requirements.yaml. Calls `claude -p` (see _llm.py).

Usage: python3 checkers/llm_with_requirements.py case.yaml   (makes one real call)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from checkers import _llm  # noqa: E402

NAME = "llm_with_requirements"
preflight = _llm.preflight
REQ_PATH = Path(__file__).resolve().parent.parent / "baseline" / "requirements.yaml"

PROMPT = """Below is the configuration of a simplified ServiceNow-style instance, as YAML: approval rules, SLAs, ACLs, \
assignment rules and business rules, plus roles, groups and tables. After it are the plain-language requirements the \
configuration is meant to satisfy; each lists the ids of the objects that implement it.

Review the configuration for mistakes of any kind: structural errors, gaps, risky permissions, rules that cannot take \
effect, values that look wrong in context, and places where the configuration does not do what a requirement says. \
An object can be wrong even when the configuration is internally consistent.

{category_help}

{finding_help}

=== CONFIGURATION ===
{config}

=== REQUIREMENTS ===
{requirements}
"""


def build_prompt(config_text, requirements_text):
    return PROMPT.format(category_help=_llm.CATEGORY_HELP, finding_help=_llm.FINDING_HELP,
                         config=config_text, requirements=requirements_text)


def run(case_path):
    return _llm.call_claude(build_prompt(Path(case_path).read_text(), REQ_PATH.read_text()))


if __name__ == "__main__":
    res = run(sys.argv[1])
    res.pop("raw", None), res.pop("prompt", None)
    print(json.dumps(res, indent=2))
