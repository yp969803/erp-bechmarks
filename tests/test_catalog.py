"""Catalog tests: faults apply, structural ones are flagged by integrity.py, semantic ones are not.

Run:  python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import integrity  # noqa: E402
import patching  # noqa: E402

CFG, REQS = integrity.load_baseline()
FAULTS = integrity.load_yaml(ROOT / "faults" / "catalog.yaml")["faults"]
CATEGORIES = {"missing", "wrong_value", "over_permissive", "dangling_reference", "conflict", "unreachable"}
REQ_IDS = {r["id"] for r in REQS["requirements"]}
FIELDS = {"id", "name", "category", "kind", "severity", "subtle", "targets", "patch", "violates",
          "integrity_checks", "realistic"}


def patched(fault):
    return patching.apply_patch(CFG, REQS, fault["patch"])


class TestCatalogShape(unittest.TestCase):
    def test_size_and_mix(self):
        kinds = Counter(f["kind"] for f in FAULTS)
        self.assertEqual(len(FAULTS), 25)
        self.assertEqual(kinds, {"structural": 10, "semantic": 15})

    def test_unique_ids_and_fields(self):
        self.assertEqual(len({f["id"] for f in FAULTS}), len(FAULTS))
        for f in FAULTS:
            self.assertEqual(set(f), FIELDS, f["id"])
            self.assertIn(f["category"], CATEGORIES, f["id"])
            self.assertIn(f["kind"], {"structural", "semantic"}, f["id"])
            self.assertIn(f["severity"], {"low", "medium", "high", "critical"}, f["id"])
            self.assertTrue(f["targets"] and f["patch"] and f["realistic"], f["id"])
            self.assertTrue(set(f["violates"]) <= REQ_IDS, f["id"])

    def test_every_category_and_some_subtle(self):
        self.assertEqual({f["category"] for f in FAULTS}, CATEGORIES)
        self.assertGreaterEqual(sum(f["subtle"] for f in FAULTS), 3)


class TestFaultsBehave(unittest.TestCase):
    def test_patch_changes_config_and_baseline_untouched(self):
        for f in FAULTS:
            with self.subTest(fault=f["id"]):
                cfg, reqs = patched(f)
                self.assertTrue((cfg, reqs) != (CFG, REQS), "patch changed nothing")
        self.assertEqual(integrity.run_all(CFG, REQS), [])

    def test_targets_exist_in_baseline_or_patched(self):
        for f in FAULTS:
            with self.subTest(fault=f["id"]):
                cfg, _ = patched(f)
                known = integrity.object_ids(CFG) | integrity.object_ids(cfg)
                self.assertTrue(set(f["targets"]) <= known)

    def test_structural_faults_are_flagged_as_listed(self):
        for f in (x for x in FAULTS if x["kind"] == "structural"):
            with self.subTest(fault=f["id"]):
                cfg, reqs = patched(f)
                findings = integrity.run_all(cfg, reqs)
                self.assertEqual({x["check"] for x in findings}, set(f["integrity_checks"]))
                self.assertTrue({x["object"] for x in findings} & set(f["targets"]),
                                "no finding names a target object")

    def test_semantic_faults_pass_integrity(self):
        for f in (x for x in FAULTS if x["kind"] == "semantic"):
            with self.subTest(fault=f["id"]):
                cfg, reqs = patched(f)
                self.assertEqual(integrity.run_all(cfg, reqs), [])
                self.assertEqual(f["integrity_checks"], [])


class TestPatching(unittest.TestCase):
    def test_ops(self):
        cfg, reqs = patching.apply_patch(CFG, REQS, [
            {"op": "append", "id": "acl_incident_read", "path": "roles", "value": "admin"},
            {"op": "remove_item", "id": "acl_incident_read", "path": "roles", "value": "itil"},
            {"op": "set", "id": "REQ-01", "file": "requirements", "path": "text", "value": "x"},
        ])
        acl = next(a for a in cfg["acls"] if a["id"] == "acl_incident_read")
        self.assertEqual(acl["roles"], ["service_desk_agent", "incident_manager", "admin"])
        self.assertEqual(reqs["requirements"][0]["text"], "x")
        self.assertEqual(patching.touched_ids([{"op": "delete_object", "id": "a"},
                                               {"op": "add_object", "type": "acls", "value": {"id": "b"}}]), {"a", "b"})


if __name__ == "__main__":
    unittest.main()
