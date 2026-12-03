#!/usr/bin/env python3
"""Build results/results.md and results/scores.json from the saved findings. Every number comes from code here.

Usage: python3 make_results.py [--k 3] [--findings results/findings] [--compare results/archive_names_leak/findings]
  --compare adds a column for an earlier run (used to show the effect of the name-leak fix). That run
  was scored against the old cases, whose labels are identical.
"""
import argparse
import json
from pathlib import Path

import analysis
import score

ROOT = Path(__file__).parent
CHECKERS = [("rules", "Rules (deterministic)"), ("llm_config_only", "LLM, config only"),
            ("llm_with_requirements", "LLM, config + requirements")]


def scores(findings_dir, checker, ids, gt, k):
    runs = score.load_runs(findings_dir, checker, ids, k)
    return score.score_checker(gt, runs, k, ids), runs


def load_runs_revived(findings_dir, raw_dir, checker, ids, k):
    """Like score.load_runs, but runs invalidated only for 'N turns' get their findings back from the raw CLI
    output (sensitivity check: what if the extra turn was harmless?)."""
    runs = score.load_runs(findings_dir, checker, ids, k)
    revived = 0
    for cid, rs in runs.items():
        for j, r in enumerate(rs, 1):
            if r.get("invalid") and str(r.get("invalid_reason", "")).startswith(("3 turns", "4 turns")):
                raw = json.loads((Path(raw_dir) / checker / cid / f"run_{j}.json").read_text())
                so = raw.get("structured_output")
                if isinstance(so, dict) and isinstance(so.get("findings"), list):
                    rs[j - 1] = {"findings": so["findings"], "invalid": False}
                    revived += 1
    return runs, revived


