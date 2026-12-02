"""Scorer tests: known findings must give known scores. Also rules.py behaviour on hand-built cases.

Run:  python3 -m unittest discover -s tests -v
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import integrity  # noqa: E402
import score  # noqa: E402
from checkers import rules  # noqa: E402


def fault(fid, targets, category="missing", kind="semantic", severity="high", subtle=False):
    return {"id": fid, "targets": targets, "category": category, "kind": kind, "severity": severity, "subtle": subtle}


GT = {
    "c_single": {"type": "single", "faults": [fault("A", ["x"], "wrong_value", "semantic", "high")]},
    "c_multi": {"type": "multi", "faults": [fault("B", ["y"], "missing", "structural", "low"),
                                           fault("C", ["z", "z2"], "conflict", "semantic", "high", True)]},
    "c_ctl1": {"type": "control", "faults": []},
    "c_ctl2": {"type": "control", "faults": []},
}


def F(obj, cat="missing", conf="high"):
    return {"object": obj, "category": cat, "explanation": "e", "confidence": conf}


def run(*findings, invalid=False):
    return {"findings": list(findings), "invalid": invalid}


class TestScoring(unittest.TestCase):
    def setUp(self):
        self.runs = {
            # A: run1 right object+category, run2 right object wrong category, run3 miss (+1 spurious)
            "c_single": [run(F("x", "wrong_value")), run(F("x", "missing")), run(F("other"))],
            # B found in all 3 runs (strict ok); C found only via second target in run 1, never otherwise
            "c_multi": [run(F("y"), F("z2", "conflict")), run(F("y")), run(F("y"))],
            # control 1: 0, 1, 2 findings; control 2: clean in all runs
            "c_ctl1": [run(), run(F("q")), run(F("q"), F("r", "conflict"))],
            "c_ctl2": [run(), run(), run()],
        }
        self.res = score.score_checker(GT, self.runs, 3, list(GT))

    def test_overall_counts(self):
        o = self.res["overall"]
        self.assertEqual((o["faults"], o["runs"]), (3, 9))
        self.assertEqual(o["obj"], 2 + 3 + 1)           # A: 2/3, B: 3/3, C: 1/3
        self.assertEqual(o["strict"], 1 + 3 + 1)        # A strict: 1/3
        self.assertEqual((o["pass_obj"], o["pass_strict"]), (1, 1))   # only B passes ^3

    def test_groups(self):
        g = self.res["groups"]
        self.assertEqual(g["category=wrong_value"]["obj"], 2)
        self.assertEqual(g["kind=structural"], {"faults": 1, "runs": 3, "obj": 3, "strict": 3, "pass_obj": 1, "pass_strict": 1})
        self.assertEqual(g["kind=semantic"]["faults"], 2)
        self.assertEqual(g["severity=low"]["obj"], 3)
        self.assertEqual(g["subtle=subtle"]["obj"], 1)
        self.assertEqual(g["case_type=single"]["faults"], 1)
        self.assertEqual(g["case_type=multi"]["faults"], 2)

    def test_controls(self):
        c = self.res["controls"]
        self.assertEqual((c["cases"], c["runs"], c["findings"]), (2, 6, 3))
        self.assertEqual(c["clean_runs"], 4)
        self.assertEqual(c["pass_clean"], 1)       # only c_ctl2 clean in all runs
        self.assertEqual(c["by_category"], {"missing": 2, "conflict": 1})

    def test_spurious(self):
        s = self.res["spurious"]
        self.assertEqual(s["fault_case_runs"], 6)
        self.assertEqual(s["findings"], 1)          # F("other") in c_single run 3

    def test_invalid_runs_excluded_and_block_pass_k(self):
        runs = copy.deepcopy(self.runs)
        runs["c_multi"][0] = run(invalid=True)
        res = score.score_checker(GT, runs, 3, list(GT))
        self.assertEqual(res["invalid_runs"], 1)
        self.assertEqual(res["overall"]["runs"], 3 + 2 + 2)       # c_multi has 2 valid runs, 2 faults
        self.assertEqual(res["overall"]["pass_obj"], 0)           # B no longer has k valid runs
        self.assertEqual(res["overall"]["obj"], 2 + 2 + 0)

    def test_min_confidence_filter(self):
        runs = {"c_single": [run(F("x", "wrong_value", "low"))] * 3, "c_ctl1": [run(F("q", conf="low"))] * 3}
        res = score.score_checker(GT, runs, 3, list(GT), min_conf="medium")
        self.assertEqual(res["overall"]["obj"], 0)
        self.assertEqual(res["controls"]["findings"], 0)
        res = score.score_checker(GT, runs, 3, list(GT), min_conf="low")
        self.assertEqual(res["overall"]["obj"], 3)
        self.assertEqual(res["controls"]["findings"], 3)

    def test_missing_cases_not_scored(self):
        res = score.score_checker(GT, {"c_single": self.runs["c_single"]}, 3, list(GT))
        self.assertEqual((res["cases_scored"], res["cases_requested"]), (1, 4))

    def test_load_runs_and_render(self):
        with tempfile.TemporaryDirectory() as d:
            for cid, rs in self.runs.items():
                for j, r in enumerate(rs, 1):
                    p = Path(d) / "chk" / cid
                    p.mkdir(parents=True, exist_ok=True)
                    (p / f"run_{j}.json").write_text(json.dumps(r))
            loaded = score.load_runs(d, "chk", list(GT), 3)
            self.assertEqual(loaded, self.runs)
            self.assertEqual(len(score.load_runs(d, "chk", list(GT), 2)["c_single"]), 2)
        text = score.render("chk", "development", self.res)
        self.assertIn("6/9 (66.7%)", text)          # overall object-level detection
        self.assertIn("1/3 (33.3%)", text)          # pass^3 objects


class TestRulesChecker(unittest.TestCase):
    CFG, REQS = integrity.load_baseline()

    def lint(self, mutate):
        cfg = copy.deepcopy(self.CFG)
        mutate(cfg)
        return rules.check(cfg, self.REQS)["findings"]

    def test_baseline_clean(self):
        self.assertEqual(rules.check(self.CFG, self.REQS)["findings"], [])

    def test_output_schema(self):
        out = self.lint(lambda c: c["acls"][5]["roles"].append("admin"))
        self.assertTrue(out)
        for f in out:
            self.assertEqual(set(f), {"object", "category", "explanation", "confidence"})

    def objs(self, mutate, category=None):
        return {f["object"] for f in self.lint(mutate) if category in (None, f["category"])}

    def acl(self, cfg, i):
        return next(a for a in cfg["acls"] if a["id"] == i)

    def get(self, cfg, key, i):
        return next(o for o in cfg[key] if o["id"] == i)

    def test_broad_field_acl(self):
        self.assertEqual(self.objs(lambda c: self.acl(c, "acl_proc_bank_read")["roles"].append("admin")),
                         {"acl_proc_bank_read"})

    def test_never_matching_condition(self):
        self.assertEqual(self.objs(lambda c: self.get(c, "assignment_rules", "asg_network")["condition"].update(value="networking")),
                         {"asg_network"})

    def test_partly_matching_condition_is_low_confidence(self):
        def m(c):
            self.acl(c, "acl_proc_write")["condition"]["value"] = ["draft", "pending"]
        f = self.lint(m)
        self.assertEqual([(x["object"], x["confidence"]) for x in f], [("acl_proc_write", "low")])

    def test_catch_all_shadows(self):
        found = self.objs(lambda c: self.get(c, "assignment_rules", "asg_fallback").update(order=5), "unreachable")
        self.assertEqual(found, {"asg_fallback", "asg_network", "asg_hardware", "asg_software"})

    def test_business_rule_tie(self):
        def m(c):
            self.get(c, "business_rules", "br_notify_oncall_p1").update(when="before", order=100)
        self.assertEqual(self.objs(m, "conflict"), {"br_notify_oncall_p1", "br_compute_priority"})

    def test_empty_approvers(self):
        self.assertEqual(self.objs(lambda c: self.get(c, "approval_rules", "apr_new_vendor").update(approvers=[])),
                         {"apr_new_vendor"})

    def test_escalation_chain(self):
        m1 = lambda c: self.get(c, "approval_rules", "apr_tier4").update(approvers=["manager_approver", "finance_approver"])
        self.assertEqual(self.objs(m1, "missing"), {"apr_tier3", "apr_tier4"})
        m2 = lambda c: self.get(c, "approval_rules", "apr_tier3").update(approvers=["finance_approver", "manager_approver"])
        self.assertIn("apr_tier3", self.objs(m2, "wrong_value"))

    def test_priority_matrix(self):
        m = lambda c: self.get(c, "business_rules", "br_compute_priority")["action"]["matrix"].update({"1-1": "P2"})
        self.assertEqual(self.objs(m, "unreachable"), {"br_compute_priority"})
        m2 = lambda c: self.get(c, "business_rules", "br_compute_priority")["action"]["matrix"].update({"3-3": "P1"})
        self.assertIn("br_compute_priority", self.objs(m2, "wrong_value"))

    def test_known_blind_spots_stay_silent(self):
        """Faults the linter is not expected to see (documented limits, not bugs)."""
        def threshold(c):
            self.get(c, "approval_rules", "apr_tier3")["max_amount"] = 500000
            self.get(c, "approval_rules", "apr_tier4")["min_amount"] = 500000
        self.assertEqual(self.lint(threshold), [])
        self.assertEqual(self.lint(lambda c: self.get(c, "business_rules", "br_sync_rejected")["action"].update(status="approved")), [])
        self.assertEqual(self.lint(lambda c: self.acl(c, "acl_proc_write").update(condition=None)), [])


if __name__ == "__main__":
    unittest.main()
