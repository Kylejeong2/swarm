import json
import runpy
import tempfile
import unittest
from pathlib import Path

from evals.review import CASES, prepare, score


class SwarmEvaluation(unittest.TestCase):
    def test_witnesses_and_duplicate_scoring(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare(root / "fixture")
            fixture = runpy.run_path(str(root / "fixture/checks.py"))
            witnesses = {k: w for k, (_, _, w) in CASES.items() if w}
            self.assertEqual(len(witnesses), 6)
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
            self.assertEqual(report["recall"], 1 / 3)
            self.assertEqual(report["failed_or_unparsed"], ["c"])
            self.assertIsNone(report["usd"])
            self.assertIsNone(report["wall_seconds"])
