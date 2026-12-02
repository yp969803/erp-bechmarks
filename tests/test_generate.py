"""Injector tests: each fault is actually present, nothing unrelated changed, split and labels are sound.

Run:  python3 -m unittest discover -s tests -v
"""
import copy
import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import generate  # noqa: E402
import integrity  # noqa: E402
import patching  # noqa: E402

CFG, REQS = integrity.load_baseline()
CATALOG = {f["id"]: f for f in generate.load_catalog()}
_TMP = tempfile.TemporaryDirectory()
generate.write_all(_TMP.name)
OUT = Path(_TMP.name)
GT = json.loads((OUT / "ground_truth.json").read_text())
SPLIT = json.loads((OUT / "split.json").read_text())
CASES = GT["cases"]


def load_case(cid):
    return integrity.load_yaml(OUT / f"{cid}.yaml")


def tearDownModule():
    _TMP.cleanup()


class TestComposition(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(GT["meta"]["n_cases"], 47)
        self.assertEqual(Counter(c["type"] for c in CASES.values()), {"single": 25, "multi": 12, "control": 10})
        self.assertEqual(sorted(p.name for p in OUT.glob("case_*.yaml")), [f"case_{i:02d}.yaml" for i in range(1, 48)])

    def test_every_fault_has_one_single_case(self):
        singles = [c["faults"][0]["id"] for c in CASES.values() if c["type"] == "single"]
        self.assertEqual(sorted(singles), sorted(CATALOG))

    def test_mix_sizes_and_no_overlap(self):
        sizes = Counter(len(c["faults"]) for c in CASES.values() if c["type"] == "multi")
        self.assertEqual(sizes, {2: 4, 3: 4, 4: 4})
        for cid, c in CASES.items():
            if c["type"] != "multi":
                continue
            seen = set()
            for f in c["faults"]:
                objs = set(f["targets"]) | patching.touched_ids(CATALOG[f["id"]]["patch"])
                self.assertFalse(seen & objs, f"{cid}: faults collide on {seen & objs}")
                seen |= objs

    def test_controls_have_no_faults(self):
        for c in CASES.values():
            if c["type"] == "control":
                self.assertEqual(c["faults"], [])
                self.assertEqual(c["expected_integrity_checks"], [])

    def test_deterministic_and_committed_cases_in_sync(self):
        with tempfile.TemporaryDirectory() as d:
            generate.write_all(d)
            for name in ["ground_truth.json", "split.json"] + [f"case_{i:02d}.yaml" for i in range(1, 48)]:
                self.assertEqual((Path(d) / name).read_bytes(), (OUT / name).read_bytes(), name)
            committed = ROOT / "cases"
            if committed.exists():
                for p in Path(d).iterdir():
                    self.assertEqual(p.read_bytes(), (committed / p.name).read_bytes(),
                                     f"cases/{p.name} is stale; rerun python3 generate.py")


class TestInjection(unittest.TestCase):
    def test_faults_present_and_nothing_else_changed(self):
        for cid, gt in CASES.items():
            if gt["type"] == "control":
                continue
            with self.subTest(case=cid):
                cfg = load_case(cid)
                faults = [CATALOG[f["id"]] for f in gt["faults"]]
                for f in faults:
                    for op in f["patch"]:
                        self.assertTrue(patching.op_applied(cfg, REQS, op), f"{f['id']} missing: {op}")
                touched = set().union(*(patching.touched_ids(f["patch"]) for f in faults))
                self.assertEqual(generate.changed_ids(generate.canonical(CFG), cfg), touched)

    def test_integrity_matches_ground_truth_checks(self):
        for cid, gt in CASES.items():
            with self.subTest(case=cid):
                fired = sorted({x["check"] for x in integrity.run_all(load_case(cid), REQS)})
                self.assertEqual(fired, gt["expected_integrity_checks"])

    def test_semantic_only_cases_are_integrity_clean(self):
        n = 0
        for cid, gt in CASES.items():
            if gt["faults"] and all(f["kind"] == "semantic" for f in gt["faults"]):
                n += 1
                self.assertEqual(integrity.run_all(load_case(cid), REQS), [], cid)
        self.assertGreater(n, 0)

    def test_controls_differ_only_benignly(self):
        for cid, gt in CASES.items():
            if gt["type"] == "control":
                self.assertEqual(generate.verify_control_case(CFG, REQS, load_case(cid), REQS), [], cid)

    def test_object_lists_sorted_by_id(self):
        for cid in CASES:
            cfg = load_case(cid)
            for t in integrity.OBJECT_TYPES:
                ids = [o["id"] for o in cfg[t]]
                self.assertEqual(ids, sorted(ids), f"{cid}:{t}")


class TestVerifiersCatchProblems(unittest.TestCase):
    """The verification functions themselves must reject bad cases."""

    def setUp(self):
        self.f = CATALOG["F13"]
        self.cfg, self.reqs = patching.apply_patch(CFG, REQS, self.f["patch"])

    def test_good_case_passes(self):
        self.assertEqual(generate.verify_fault_case(CFG, REQS, self.cfg, self.reqs, [self.f]), [])

    def test_fault_not_applied_is_caught(self):
        problems = generate.verify_fault_case(CFG, REQS, copy.deepcopy(CFG), self.reqs, [self.f])
        self.assertTrue(any("patch op not present" in p for p in problems))

    def test_unrelated_change_is_caught(self):
        cfg = copy.deepcopy(self.cfg)
        next(s for s in cfg["slas"] if s["id"] == "sla_response_p2")["target_minutes"] = 61
        problems = generate.verify_fault_case(CFG, REQS, cfg, self.reqs, [self.f])
        self.assertTrue(any("unrelated objects changed" in p and "sla_response_p2" in p for p in problems))

    def test_wrong_integrity_expectation_is_caught(self):
        cfg, reqs = patching.apply_patch(CFG, REQS, CATALOG["F02"]["patch"])
        bad = dict(CATALOG["F02"], integrity_checks=[])
        self.assertTrue(generate.verify_fault_case(CFG, REQS, cfg, reqs, [bad]))

    def test_bad_control_is_caught(self):
        cfg = copy.deepcopy(CFG)
        next(a for a in cfg["acls"] if a["id"] == "acl_proc_bank_read")["roles"].append("admin")
        self.assertTrue(generate.verify_control_case(CFG, REQS, cfg, REQS))
        cfg2 = copy.deepcopy(CFG)
        next(a for a in cfg2["assignment_rules"] if a["id"] == "asg_network")["order"] = 25
        self.assertTrue(generate.verify_control_case(CFG, REQS, cfg2, REQS))


class TestSplit(unittest.TestCase):
    def test_partition_and_size(self):
        dev, held = set(SPLIT["development"]), set(SPLIT["held_out"])
        self.assertFalse(dev & held)
        self.assertEqual(dev | held, set(CASES))
        self.assertTrue(0.2 <= len(held) / len(CASES) <= 0.3, len(held))
        for cid, c in CASES.items():
            self.assertEqual(c["split"], "held_out" if cid in held else "development")

    def test_held_out_covers_each_type(self):
        held = Counter(CASES[c]["type"] for c in SPLIT["held_out"])
        self.assertEqual(held, {"single": 6, "multi": 3, "control": 3})
        kinds = Counter(CASES[c]["faults"][0]["kind"] for c in SPLIT["held_out"] if CASES[c]["type"] == "single")
        self.assertEqual(kinds, {"structural": 2, "semantic": 4})


class TestNoLeakage(unittest.TestCase):
    def test_case_files_carry_no_labels(self):
        catalog_text = [f["name"].lower() for f in CATALOG.values()] + [f["realistic"].lower() for f in CATALOG.values()]
        for cid in CASES:
            text = (OUT / f"{cid}.yaml").read_text()
            low = text.lower()
            self.assertIsNone(re.search(r"\bF\d\d\b", text), cid)
            for word in ("fault", "seeded", "ground_truth", "catalog", "benchmark", "violates"):
                self.assertNotIn(word, low, f"{cid}: {word}")
            for s in catalog_text:
                self.assertNotIn(s, low, cid)

    def test_case_files_have_baseline_structure_only(self):
        for cid in CASES:
            self.assertEqual(list(load_case(cid)), list(CFG), cid)


if __name__ == "__main__":
    unittest.main()
