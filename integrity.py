#!/usr/bin/env python3
"""Structural integrity checks for the stand-in ServiceNow-style configuration.

These checks only look at internal consistency (references, ranges, counts, traceability).
They do not judge whether values are *right* against the requirements.

Usage:  python3 integrity.py [config.yaml] [requirements.yaml]
Output: {"findings": [...]} as JSON; exit status 1 if any finding.

Design notes
- Faults that involve a pair of objects (tier gap/overlap, SLA ordering, duplicate order,
  two fallbacks) produce one finding per involved object.
- A check for something missing reports the id the missing object would have had.
- Business-rule order ties are deliberately NOT checked here (they are a semantic fault
  class in the benchmark); duplicate order is checked for assignment rules only.
"""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

OBJECT_TYPES = ("approval_rules", "slas", "acls", "assignment_rules", "business_rules")
REQUIRED_RESOLUTION = ["P1", "P2", "P3", "P4", "P5"]
REQUIRED_RESPONSE = ["P1", "P2"]
FALLBACK_TABLE = "incident"

CHECK_NAMES = [
    "duplicate_id", "unknown_table", "unknown_field", "unknown_role", "unknown_group",
    "tier_gap", "tier_overlap", "missing_sla", "sla_ordering", "fallback_count",
    "duplicate_order", "inactive_required", "requirement_dangling", "unrequired_object",
]

BASE = Path(__file__).parent


def load_yaml(path):
    with open(path) as f:
        return yaml.safe_load(f)


def load_baseline():
    return (load_yaml(BASE / "baseline" / "config.yaml"),
            load_yaml(BASE / "baseline" / "requirements.yaml"))


def iter_objects(cfg):
    for t in OBJECT_TYPES:
        for o in cfg.get(t) or []:
            yield t, o


def object_ids(cfg):
    return {o.get("id") for _, o in iter_objects(cfg)}


def _f(check, obj, category, explanation):
    return {"object": obj, "category": category, "explanation": explanation,
            "confidence": "high", "check": check}


def _cond_field(cond):
    return cond.get("field") if isinstance(cond, dict) else None


def iter_refs(cfg):
    """Yield (kind, object_id, value, table) for every table/field/role/group reference."""
    for _, o in iter_objects(cfg):
        oid, table = o.get("id"), o.get("table")
        yield ("table", oid, table, None)
        for r in (o.get("roles") or []) + (o.get("approvers") or []):
            yield ("role", oid, r, table)
        action = o.get("action") if isinstance(o.get("action"), dict) else {}
        if o.get("group"):
            yield ("group", oid, o["group"], table)
        if action.get("group"):
            yield ("group", oid, action["group"], table)
        fields = [o.get("field"), _cond_field(o.get("condition")), action.get("field")]
        fields += list(action.get("inputs") or [])
        for fld in fields:
            if fld:
                yield ("field", oid, fld, table)


def _table_fields(cfg):
    return {t["id"]: {f["name"] for f in t.get("fields") or []} for t in cfg.get("tables") or []}


def check_duplicate_id(cfg, reqs):
    out = []
    counts = Counter(o.get("id") for _, o in iter_objects(cfg))
    for oid, n in counts.items():
        if n > 1:
            out.append(_f("duplicate_id", oid, "conflict", f"Object id '{oid}' is used {n} times."))
    for key in ("roles", "groups", "tables"):
        for rid, n in Counter(x.get("id") for x in cfg.get(key) or []).items():
            if n > 1:
                out.append(_f("duplicate_id", rid, "conflict", f"{key[:-1].capitalize()} id '{rid}' is used {n} times."))
    return out


def check_unknown_table(cfg, reqs):
    known = set(_table_fields(cfg))
    return [_f("unknown_table", oid, "dangling_reference", f"Table '{v}' is not defined.")
            for k, oid, v, _ in iter_refs(cfg) if k == "table" and v not in known]


def check_unknown_field(cfg, reqs):
    tf = _table_fields(cfg)
    return [_f("unknown_field", oid, "dangling_reference", f"Field '{v}' does not exist on table '{t}'.")
            for k, oid, v, t in iter_refs(cfg) if k == "field" and t in tf and v not in tf[t]]


def check_unknown_role(cfg, reqs):
    known = {r["id"] for r in cfg.get("roles") or []}
    return [_f("unknown_role", oid, "dangling_reference", f"Role '{v}' is not defined.")
            for k, oid, v, _ in iter_refs(cfg) if k == "role" and v not in known]


def check_unknown_group(cfg, reqs):
    known = {g["id"] for g in cfg.get("groups") or []}
    return [_f("unknown_group", oid, "dangling_reference", f"Group '{v}' is not defined.")
            for k, oid, v, _ in iter_refs(cfg) if k == "group" and v not in known]


