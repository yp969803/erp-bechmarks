#!/usr/bin/env python3
"""Injector: build benchmark cases from the baseline and the fault catalog.

Writes   cases/case_XX.yaml      one configuration per case (config only; no labels)
         cases/ground_truth.json answer key (never shown to any checker)
         cases/split.json        development / held-out split

Case types: single (one per catalog fault), multi (2-4 non-colliding faults), control (no fault;
benign rewording only). Case numbers are shuffled so the number does not reveal the type.
Every case is verified before writing: each fault's patch is visible, only the objects the
faults touch differ from the baseline, and integrity.py fires exactly the expected checks.

Usage: python3 generate.py [--seed 42] [--out cases]
"""
import argparse
import copy
import hashlib
import json
import random
import shutil
from pathlib import Path

import yaml

import integrity
import patching

ROOT = Path(__file__).parent
DEFAULT_SEED = 42
N_MULTI_PER_SIZE = 4          # 4 mixes each of 2, 3 and 4 faults
N_CONTROLS = 10
HELD_OUT = {"single_structural": 2, "single_semantic": 4, "multi": 3, "control": 3}
HEADER = "# STAND-IN configuration case (simplified; not a real ServiceNow export)\n"
NAME_TAGS = ["rev A", "v2", "final", "migrated", "reviewed"]


# ---------------------------------------------------------------- helpers
def load_catalog():
    return integrity.load_yaml(ROOT / "faults" / "catalog.yaml")["faults"]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def canonical(cfg):
    """Sort the five object lists by id so list position never hints at a planted fault."""
    cfg = copy.deepcopy(cfg)
    for t in integrity.OBJECT_TYPES:
        cfg[t] = sorted(cfg[t], key=lambda o: str(o.get("id")))
    return cfg


def snapshot(doc):
    """Flatten a document to {(list_key, id): object}; non-list top-level keys keyed by name."""
    snap = {}
    for key, val in doc.items():
        if isinstance(val, list):
            for item in val:
                snap[(key, item.get("id") if isinstance(item, dict) else None)] = item
        else:
            snap[(key, None)] = val
    return snap


def changed_ids(base, case):
    """Ids (or top-level key names) whose content differs between two documents."""
    a, b = snapshot(base), snapshot(case)
    return {k[1] or k[0] for k in set(a) | set(b) if a.get(k, "<absent>") != b.get(k, "<absent>")}


def apply_faults(cfg, reqs, faults):
    for f in faults:
        cfg, reqs = patching.apply_patch(cfg, reqs, f["patch"])
    return cfg, reqs


def verify_fault_case(base_cfg, base_reqs, case_cfg, case_reqs, faults):
    """Return a list of problems (empty = case is valid)."""
    problems = []
    for f in faults:
        for op in f["patch"]:
            if not patching.op_applied(case_cfg, case_reqs, op):
                problems.append(f"{f['id']}: patch op not present: {op}")
    touched = set().union(*(patching.touched_ids(f["patch"]) for f in faults)) if faults else set()
    diff = changed_ids(base_cfg, case_cfg) | changed_ids(base_reqs, case_reqs)
    if diff - touched:
        problems.append(f"unrelated objects changed: {sorted(diff - touched)}")
    if touched - diff:
        problems.append(f"touched objects not actually changed: {sorted(touched - diff)}")
    fired = {x["check"] for x in integrity.run_all(case_cfg, case_reqs)}
    expected = {c for f in faults for c in f["integrity_checks"]}
    if fired != expected:
        problems.append(f"integrity checks fired {sorted(fired)}, expected {sorted(expected)}")
    return problems


def _strip(o):
    return {k: v for k, v in o.items() if k not in ("name", "order")}


def _ranks(cfg, key, group_by):
    groups = {}
    for o in cfg[key]:
        groups.setdefault(tuple(o.get(g) for g in group_by), []).append(o)
    return {k: [o["id"] for o in sorted(v, key=lambda o: o["order"])] for k, v in groups.items()}


def verify_control_case(base_cfg, base_reqs, case_cfg, case_reqs):
    """A control may differ from baseline only by object names, uniformly scaled orders, and
    extra unused roles/groups."""
    problems = []
    for t in integrity.OBJECT_TYPES:
        a = {o["id"]: _strip(o) for o in base_cfg[t]}
        b = {o["id"]: _strip(o) for o in case_cfg[t]}
        if a != b:
            problems.append(f"{t}: content differs beyond name/order")
    for key, group_by in (("assignment_rules", ["table"]), ("business_rules", ["table", "when"])):
        if _ranks(base_cfg, key, group_by) != _ranks(case_cfg, key, group_by):
            problems.append(f"{key}: relative order changed")
    if base_cfg["tables"] != case_cfg["tables"]:
        problems.append("tables changed")
    for key in ("roles", "groups"):
        if any(x not in case_cfg[key] for x in base_cfg[key]):
            problems.append(f"{key}: baseline entries lost")
    if base_reqs != case_reqs:
        problems.append("requirements changed")
    if integrity.run_all(case_cfg, case_reqs):
        problems.append("integrity.py flags a control")
    return problems


