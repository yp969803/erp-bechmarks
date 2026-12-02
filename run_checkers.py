#!/usr/bin/env python3
"""Run a checker over cases, k times each, saving one findings file per run.

Output: results/findings/<checker>/<case_id>/run_<j>.json   {"findings": [...], "invalid": bool, "meta": {...}}
        results/raw/<checker>/<case_id>/run_<j>.json         raw CLI stdout (LLM checkers only)
        results/raw/<checker>/<case_id>/run_<j>.prompt.txt   exact prompt sent (LLM checkers only)

Usage: python3 run_checkers.py --checker rules [--split development|held_out|all]
                               [--cases case_01 case_02 ...] [--k 3] [--force]
Existing run files are kept (so an interrupted run can resume) unless --force is given.
Checker modules (checkers/<name>.py) expose run(case_path) -> {"findings": [...], optional "invalid", "meta", ...}
and may expose preflight(). A checker only receives the case file path, never ground truth.
If the claude CLI is missing or not logged in, an LLM checker stops with a clear message (exit 2).
"""
import argparse
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
from checkers._llm import ClaudeUnavailable  # noqa: E402


def select_cases(split, explicit):
    gt = json.loads((ROOT / "cases" / "ground_truth.json").read_text())["cases"]
    if explicit:
        return sorted(explicit)
    sp = json.loads((ROOT / "cases" / "split.json").read_text())
    return {"development": sp["development"], "held_out": sp["held_out"]}.get(split, sorted(gt))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checker", required=True)
    ap.add_argument("--split", default="all", choices=["development", "held_out", "all"])
    ap.add_argument("--cases", nargs="*")
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--out", default=str(ROOT / "results" / "findings"))
    ap.add_argument("--raw", default=str(ROOT / "results" / "raw"))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    mod = importlib.import_module(f"checkers.{a.checker}")
    try:
        if hasattr(mod, "preflight"):
            mod.preflight()
        cost, calls, invalid, skipped = 0.0, 0, 0, 0
        cases = select_cases(a.split, a.cases)
        for cid in cases:
            d, rd = Path(a.out) / a.checker / cid, Path(a.raw) / a.checker / cid
            d.mkdir(parents=True, exist_ok=True)
            for j in range(1, a.k + 1):
                target = d / f"run_{j}.json"
                if target.exists() and not a.force:
                    skipped += 1
                    continue
                res = mod.run(str(ROOT / "cases" / f"{cid}.yaml"))
                res.setdefault("invalid", False)
                raw, prompt, stderr = res.pop("raw", None), res.pop("prompt", None), res.pop("stderr", None)
                if raw is not None:
                    rd.mkdir(parents=True, exist_ok=True)
                    (rd / f"run_{j}.json").write_text(raw)
                    (rd / f"run_{j}.prompt.txt").write_text(prompt or "")
                    if stderr:
                        (rd / f"run_{j}.stderr.txt").write_text(stderr)
                target.write_text(json.dumps(res, indent=2) + "\n")
                calls += 1
                invalid += bool(res["invalid"])
                cost += (res.get("meta") or {}).get("cost_usd") or 0.0
                print(f"{a.checker} {cid} run {j}: {len(res['findings'])} findings"
                      + (f" INVALID ({res.get('invalid_reason')})" if res["invalid"] else "")
                      + (f" ${res['meta'].get('cost_usd'):.4f}" if res.get("meta", {}).get("cost_usd") else ""), flush=True)
    except ClaudeUnavailable as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)
    print(f"{a.checker}: {len(cases)} cases x {a.k} runs; {calls} executed, {skipped} kept, {invalid} invalid, "
          f"total cost ${cost:.4f}")


if __name__ == "__main__":
    main()
