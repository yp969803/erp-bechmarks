#!/usr/bin/env python3
"""Deterministic linter: integrity.py checks plus a few best-practice rules.

Output: {"findings": [{"object", "category", "explanation", "confidence"}]}

Caveat for anyone reading results: the best-practice rules below were written by the benchmark
author AFTER designing the fault catalog, so they are not blind. They are a plausible but
optimistic stand-in for a generic linter. They were not tuned on the held-out cases.

This checker reads the config plus the shared baseline requirements file (needed for the
traceability checks it inherits from integrity.py).

Usage: python3 checkers/rules.py case.yaml
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import integrity  # noqa: E402

NAME = "rules"


def _finding(obj, category, explanation, confidence):
    return {"object": obj, "category": category, "explanation": explanation, "confidence": confidence}


def _choices(cfg):
    return {(t["id"], f["name"]): [str(c) for c in f.get("choices", [])]
            for t in cfg["tables"] for f in t["fields"] if f.get("type") == "choice"}


def bp_broad_field_acl(cfg):
    out = []
    for a in cfg["acls"]:
        if a.get("field") and a.get("active", True) and len(a.get("roles") or []) > 1:
            out.append(_finding(a["id"], "over_permissive",
                                f"Field-level ACL on '{a['field']}' grants {len(a['roles'])} roles {a['roles']}; "
                                "sensitive fields should be limited to the narrowest role.", "medium"))
    return out


def bp_never_matching_condition(cfg):
    choices, out = _choices(cfg), []
    for t in integrity.OBJECT_TYPES:
        for o in cfg[t]:
            c = o.get("condition")
            if not isinstance(c, dict) or (o.get("table"), c.get("field")) not in choices:
                continue
            valid = choices[(o["table"], c["field"])]
            vals = c["value"] if isinstance(c["value"], list) else [c["value"]]
            bad = [v for v in vals if str(v) not in valid]
            if c.get("op") in ("eq", "in") and bad:
                never = len(bad) == len(vals)
                out.append(_finding(o["id"], "unreachable",
                                    f"Condition on '{c['field']}' uses {bad}, not in the field's choices {valid}"
                                    + ("; the condition can never match." if never else "; part of it can never match."),
                                    "high" if never else "low"))
    return out


def bp_catch_all_shadows(cfg):
    out, by_table = [], defaultdict(list)
    for r in cfg["assignment_rules"]:
        if r.get("active", True):
            by_table[r["table"]].append(r)
    for table, rules in by_table.items():
        rules.sort(key=lambda r: r["order"])
        for i, r in enumerate(rules):
            if r.get("condition") is None and rules[i + 1:]:
                later = [x["id"] for x in rules[i + 1:]]
                msg = f"Catch-all rule '{r['id']}' (order {r['order']}) runs before {later}, which can never be reached."
                out += [_finding(x, "unreachable", msg, "high") for x in [r["id"]] + later]
    return out


def bp_business_rule_order_tie(cfg):
    groups = defaultdict(list)
    for b in cfg["business_rules"]:
        if b.get("active", True):
            groups[(b["table"], b["when"], b["order"])].append(b["id"])
    return [_finding(i, "conflict", f"Business rules {ids} on '{t}' run '{w}' with the same order {o}; "
                                    "execution order is undefined.", "medium")
            for (t, w, o), ids in groups.items() if len(ids) > 1 for i in ids]


def bp_approval_without_approvers(cfg):
    return [_finding(a["id"], "missing", "Approval rule is active, not auto-approve, and lists no approvers.", "high")
            for a in cfg["approval_rules"]
            if a.get("active", True) and not a.get("auto_approve") and not a.get("approvers")]


def bp_escalation_chain(cfg):
    tiers = sorted((a for a in cfg["approval_rules"] if a.get("type") == "tier" and a.get("active", True)),
                   key=lambda a: a["min_amount"])
    out = []
    for lo, hi in zip(tiers, tiers[1:]):
        A, B = lo.get("approvers") or [], hi.get("approvers") or []
        if B[:len(A)] != A:
            msg = f"Approvers of '{hi['id']}' {B} do not start with those of the lower tier '{lo['id']}' {A}."
            out += [_finding(x["id"], "wrong_value", msg, "medium") for x in (lo, hi)]
        elif len(B) <= len(A):
            msg = f"Higher tier '{hi['id']}' adds no approver beyond lower tier '{lo['id']}'."
            out += [_finding(x["id"], "missing", msg, "medium") for x in (lo, hi)]
    return out


def bp_priority_matrix(cfg):
    choices, out = _choices(cfg), []
    for b in cfg["business_rules"]:
        act = b.get("action") or {}
        if act.get("type") != "compute_field" or not isinstance(act.get("matrix"), dict):
            continue
        produced = set(act["matrix"].values())
        for v in choices.get((b["table"], act["field"]), []):
            if v not in produced:
                out.append(_finding(b["id"], "unreachable",
                                    f"The matrix never produces {act['field']} value '{v}'.", "medium"))
        cells = {tuple(int(x) for x in k.split("-")): int(str(p)[1:]) for k, p in act["matrix"].items()}
        for (i, j), p in cells.items():
            for nxt in ((i + 1, j), (i, j + 1)):
                if nxt in cells and cells[nxt] < p:
                    out.append(_finding(b["id"], "wrong_value",
                                        f"Matrix cell {i}-{j} gives P{p} but cell {nxt[0]}-{nxt[1]} gives a more "
                                        f"urgent P{cells[nxt]}.", "medium"))
    return out


BEST_PRACTICE = [bp_broad_field_acl, bp_never_matching_condition, bp_catch_all_shadows,
                 bp_business_rule_order_tie, bp_approval_without_approvers, bp_escalation_chain,
                 bp_priority_matrix]


def check(cfg, reqs):
    findings = [_finding(f["object"], f["category"], f["explanation"], f["confidence"])
                for f in integrity.run_all(cfg, reqs)]
    for rule in BEST_PRACTICE:
        findings += rule(cfg)
    return {"findings": findings}


def run(case_path):
    """Runner entry point: one case file in, one result dict out."""
    _, reqs = integrity.load_baseline()
    return check(integrity.load_yaml(case_path), reqs)


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), indent=2))
