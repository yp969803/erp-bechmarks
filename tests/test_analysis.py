"""Tests for analysis.py (chance-level hit rate, per-fault table, verbosity) on synthetic data."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analysis  # noqa: E402

def fault(fid, targets): return {"id": fid, "name": fid, "targets": targets, "category": "missing", "kind": "semantic"}
def F(o): return {"object": o, "category": "missing", "explanation": "e", "confidence": "high"}
def run(*f, invalid=False): return {"findings": list(f), "invalid": invalid}

GT = {"a": {"type": "single", "faults": [fault("A", ["x"])]},
      "b": {"type": "single", "faults": [fault("B", ["y"])]},
      "c": {"type": "single", "faults": [fault("C", ["x", "z"])]},   # shares target x with A
      "k": {"type": "control", "faults": []}}
RUNS = {"a": [run(F("x")), run(F("x"))], "b": [run(F("x")), run(F("y"))],
        "c": [run(F("z")), run(invalid=True)], "k": [run(F("x")), run()]}

class T(unittest.TestCase):
    def test_cross_case_hit_rate(self):
        # fault A (x): other cases b (2 runs: x hits 1), k (2 runs: x hits 1); c excluded (shares x) -> 2/4
        # fault B (y): a (0/2), c (0/1 valid run), k (0/2) -> 0/5
        # fault C (x,z): a excluded, b (x hit 1 of 2), k (x hit 1 of 2) -> 2/4
        self.assertEqual(analysis.cross_case_hit_rate(GT, RUNS, list(GT)), (4, 13))

    def test_per_fault_table(self):
        rows = analysis.per_fault_table(GT, RUNS, list(GT))
        self.assertEqual([(r[0], r[5], r[7]) for r in rows], [("A", 2, 2), ("B", 1, 2), ("C", 1, 1)])

    def test_verbosity(self):
        v = analysis.verbosity(GT, RUNS, list(GT))
        self.assertEqual(v["control"], (0.5, 2))
        self.assertEqual(v["fault"], (1.0, 5))   # a:1,1  b:1,1  c:1 (its invalid run is excluded) = 5 findings / 5 runs

if __name__ == "__main__":
    unittest.main()