def make_control(base_cfg, idx, rng):
    cfg = copy.deepcopy(base_cfg)
    if idx == 0:
        return cfg, {"kind": "identical copy of baseline"}
    scale = rng.choice([2, 5, 10])
    tag = rng.choice(NAME_TAGS)
    extra = rng.random() < 0.5
    for t in integrity.OBJECT_TYPES:
        for o in cfg[t]:
            o["name"] = f"{o['name']} ({tag})"
            if "order" in o:
                o["order"] *= scale
    if extra:
        cfg["roles"].append({"id": "readonly_auditor", "name": "Read-only auditor"})
        cfg["groups"].append({"id": "change_advisory", "name": "Change Advisory Board"})
    return cfg, {"kind": "benign rewording", "name_tag": tag, "order_scale": scale, "extra_unused_role_group": extra}


# ---------------------------------------------------------------- case building
def build_cases(seed=DEFAULT_SEED):
    base_cfg, base_reqs = integrity.load_baseline()
    catalog = load_catalog()
    rng = random.Random(seed)
    specs = []   # (type, faults, control_info)

    for f in catalog:
        specs.append(("single", [f], None))

    seen, rejected = set(), 0
    for size in (2, 3, 4):
        made = 0
        while made < N_MULTI_PER_SIZE:
            faults = sorted(rng.sample(catalog, size), key=lambda f: f["id"])
            key = tuple(f["id"] for f in faults)
            targets = [set(f["targets"]) | patching.touched_ids(f["patch"]) for f in faults]
            if key in seen or any(targets[i] & targets[j] for i in range(size) for j in range(i)):
                continue
            cfg, reqs = apply_faults(base_cfg, base_reqs, faults)
            if verify_fault_case(base_cfg, base_reqs, cfg, reqs, faults):
                rejected += 1
                continue
            seen.add(key)
            specs.append(("multi", faults, None))
            made += 1

    for i in range(N_CONTROLS):
        specs.append(("control", [], i))

    rng.shuffle(specs)
    cases = {}
    for n, (ctype, faults, ctl) in enumerate(specs, start=1):
        cid = f"case_{n:02d}"
        if ctype == "control":
            cfg, info = make_control(base_cfg, ctl, rng)
            reqs = copy.deepcopy(base_reqs)
            problems = verify_control_case(base_cfg, base_reqs, cfg, reqs)
        else:
            info = None
            cfg, reqs = apply_faults(base_cfg, base_reqs, faults)
            problems = verify_fault_case(base_cfg, base_reqs, cfg, reqs, faults)
        if problems:
            raise RuntimeError(f"{cid} ({ctype}) failed verification: {problems}")
        if reqs != base_reqs:
            raise RuntimeError(f"{cid}: requirements differ from baseline; checkers share baseline requirements")
        cases[cid] = {"type": ctype, "config": canonical(cfg), "faults": faults, "info": info}
    return cases, {"multi_candidates_rejected": rejected}


def make_split(cases, seed=DEFAULT_SEED):
    rng = random.Random(seed + 1)
    def group(pred):
        return sorted(c for c, v in cases.items() if pred(v))
    strata = {
        "single_structural": group(lambda v: v["type"] == "single" and v["faults"][0]["kind"] == "structural"),
        "single_semantic": group(lambda v: v["type"] == "single" and v["faults"][0]["kind"] == "semantic"),
        "multi": group(lambda v: v["type"] == "multi"),
        "control": group(lambda v: v["type"] == "control"),
    }
    held = sorted(c for k, n in HELD_OUT.items() for c in rng.sample(strata[k], n))
    dev = sorted(set(cases) - set(held))
    return {"seed": seed, "held_out_per_stratum": HELD_OUT, "development": dev, "held_out": held}


def ground_truth(cases, split, seed, extra):
    held = set(split["held_out"])
    out = {}
    for cid, c in cases.items():
        entry = {
            "type": c["type"],
            "split": "held_out" if cid in held else "development",
            "faults": [{k: f[k] for k in ("id", "name", "category", "kind", "severity", "subtle", "targets", "violates")}
                       for f in c["faults"]],
            "expected_integrity_checks": sorted({x for f in c["faults"] for x in f["integrity_checks"]}),
        }
        if c["info"] is not None:
            entry["control_transform"] = c["info"]
        out[cid] = entry
    return {"meta": {"seed": seed, "n_cases": len(out),
                     "baseline_config_sha256_16": sha(ROOT / "baseline" / "config.yaml"),
                     "catalog_sha256_16": sha(ROOT / "faults" / "catalog.yaml"),
                     "note": "Stand-in configuration. Answer key: never include in any checker input.", **extra},
            "cases": out}


def write_all(out_dir, seed=DEFAULT_SEED):
    out = Path(out_dir)
    cases, extra = build_cases(seed)
    split = make_split(cases, seed)
    if out.exists():
        for p in out.glob("case_*.yaml"):
            p.unlink()
    out.mkdir(parents=True, exist_ok=True)
    for cid, c in cases.items():
        (out / f"{cid}.yaml").write_text(HEADER + yaml.safe_dump(c["config"], sort_keys=False, width=100))
    (out / "ground_truth.json").write_text(json.dumps(ground_truth(cases, split, seed, extra), indent=2) + "\n")
    (out / "split.json").write_text(json.dumps(split, indent=2) + "\n")
    return cases, split


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--out", default=str(ROOT / "cases"))
    a = ap.parse_args()
    cases, split = write_all(a.out, a.seed)
    types = {}
    for c in cases.values():
        types[c["type"]] = types.get(c["type"], 0) + 1
    print(f"wrote {len(cases)} cases to {a.out}: {types}")
    print(f"development {len(split['development'])}, held out {len(split['held_out'])}")


if __name__ == "__main__":
    main()
