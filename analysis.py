#!/usr/bin/env python3
"""Extra analyses that put the scorer's detection numbers in context.

per_fault_table:   detection per planted fault in its single-fault case (k runs).
cross_case_hit_rate: a chance-level check. Object-level matching credits any finding that names a target
    object, so a chatty checker could score by accident. For each planted fault we ask how often findings from
    OTHER cases of the same split (cases with no fault touching the same target objects) name that fault's
    targets anyway. A detection rate not clearly above this is not evidence of detection.
verbosity:         mean findings per run on fault cases and on controls.
"""
from collections import defaultdict

import score


def runs_valid(runs, cid):
    return [r for r in runs.get(cid, []) if not r.get("invalid")]


def per_fault_table(gt_cases, runs, case_ids, min_conf="low"):
    """[(fault_id, name, kind, category, case_id, hits_obj, hits_strict, valid_runs)] for single-fault cases."""
    rows = []
    for cid in case_ids:
        g = gt_cases[cid]
        if g["type"] != "single" or cid not in runs:
            continue
        f = g["faults"][0]
        valid = runs_valid(runs, cid)
        use = [score._usable(r, min_conf) for r in valid]
        rows.append((f["id"], f["name"], f["kind"], f["category"], cid,
                     sum(score._hit(u, f, False) for u in use), sum(score._hit(u, f, True) for u in use), len(valid)))
    return sorted(rows)


def cross_case_hit_rate(gt_cases, runs, case_ids, min_conf="low"):
    """Return (hits, trials): per (fault, other-case run) pairs where the other case has no fault whose targets
    overlap this fault's targets, count runs with any finding naming one of this fault's targets."""
    hits = trials = 0
    for cid in case_ids:
        if cid not in runs:
            continue
        for f in gt_cases[cid]["faults"]:
            tg = set(f["targets"])
            for other in case_ids:
                if other == cid or other not in runs:
                    continue
                if any(tg & set(o["targets"]) for o in gt_cases[other]["faults"]):
                    continue
                for r in runs_valid(runs, other):
                    trials += 1
                    hits += any(x["object"] in tg for x in score._usable(r, min_conf))
    return hits, trials


def verbosity(gt_cases, runs, case_ids, min_conf="low"):
    acc = defaultdict(lambda: [0, 0])
    for cid in case_ids:
        if cid not in runs:
            continue
        kind = "control" if gt_cases[cid]["type"] == "control" else "fault"
        for r in runs_valid(runs, cid):
            acc[kind][0] += len(score._usable(r, min_conf))
            acc[kind][1] += 1
    return {k: (v[0] / v[1] if v[1] else None, v[1]) for k, v in acc.items()}
