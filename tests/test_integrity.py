"""Tests for integrity.py: the baseline is clean, and each check fires when its fault is planted.

Run:  python3 -m unittest discover -s tests -v
"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import integrity  # noqa: E402

CFG, REQS = integrity.load_baseline()


def by_id(cfg, key, oid):
    return next(o for o in cfg[key] if o["id"] == oid)


# --- fault planters: each mutates a deep copy ---------------------------------------------
def p_duplicate_id(c, r):
    c["acls"].append(copy.deepcopy(by_id(c, "acls", "acl_incident_read")))

def p_unknown_table(c, r):
    by_id(c, "acls", "acl_incident_read")["table"] = "incidnt"

def p_unknown_field(c, r):
    by_id(c, "acls", "acl_proc_bank_read")["field"] = "vendor_bank_acct"

def p_unknown_role(c, r):
    by_id(c, "acls", "acl_incident_write")["roles"].append("itil_admin")

def p_unknown_group(c, r):
    by_id(c, "assignment_rules", "asg_network")["group"] = "network_tem"

def p_tier_gap(c, r):
    by_id(c, "approval_rules", "apr_tier3")["min_amount"] = 12000

def p_tier_overlap(c, r):
    by_id(c, "approval_rules", "apr_tier3")["min_amount"] = 9000

def p_missing_sla(c, r):
    c["slas"] = [s for s in c["slas"] if s["id"] != "sla_resolution_p5"]

def p_sla_ordering(c, r):
    by_id(c, "slas", "sla_resolution_p3")["target_minutes"] = 100000

def p_fallback_none(c, r):
    c["assignment_rules"] = [a for a in c["assignment_rules"] if a["id"] != "asg_fallback"]

def p_fallback_two(c, r):
    by_id(c, "assignment_rules", "asg_software")["fallback"] = True

def p_duplicate_order(c, r):
    by_id(c, "assignment_rules", "asg_hardware")["order"] = 10

def p_inactive_required(c, r):
    by_id(c, "business_rules", "br_notify_oncall_p1")["active"] = False

def p_requirement_dangling(c, r):
    next(x for x in r["requirements"] if x["id"] == "REQ-05")["implemented_by"].append("br_notify_oncall_p0")

def p_unrequired(c, r):
    c["acls"].append({"id": "acl_incident_delete", "name": "Delete incidents", "table": "incident", "field": None,
                      "operation": "delete", "roles": ["admin"], "condition": None, "active": True})


# (case name, planter, expected {check: set(objects)}, extra checks allowed to fire as side effects)
CASES = [
    ("duplicate_id", p_duplicate_id, {"duplicate_id": {"acl_incident_read"}}, set()),
    ("unknown_table", p_unknown_table, {"unknown_table": {"acl_incident_read"}}, set()),
    ("unknown_field", p_unknown_field, {"unknown_field": {"acl_proc_bank_read"}}, set()),
    ("unknown_role", p_unknown_role, {"unknown_role": {"acl_incident_write"}}, set()),
    ("unknown_group", p_unknown_group, {"unknown_group": {"asg_network"}}, set()),
    ("tier_gap", p_tier_gap, {"tier_gap": {"apr_tier2", "apr_tier3"}}, set()),
    ("tier_overlap", p_tier_overlap, {"tier_overlap": {"apr_tier2", "apr_tier3"}}, set()),
    ("missing_sla", p_missing_sla, {"missing_sla": {"sla_resolution_p5"}}, {"requirement_dangling"}),
    ("sla_ordering", p_sla_ordering, {"sla_ordering": {"sla_resolution_p3", "sla_resolution_p4"}}, set()),
    ("fallback_none", p_fallback_none, {"fallback_count": {"asg_fallback"}}, {"requirement_dangling"}),
    ("fallback_two", p_fallback_two, {"fallback_count": {"asg_software", "asg_fallback"}}, set()),
    ("duplicate_order", p_duplicate_order, {"duplicate_order": {"asg_network", "asg_hardware"}}, set()),
    ("inactive_required", p_inactive_required, {"inactive_required": {"br_notify_oncall_p1"}}, set()),
    ("requirement_dangling", p_requirement_dangling, {"requirement_dangling": {"br_notify_oncall_p0"}}, set()),
    ("unrequired_object", p_unrequired, {"unrequired_object": {"acl_incident_delete"}}, set()),
]


class TestBaseline(unittest.TestCase):
    def test_zero_findings(self):
        self.assertEqual(integrity.run_all(CFG, REQS), [])

    def test_object_counts(self):
        counts = {k: len(CFG[k]) for k in integrity.OBJECT_TYPES}
        self.assertEqual(counts, {"approval_rules": 5, "slas": 8, "acls": 6,
                                  "assignment_rules": 5, "business_rules": 5})
        self.assertEqual(sum(counts.values()), 29)

    def test_object_shape(self):
        """Catches YAML slips (e.g. an unquoted comma in a flow mapping splitting a name into a stray key)."""
        common = {"id", "name", "table", "active"}
        allowed = {
            "approval_rules": common | {"type", "min_amount", "max_amount", "auto_approve", "approvers", "condition"},
            "slas": common | {"type", "priority", "target_minutes"},
            "acls": common | {"field", "operation", "roles", "condition"},
            "assignment_rules": common | {"order", "condition", "group", "fallback"},
            "business_rules": common | {"when", "order", "condition", "action"},
        }
        for t, keys in allowed.items():
            for o in CFG[t]:
                self.assertTrue(set(o) <= keys, f"{o['id']}: unexpected keys {set(o) - keys}")
                self.assertTrue(common <= set(o), f"{o['id']}: missing keys {common - set(o)}")
                self.assertIsInstance(o["name"], str)

    def test_object_names_carry_no_values(self):
        """Names must not restate thresholds, targets, approvers or intent (a name/value mismatch would
        otherwise give a fault away to any checker that reads the config)."""
        import re
        for t in integrity.OBJECT_TYPES:
            for o in CFG[t]:
                self.assertRegex(o["name"], r"^(Approval rule|SLA|ACL|Assignment rule|Business rule) \d$", o["id"])

    def test_requirement_count(self):
        self.assertEqual(len(REQS["requirements"]), 16)

    def test_findings_have_expected_shape(self):
        cfg, reqs = copy.deepcopy(CFG), copy.deepcopy(REQS)
        p_tier_gap(cfg, reqs)
        for f in integrity.run_all(cfg, reqs):
            self.assertEqual({"object", "category", "explanation", "confidence", "check"}, set(f))
            self.assertIn(f["category"], {"missing", "wrong_value", "over_permissive",
                                          "dangling_reference", "conflict", "unreachable"})


class TestEachCheckFires(unittest.TestCase):
    def test_cases(self):
        for name, planter, expected, allowed_extra in CASES:
            with self.subTest(case=name):
                cfg, reqs = copy.deepcopy(CFG), copy.deepcopy(REQS)
                planter(cfg, reqs)
                findings = integrity.run_all(cfg, reqs)
                fired = {}
                for f in findings:
                    fired.setdefault(f["check"], set()).add(f["object"])
                for check, objs in expected.items():
                    self.assertEqual(fired.get(check), objs, f"{name}: {check} -> {fired}")
                unexpected = set(fired) - set(expected) - allowed_extra
                self.assertEqual(unexpected, set(), f"{name}: unexpected checks fired: {unexpected}")

    def test_every_check_has_a_case(self):
        covered = {c for _, _, exp, _ in CASES for c in exp}
        self.assertEqual(set(integrity.CHECK_NAMES), covered)

    def test_planting_does_not_mutate_baseline(self):
        self.assertEqual(integrity.run_all(CFG, REQS), [])


if __name__ == "__main__":
    unittest.main()
