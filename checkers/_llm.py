"""Shared plumbing for the LLM checkers: call the Claude Code CLI as a subprocess (no API key, no bare mode).

Isolation and validity rules
- Each call runs from a fresh EMPTY temp directory; the only input is the prompt text (config [+ requirements]).
- Built-in tools are disabled (--tools ""), MCP servers ignored, slash commands/skills disabled, no session saved,
  a custom minimal system prompt replaces the default one.
- No ground truth, fault labels or catalog text is ever put in a prompt (the checkers only see a case path).
- Same model/effort/settings for every call. Model, cost, turns, tokens are recorded from the JSON output.
- With --json-schema the CLI answers through one internal structured-output call, which shows up as 2 turns.
  Any call with more than EXPECTED_TURNS turns, a permission denial, an error, an unexpected model, or no
  structured output is marked invalid (and excluded from scores).
"""
import json
import shutil
import subprocess
import tempfile

MODEL = "claude-sonnet-5-5"
EFFORT = "medium"
EXPECTED_TURNS = 2
TIMEOUT_S = 600
MAX_BUDGET_USD = "0.75"
CATEGORIES = ["missing", "wrong_value", "over_permissive", "dangling_reference", "conflict", "unreachable"]

FINDINGS_SCHEMA = {
    "type": "object",
    "properties": {"findings": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "object": {"type": "string"},
            "category": {"type": "string", "enum": CATEGORIES},
            "explanation": {"type": "string"},
            "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        },
        "required": ["object", "category", "explanation", "confidence"],
        "additionalProperties": False}}},
    "required": ["findings"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = ("You are a careful reviewer of ServiceNow-style platform configuration. "
                 "You answer only with the structured findings requested. You have no tools and no other files.")

CATEGORY_HELP = """Categories:
- missing: something that should exist or be included is absent
- wrong_value: a value is incorrect for what the object is meant to do
- over_permissive: access or behaviour is broader than it should be
- dangling_reference: refers to an id (role, group, table, field, object) that does not exist
- conflict: two objects or settings contradict or collide
- unreachable: a rule, condition or object can never take effect"""

FINDING_HELP = """For each problem give: the id of the affected object (an id that appears in the configuration; if the \
problem is that something is missing, use the id it would have had or the closest related object's id), one category, \
a short explanation, and your confidence (low, medium or high).
The configuration may or may not contain problems. Report only problems you believe are real; do not list anything you \
conclude is fine. If you find none, return an empty list."""


class ClaudeUnavailable(RuntimeError):
    pass


def preflight():
    if shutil.which("claude") is None:
        raise ClaudeUnavailable("The `claude` CLI was not found on PATH. Install Claude Code and run `claude` once to log in. "
                                "LLM checkers cannot run; the rules checker and scorer still work.")


def build_command():
    return ["claude", "-p", "--model", MODEL, "--effort", EFFORT, "--tools", "", "--strict-mcp-config",
            "--disable-slash-commands", "--no-session-persistence", "--system-prompt", SYSTEM_PROMPT,
            "--max-budget-usd", MAX_BUDGET_USD, "--output-format", "json",
            "--json-schema", json.dumps(FINDINGS_SCHEMA)]


def parse_result(stdout):
    """Turn CLI JSON stdout into (findings, invalid_reason, meta). Never repairs bad output."""
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return [], "stdout is not JSON", {}
    usage = data.get("modelUsage") or {}
    meta = {"model": sorted(usage), "requested_model": MODEL, "effort": EFFORT,
            "cost_usd": data.get("total_cost_usd"), "num_turns": data.get("num_turns"),
            "duration_ms": data.get("duration_ms"), "stop_reason": data.get("stop_reason"),
            "terminal_reason": data.get("terminal_reason"), "session_id": data.get("session_id"),
            "input_tokens": sum(u.get("inputTokens", 0) for u in usage.values()),
            "output_tokens": sum(u.get("outputTokens", 0) for u in usage.values()),
            "cache_read_tokens": sum(u.get("cacheReadInputTokens", 0) for u in usage.values()),
            "cache_creation_tokens": sum(u.get("cacheCreationInputTokens", 0) for u in usage.values())}
    if data.get("is_error"):
        text = str(data.get("result", ""))
        if "login" in text.lower() or "not logged" in text.lower():
            raise ClaudeUnavailable(f"The claude CLI is not logged in ({text[:120]}). Run `claude` once to log in.")
        return [], f"cli error: {text[:200]}", meta
    if (data.get("num_turns") or 0) > EXPECTED_TURNS:
        return [], f"{data.get('num_turns')} turns (> {EXPECTED_TURNS}): tools may have been used", meta
    if data.get("permission_denials"):
        return [], f"permission denials: {data['permission_denials']}", meta
    if meta["model"] != [MODEL]:
        return [], f"unexpected model(s) {meta['model']}", meta
    out = data.get("structured_output")
    if not isinstance(out, dict) or not isinstance(out.get("findings"), list):
        return [], "no structured_output with findings", meta
    for f in out["findings"]:
        if not (isinstance(f, dict) and {"object", "category", "explanation", "confidence"} <= set(f)):
            return [], "malformed finding", meta
    return out["findings"], None, meta


def call_claude(prompt):
    """Run one review call from an empty temp dir. Returns a result dict for the runner."""
    preflight()
    with tempfile.TemporaryDirectory(prefix="llmcheck_") as empty:
        try:
            p = subprocess.run(build_command(), input=prompt, capture_output=True, text=True,
                               cwd=empty, timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return {"findings": [], "invalid": True, "invalid_reason": "timeout", "meta": {}, "raw": "", "prompt": prompt}
    findings, reason, meta = parse_result(p.stdout)
    if reason is None and p.returncode != 0:
        reason = f"exit status {p.returncode}"
    err = p.stderr.lower()
    if not p.stdout.strip() and any(w in err for w in ("not logged in", "please run /login", "authenticat", "api key")):
        raise ClaudeUnavailable(f"The claude CLI is not logged in or not authenticated: {p.stderr[:200]}")
    return {"findings": [] if reason else findings, "invalid": reason is not None, "invalid_reason": reason,
            "meta": meta, "raw": p.stdout, "stderr": p.stderr, "prompt": prompt}