def check_tiers(cfg, reqs):
    """Approval tiers must cover amounts contiguously from 0 with no gaps or overlaps."""
    tiers = [o for o in cfg.get("approval_rules") or []
             if o.get("type") == "tier" and o.get("active", True) and o.get("min_amount") is not None]
    tiers.sort(key=lambda o: o["min_amount"])
    out = []
    if not tiers:
        return out
    if tiers[0]["min_amount"] != 0:
        out.append(_f("tier_gap", tiers[0]["id"], "missing",
                      f"Lowest tier starts at {tiers[0]['min_amount']}, so amounts below it have no tier."))
    for a, b in zip(tiers, tiers[1:]):
        amax = math.inf if a.get("max_amount") is None else a["max_amount"]
        if b["min_amount"] > amax:
            msg = f"Gap: amounts from {amax} to {b['min_amount']} fall between '{a['id']}' and '{b['id']}'."
            out += [_f("tier_gap", x, "missing", msg) for x in (a["id"], b["id"])]
        elif b["min_amount"] < amax:
            msg = f"Overlap: '{a['id']}' reaches {amax} but '{b['id']}' starts at {b['min_amount']}."
            out += [_f("tier_overlap", x, "conflict", msg) for x in (a["id"], b["id"])]
    if tiers[-1].get("max_amount") is not None:
        out.append(_f("tier_gap", tiers[-1]["id"], "missing",
                      f"Highest tier ends at {tiers[-1]['max_amount']}; larger amounts have no tier."))
    return out


def check_missing_sla(cfg, reqs):
    have = {(o.get("type"), o.get("priority"), o.get("table")) for o in cfg.get("slas") or []}
    out = []
    for p in REQUIRED_RESOLUTION:
        if ("resolution", p, "incident") not in have:
            out.append(_f("missing_sla", f"sla_resolution_{p.lower()}", "missing", f"No resolution SLA for {p} incidents."))
    for p in REQUIRED_RESPONSE:
        if ("response", p, "incident") not in have:
            out.append(_f("missing_sla", f"sla_response_{p.lower()}", "missing", f"No response SLA for {p} incidents."))
    if not any(t == "fulfillment" and tb == "procurement_request" for t, _, tb in have):
        out.append(_f("missing_sla", "sla_fulfillment_procurement", "missing", "No procurement fulfillment SLA."))
    return out


def check_sla_ordering(cfg, reqs):
    """Targets must not get shorter as the priority number rises (P1 is most urgent)."""
    out = []
    for typ in ("resolution", "response"):
        slas = [o for o in cfg.get("slas") or [] if o.get("type") == typ and o.get("table") == "incident"
                and isinstance(o.get("priority"), str) and o.get("target_minutes") is not None]
        slas.sort(key=lambda o: int(o["priority"][1:]))
        for a, b in zip(slas, slas[1:]):
            if b["target_minutes"] < a["target_minutes"]:
                msg = (f"{typ} target for {b['priority']} ({b['target_minutes']} min) is shorter than for "
                       f"{a['priority']} ({a['target_minutes']} min).")
                out += [_f("sla_ordering", x["id"], "wrong_value", msg) for x in (a, b)]
    return out


def check_fallback_count(cfg, reqs):
    fbs = [o for o in cfg.get("assignment_rules") or [] if o.get("table") == FALLBACK_TABLE and o.get("fallback")]
    if len(fbs) == 1:
        return []
    if not fbs:
        return [_f("fallback_count", "asg_fallback", "missing", "No fallback assignment rule for incidents.")]
    return [_f("fallback_count", o["id"], "conflict", f"{len(fbs)} fallback assignment rules exist; exactly one is required.")
            for o in fbs]


def check_duplicate_order(cfg, reqs):
    groups = defaultdict(list)
    for o in cfg.get("assignment_rules") or []:
        if o.get("active", True):
            groups[(o.get("table"), o.get("order"))].append(o["id"])
    out = []
    for (table, order), ids in groups.items():
        if len(ids) > 1:
            out += [_f("duplicate_order", i, "conflict",
                       f"Assignment rules {ids} on '{table}' share order {order}; first match is ambiguous.") for i in ids]
    return out


def _required_ids(reqs):
    return {i for r in reqs.get("requirements") or [] for i in r.get("implemented_by") or []}


def check_inactive_required(cfg, reqs):
    req = _required_ids(reqs)
    return [_f("inactive_required", o.get("id"), "unreachable", "Object is required by a requirement but is inactive.")
            for _, o in iter_objects(cfg) if o.get("id") in req and o.get("active") is False]


def check_requirement_dangling(cfg, reqs):
    ids = object_ids(cfg)
    return [_f("requirement_dangling", i, "dangling_reference", f"{r['id']} points to '{i}', which does not exist.")
            for r in reqs.get("requirements") or [] for i in r.get("implemented_by") or [] if i not in ids]


def check_unrequired_object(cfg, reqs):
    req = _required_ids(reqs)
    return [_f("unrequired_object", o.get("id"), "missing", "No requirement traces to this object.")
            for _, o in iter_objects(cfg) if o.get("id") not in req]


CHECKS = [check_duplicate_id, check_unknown_table, check_unknown_field, check_unknown_role,
          check_unknown_group, check_tiers, check_missing_sla, check_sla_ordering,
          check_fallback_count, check_duplicate_order, check_inactive_required,
          check_requirement_dangling, check_unrequired_object]


def run_all(cfg, reqs):
    findings = []
    for fn in CHECKS:
        findings += fn(cfg, reqs)
    return sorted(findings, key=lambda f: (f["check"], str(f["object"])))


def main(argv):
    cfg_path = argv[1] if len(argv) > 1 else BASE / "baseline" / "config.yaml"
    req_path = argv[2] if len(argv) > 2 else BASE / "baseline" / "requirements.yaml"
    findings = run_all(load_yaml(cfg_path), load_yaml(req_path))
    print(json.dumps({"findings": findings}, indent=2))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
