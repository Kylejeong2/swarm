import json
import runpy
import tempfile
import unittest
from pathlib import Path

from evals.review import CASES, prepare, score


class SwarmEvaluation(unittest.TestCase):
    def test_correct_controls_at_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare(root / "extended")
            checks = runpy.run_path(str(root / "extended/checks.py"))
            cases = {
                "hold": [((4, 4), False)],
                "shipping": [((0,), 0), ((1,), 1)],
                "offset": [((1, 5), 0)],
                "inside": [((4, 4, 5), True), ((5, 4, 5), False)],
                "expires": [((5, 5), True)],
                "retry": [((3, 5), 5)],
                "split": [((8, 3, 1), 3), ((8, 3, 2), 2), ((1, 3, 2), 0)],
                "nearest": [((5, 2), 6), ((7, 3), 6), ((8, 3), 9)],
                "distance": [((5, 1, 1, 4), 4), ((3, 3, 3, 3), 0)],
                "wrap": [((1, 12, 5), 4), ((0, 7, 1), 0)],
            }
            self.assertEqual(set(cases), {k for k, v in CASES.items() if v[2] is None})
            for name, examples in cases.items():
                for args, expected in examples:
                    with self.subTest(name=name, args=args):
                        self.assertEqual(checks[name](*args), expected)
            prepare(root / "classic", classic=True)
            original = runpy.run_path(str(root / "classic/checks.py"))
            self.assertEqual(len(set(original) & set(CASES)), 12)
            self.assertNotIn("quorum", original)

    def test_separate_discovery_and_verification_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "logs").mkdir()
            (root / "logs/a-1.out").write_text("BUG hold\nBUG stock\n")
            (root / "logs/a-2.out").write_text("BUG stock\nBUG pages\n")
            worker = {
                "status": "review",
                "attempt": 2,
                "first_started": 1,
                "started": 4,
                "ended": 7,
                "phase": "verification",
                "discovery_attempt": 1,
            }
            (root / "state.json").write_text(json.dumps({"workers": {"a": worker}}))
            result = score(root)
            self.assertEqual(result["discovery"]["hits"], ["stock"])
            self.assertEqual(result["discovery"]["false_alarms"], ["hold"])
            self.assertEqual(result["hits"], ["pages", "stock"])
            self.assertEqual(result["false_alarms"], [])
            self.assertEqual(result["wall_seconds"], 6)
            self.assertEqual(result["verification_turns"], 1)

    def test_witnesses_and_duplicate_scoring(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare(root / "fixture")
            fixture = runpy.run_path(str(root / "fixture/checks.py"))
            witnesses = {k: w for k, (_, _, w) in CASES.items() if w}
            self.assertEqual(len(witnesses), 10)
            for name, w in witnesses.items():
                self.assertNotEqual(fixture[name](*w[:-1]), w[-1])
            (root / "logs").mkdir()
            (root / "logs/a-1.out").write_text("BUG stock\nBUG hold\n")
            (root / "logs/b-1.out").write_text("BUG stock\nBUG pages\n")
            w = {
                "status": "review",
                "attempt": 1,
                "started": 1,
                "ended": 3,
                "elapsed": 2,
            }
            (root / "state.json").write_text(
                json.dumps(
                    {
                        "workers": {
                            "a": w,
                            "b": w,
                            "c": {"attempt": 1, "status": "failed"},
                        }
                    }
                )
            )
            report = score(root)
            self.assertEqual(report["false_alarms"], ["hold"])
            self.assertEqual(report["duplicate_claims"], 1)
            self.assertEqual(report["precision"], 2 / 3)
            self.assertEqual(report["recall"], 2 / 10)
            self.assertEqual(score(root, classic=True)["recall"], 2 / 6)
            self.assertEqual(report["failed_or_unparsed"], ["c"])
            self.assertIsNone(report["usd"])
            self.assertIsNone(report["wall_seconds"])
