"""LLM checker tests that need NO real claude call: command shape, isolation, validity rules, prompt leakage.

Run:  python3 -m unittest discover -s tests -v
"""
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import generate  # noqa: E402
from checkers import _llm, llm_config_only, llm_with_requirements  # noqa: E402


def cli_json(**over):
    d = {"is_error": False, "num_turns": 2, "permission_denials": [], "total_cost_usd": 0.03, "duration_ms": 1000,
         "stop_reason": "tool_use", "terminal_reason": "completed", "session_id": "s",
         "modelUsage": {_llm.MODEL: {"inputTokens": 5, "outputTokens": 50, "cacheReadInputTokens": 0,
                                     "cacheCreationInputTokens": 1000}},
         "structured_output": {"findings": [{"object": "a", "category": "missing", "explanation": "e",
                                             "confidence": "low"}]}}
    d.update(over)
    return json.dumps(d)


class TestParseResult(unittest.TestCase):
    def test_valid(self):
        f, reason, meta = _llm.parse_result(cli_json())
        self.assertIsNone(reason)
        self.assertEqual(f[0]["object"], "a")
        self.assertEqual((meta["num_turns"], meta["cost_usd"], meta["model"]), (2, 0.03, [_llm.MODEL]))

    def test_empty_findings_is_valid(self):
        f, reason, _ = _llm.parse_result(cli_json(structured_output={"findings": []}))
        self.assertEqual((f, reason), ([], None))

    def test_invalid_cases(self):
        bad = {
            "extra turns (tool use)": cli_json(num_turns=3),
            "permission denial": cli_json(permission_denials=[{"tool": "Bash"}]),
            "other model": cli_json(modelUsage={"some-other-model": {}}),
            "two models": cli_json(modelUsage={_llm.MODEL: {}, "other": {}}),
            "cli error": cli_json(is_error=True, result="boom"),
            "no structured output": cli_json(structured_output=None),
            "malformed finding": cli_json(structured_output={"findings": [{"object": "a"}]}),
            "not json": "garbage",
        }
        for name, out in bad.items():
            with self.subTest(name):
                f, reason, _ = _llm.parse_result(out)
                self.assertEqual(f, [])
                self.assertTrue(reason, name)

    def test_not_logged_in_raises_clear_error(self):
        with self.assertRaises(_llm.ClaudeUnavailable):
            _llm.parse_result(cli_json(is_error=True, result="Not logged in. Please run /login"))


class TestIsolation(unittest.TestCase):
    def test_command_disables_tools_and_avoids_bare(self):
        cmd = _llm.build_command()
        self.assertEqual(cmd[0:2], ["claude", "-p"])
        i = cmd.index("--tools")
        self.assertEqual(cmd[i + 1], "")
        for flag in ("--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
            self.assertIn(flag, cmd)
        self.assertNotIn("--bare", cmd)
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "json")
        self.assertEqual(json.loads(cmd[cmd.index("--json-schema") + 1]), _llm.FINDINGS_SCHEMA)
        self.assertEqual(cmd[cmd.index("--model") + 1], _llm.MODEL)

    def test_call_runs_in_empty_temp_dir_and_passes_prompt_on_stdin(self):
        seen = {}

        def fake_run(cmd, input, capture_output, text, cwd, timeout):
            seen.update(cwd=cwd, listing=os.listdir(cwd), input=input)
            return mock.Mock(stdout=cli_json(), stderr="", returncode=0)

        with mock.patch.object(_llm.shutil, "which", return_value="/x/claude"), \
                mock.patch.object(_llm.subprocess, "run", fake_run):
            res = _llm.call_claude("PROMPT TEXT")
        self.assertEqual(seen["listing"], [])
        self.assertNotIn(str(ROOT), seen["cwd"])
        self.assertEqual(seen["input"], "PROMPT TEXT")
        self.assertFalse(res["invalid"])
        self.assertFalse(os.path.exists(seen["cwd"]))

    def test_missing_cli_gives_clear_error(self):
        with mock.patch.object(_llm.shutil, "which", return_value=None):
            with self.assertRaises(_llm.ClaudeUnavailable) as cm:
                _llm.call_claude("x")
        self.assertIn("claude", str(cm.exception))
        self.assertIn("rules checker", str(cm.exception))


class TestPromptsLeakNothing(unittest.TestCase):
    def test_prompts_contain_no_labels(self):
        catalog = generate.load_catalog()
        reqs_text = llm_with_requirements.REQ_PATH.read_text()
        banned = [f["name"].lower() for f in catalog] + [f["realistic"].lower() for f in catalog]
        words = ("fault", "seeded", "ground_truth", "ground truth", "catalog", "benchmark", "violates", "held_out",
                 "planted", "injected")
        for p in sorted((ROOT / "cases").glob("case_*.yaml")):
            text = p.read_text()
            for name, prompt in (("config_only", llm_config_only.build_prompt(text)),
                                 ("with_req", llm_with_requirements.build_prompt(text, reqs_text))):
                low = prompt.lower()
                self.assertIsNone(re.search(r"\bF\d\d\b", prompt), (p.name, name))
                for w in words:
                    self.assertNotIn(w, low, (p.name, name, w))
                for b in banned:
                    self.assertNotIn(b, low, (p.name, name))

    def test_config_only_prompt_has_no_requirements(self):
        text = (ROOT / "cases" / "case_01.yaml").read_text()
        self.assertNotIn("REQ-", llm_config_only.build_prompt(text))
        self.assertIn("REQ-01", llm_with_requirements.build_prompt(text, llm_with_requirements.REQ_PATH.read_text()))


if __name__ == "__main__":
    unittest.main()
