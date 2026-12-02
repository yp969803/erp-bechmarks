#!/usr/bin/env python3
"""Scorer: match checker findings to planted faults and report detection, false alarms, consistency.

Matching (per run, per planted fault)
  primary: some finding names an object id listed in the fault's `targets`
  strict:  ... and that finding's category equals the fault's category
Metrics
  detection  = detections / (faults x valid runs), shown as counts and percent
  pass^k     = faults detected in ALL k runs (all k runs must exist and be valid)
  controls   = false alarms (findings on clean controls) per run, runs with zero findings, clean pass^k
  spurious   = findings on fault cases that match no planted fault's targets (informational)
Invalid runs (e.g. an LLM call that used tools) are excluded from rates and cannot count toward pass^k.
Development and held-out sets are always reported separately.

Usage: python3 score.py --checker rules [--checker ...] [--split development|held_out|both]
                        [--k 3] [--min-confidence low|medium|high] [--json out.json]
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent
CONF = {"low": 0, "medium": 1, "high": 2}
GROUPS = ("category", "kind", "severity", "subtle", "case_type")


def load_runs(findings_dir, checker, case_ids, k):
    runs = {}
    for cid in case_ids:
        files = sorted((Path(findings_dir) / checker / cid).glob("run_*.json"))[:k]
        if files:
            runs[cid] = [json.loads(p.read_text()) for p in files]
    return runs


def _usable(run, min_conf):
    return [f for f in run.get("findings", []) if CONF.get(f.get("confidence", "low"), 0) >= CONF[min_conf]]


def _hit(findings, fault, strict):
    return any(f["object"] in fault["targets"] and (not strict or f["category"] == fault["category"])
               for f in findings)


def _new():
    return {"faults": 0, "runs": 0, "obj": 0, "strict": 0, "pass_obj": 0, "pass_strict": 0}


def score_checker(gt_cases, runs, k, case_ids, min_conf="low"):
    agg = {"overall": _new()}
    groups = defaultdict(_new)
    ctl = {"cases": 0, "runs": 0, "findings": 0, "clean_runs": 0, "pass_clean": 0, "by_category": defaultdict(int)}
    spur = {"fault_case_runs": 0, "findings": 0}
    invalid = total = 0
    scored = []
    for cid in case_ids:
        if cid not in runs:
            continue
        scored.append(cid)
        gt, rs = gt_cases[cid], runs[cid]
        total += len(rs)
        invalid += sum(bool(r.get("invalid")) for r in rs)
        valid = [r for r in rs if not r.get("invalid")]
        full = len(rs) >= k and len(valid) == len(rs)
        if gt["type"] == "control":
            ctl["cases"] += 1
            counts = [len(_usable(r, min_conf)) for r in valid]
            ctl["runs"] += len(valid)
            ctl["findings"] += sum(counts)
            ctl["clean_runs"] += sum(c == 0 for c in counts)
            ctl["pass_clean"] += int(full and all(c == 0 for c in counts))
            for r in valid:
                for f in _usable(r, min_conf):
                    ctl["by_category"][f["category"]] += 1
            continue
        targets = {t for f in gt["faults"] for t in f["targets"]}
        for r in valid:
            spur["fault_case_runs"] += 1
            spur["findings"] += sum(f["object"] not in targets for f in _usable(r, min_conf))
        for fault in gt["faults"]:
            tags = {"overall": "overall", "category": fault["category"], "kind": fault["kind"],
                    "severity": fault["severity"], "subtle": "subtle" if fault["subtle"] else "not subtle",
                    "case_type": gt["type"]}
            hits_o = [_hit(_usable(r, min_conf), fault, False) for r in valid]
            hits_s = [_hit(_usable(r, min_conf), fault, True) for r in valid]
            for key, name in tags.items():
                a = agg["overall"] if key == "overall" else groups[(key, name)]
                a["faults"] += 1
                a["runs"] += len(valid)
                a["obj"] += sum(hits_o)
                a["strict"] += sum(hits_s)
                a["pass_obj"] += int(full and all(hits_o))
                a["pass_strict"] += int(full and all(hits_s))
    ctl["by_category"] = dict(ctl["by_category"])
    return {"k": k, "min_confidence": min_conf, "cases_scored": len(scored), "cases_requested": len(case_ids),
            "invalid_runs": invalid, "total_runs": total, "overall": agg["overall"],
            "groups": {f"{k_}={n}": v for (k_, n), v in sorted(groups.items())},
            "controls": ctl, "spurious": spur}


# ------------------------------------------------------------------ printing
def pct(n, d):
    return "n/a" if d == 0 else f"{n}/{d} ({100 * n / d:.1f}%)"


def render(checker, split, res):
    k = res["k"]
    o = res["overall"]
    L = [f"### {checker} on {split} set",
         f"Cases scored {res['cases_scored']}/{res['cases_requested']}; runs {res['total_runs']} "
         f"({res['invalid_runs']} invalid); k={k}; min confidence = {res['min_confidence']}", "",
         f"| Fault group | Faults | Detected (object) | Detected (object+category) | pass^{k} (object) | pass^{k} (strict) |",
         "|---|---|---|---|---|---|"]
    rows = [("OVERALL", o)] + list(res["groups"].items())
    for name, a in rows:
        L.append(f"| {name} | {a['faults']} | {pct(a['obj'], a['runs'])} | {pct(a['strict'], a['runs'])} | "
                 f"{pct(a['pass_obj'], a['faults'])} | {pct(a['pass_strict'], a['faults'])} |")
    c, s = res["controls"], res["spurious"]
    L += ["", f"Clean controls ({c['cases']}): {c['findings']} findings over {c['runs']} runs = "
              f"{c['findings'] / c['runs']:.2f} false alarms per control run; " if c["runs"] else
          f"Clean controls ({c['cases']}): no valid runs; ",
          ]
    if c["runs"]:
        L[-1] += (f"runs with zero findings {pct(c['clean_runs'], c['runs'])}; "
                  f"controls clean in all {k} runs {pct(c['pass_clean'], c['cases'])}.")
        if c["by_category"]:
            L.append(f"False-alarm categories: {c['by_category']}")
    if s["fault_case_runs"]:
        L.append(f"Findings on fault cases matching no planted fault: {s['findings']} over "
                 f"{s['fault_case_runs']} case-runs = {s['findings'] / s['fault_case_runs']:.2f} per case-run (informational).")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checker", action="append", required=True)
    ap.add_argument("--split", default="both", choices=["development", "held_out", "both"])
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--min-confidence", default="low", choices=list(CONF))
    ap.add_argument("--findings", default=str(ROOT / "results" / "findings"))
    ap.add_argument("--json")
    a = ap.parse_args()
    gt = json.loads((ROOT / "cases" / "ground_truth.json").read_text())["cases"]
    sp = json.loads((ROOT / "cases" / "split.json").read_text())
    splits = ["development", "held_out"] if a.split == "both" else [a.split]
    out = {}
    for checker in a.checker:
        for s in splits:
            ids = sp[s]
            res = score_checker(gt, load_runs(a.findings, checker, ids, a.k), a.k, ids, a.min_confidence)
            out[f"{checker}/{s}"] = res
            print(render(checker, s, res))
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