def pct(n, d):
    return "n/a" if not d else f"{n}/{d} ({100 * n / d:.1f}%)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--findings", default=str(ROOT / "results" / "findings"))
    ap.add_argument("--compare")
    ap.add_argument("--out", default=str(ROOT / "results"))
    a = ap.parse_args()
    gt = json.loads((ROOT / "cases" / "ground_truth.json").read_text())["cases"]
    sp = json.loads((ROOT / "cases" / "split.json").read_text())
    allids = sorted(gt)
    out, L = {}, []

    L += ["# Results: seeded-fault benchmark (stand-in configuration)", "",
          "> Stand-in ServiceNow-style configuration. Results describe the three checkers in this repository, "
          "not Lab0's product. Small sample: 25 single-fault cases, 12 multi-fault cases, 10 controls.", ""]

    # headline table
    L += ["## 1. Detection and false alarms by checker", "",
          f"Object-level match unless marked strict (object and category). k = {a.k} runs per case. "
          "Invalid runs are excluded from rates.", "",
          "| Checker | Split | Faults detected | Detected (strict) | Detected in all k runs (pass^k) | Semantic | Structural | False alarms per clean run | Clean controls, all runs | Invalid runs |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for key, label in CHECKERS:
        for split in ("development", "held_out"):
            ids = sp[split]
            res, _ = scores(a.findings, key, ids, gt, a.k)
            out[f"{key}/{split}"] = res
            o, g = res["overall"], res["groups"]
            c = res["controls"]
            far = f"{c['findings'] / c['runs']:.2f} ({c['findings']} over {c['runs']} runs)" if c["runs"] else "n/a"
            L.append(f"| {label} | {split} | {pct(o['obj'], o['runs'])} | {pct(o['strict'], o['runs'])} | {pct(o['pass_obj'], o['faults'])} | "
                     f"{pct(g['kind=semantic']['obj'], g['kind=semantic']['runs'])} | "
                     f"{pct(g['kind=structural']['obj'], g['kind=structural']['runs'])} | {far} | "
                     f"{pct(c['pass_clean'], c['cases'])} | {res['invalid_runs']} |")
    L.append("")

    # by category / severity (development + held-out combined, to keep the table readable)
    L += ["## 2. Detection by fault category, severity and kind (all 47 cases, object match)", "",
          "| Group | " + " | ".join(l for _, l in CHECKERS) + " |", "|---|---|---|---|"]
    per = {}
    for key, _ in CHECKERS:
        res, _ = scores(a.findings, key, allids, gt, a.k)
        per[key] = res
    groups = ["overall"] + [f"category={c}" for c in
                             ("missing", "wrong_value", "over_permissive", "dangling_reference", "conflict", "unreachable")] \
        + [f"kind={k}" for k in ("structural", "semantic")] \
        + [f"severity={s}" for s in ("critical", "high", "medium", "low")] \
        + ["subtle=subtle", "subtle=not subtle"]
    for g in groups:
        cells = []
        for key, _ in CHECKERS:
            a_ = per[key]["overall"] if g == "overall" else per[key]["groups"].get(g)
            cells.append(pct(a_["obj"], a_["runs"]) if a_ else "n/a")
        L.append(f"| {g} | " + " | ".join(cells) + " |")
    L.append("")
    out["all_cases"] = per

    # per-fault matrix (single-fault cases)
    L += ["## 3. Per planted fault (single-fault cases; detected runs out of valid runs, strict in brackets)", "",
          "| Fault | Kind | Category | Severity | Split | " + " | ".join(l for _, l in CHECKERS) + " |",
          "|---|---|---|---|---|---|---|---|"]
    tables = {}
    for key, _ in CHECKERS:
        runs = score.load_runs(a.findings, key, allids, a.k)
        tables[key] = {r[0]: r for r in analysis.per_fault_table(gt, runs, allids)}
    for fid in sorted(tables["rules"]):
        r = tables["rules"][fid]
        cid = r[4]
        f = gt[cid]["faults"][0]
        cells = [f"{tables[k][fid][5]}/{tables[k][fid][7]} [{tables[k][fid][6]}]" for k, _ in CHECKERS]
        L.append(f"| {fid} {f['name']} | {f['kind']} | {f['category']} | {f['severity']} | {gt[cid]['split']} | "
                 + " | ".join(cells) + " |")
    L.append("")

    # chance-level and verbosity
    L += ["## 4. Is a hit more than chance? (checks against the object-match rule)", "",
          "A finding counts as a hit if it names a target object of the fault. Findings from unrelated cases "
          "that happen to name the same target are counted as a chance baseline.", "",
          "| Checker | Chance-level hit rate (other cases) | Mean findings per fault-case run | Mean findings per clean run |",
          "|---|---|---|---|"]
    for key, label in CHECKERS:
        runs = score.load_runs(a.findings, key, allids, a.k)
        h, t = analysis.cross_case_hit_rate(gt, runs, allids)
        v = analysis.verbosity(gt, runs, allids)
        fv = v.get("fault", (None, 0))[0]
        cv = v.get("control", (None, 0))[0]
        L.append(f"| {label} | {pct(h, t)} | {'n/a' if fv is None else f'{fv:.2f}'} | "
                 f"{'n/a' if cv is None else f'{cv:.2f}'} |")
    L.append("")

    # sensitivity to the invalid-run rule
    raw_dir = Path(a.findings).parent / "raw"
    if raw_dir.exists():
        L += ["## 4b. Sensitivity: invalid runs counted as valid", "",
              "Runs were marked invalid when the CLI reported more than 2 turns (tools were disabled, and the raw output "
              "shows a normal structured answer, so the extra turn is probably harmless but cannot be proven from the JSON). "
              "Here those runs are scored with their findings (all 47 cases, object match).", "",
              "| Checker | Invalid runs | Detected, excluded (headline) | Detected, counted as valid | False alarms per clean run, excluded | False alarms per clean run, counted |",
              "|---|---|---|---|---|---|"]
        for key, label in CHECKERS[1:]:
            runs, n_rev = load_runs_revived(a.findings, raw_dir, key, allids, a.k)
            res_all = score.score_checker(gt, runs, a.k, allids)
            base = per[key]
            c0, c1 = base["controls"], res_all["controls"]
            L.append(f"| {label} | {base['invalid_runs']} | {pct(base['overall']['obj'], base['overall']['runs'])} | "
                     f"{pct(res_all['overall']['obj'], res_all['overall']['runs'])} | "
                     f"{c0['findings'] / c0['runs']:.2f} | {c1['findings'] / c1['runs']:.2f} |")
        L.append("")

    # comparison with the earlier run (names leaked values)
    if a.compare:
        L += ["## 5. Effect of the name fix", "",
              "Earlier run (object names restated values and intent) against this run, same labels, development + held-out.", "",
              "| Checker | Earlier: all faults | This run: all faults | Earlier: semantic | This run: semantic |",
              "|---|---|---|---|---|"]
        for key, label in CHECKERS[1:]:
            old, _ = scores(a.compare, key, allids, gt, a.k)
            new = per[key]
            og, ng = old["groups"], new["groups"]
            L.append(f"| {label} | {pct(old['overall']['obj'], old['overall']['runs'])} | "
                     f"{pct(new['overall']['obj'], new['overall']['runs'])} | "
                     f"{pct(og['kind=semantic']['obj'], og['kind=semantic']['runs'])} | "
                     f"{pct(ng['kind=semantic']['obj'], ng['kind=semantic']['runs'])} |")
        L.append("")

    L += ["## Reproduce", "", "```bash", "bash demo.sh", "```", ""]
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.md").write_text("\n".join(L) + "\n")
    (out_dir / "scores.json").write_text(json.dumps(out, indent=2, default=str) + "\n")
    print(f"wrote {out_dir / 'results.md'} and {out_dir / 'scores.json'}")


if __name__ == "__main__":
    main()
