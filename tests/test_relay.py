import json
import os
import signal
import subprocess
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.support import SCRIPTS, SwarmTest

HEADER = """#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
brief = sys.stdin.read()
mail = Path(os.environ["SWARM_MAIL"])
leg = int(os.environ["SWARM_NAME"].split("-")[-1] if "-" in os.environ["SWARM_NAME"] else 0)
value = Path("src/value.txt")
def score(name):
    (mail / f"{name}.request").write_text('["score"]')
    while not (mail / f"{name}.result").exists():
        time.sleep(.02)
    return json.loads((mail / f"{name}.result").read_text())
"""

CLAUDE = """#!/usr/bin/env python3
import json, os, signal, sys, time
from pathlib import Path
args = sys.argv[1:]
cap = args[args.index("--max-budget-usd") + 1] if "--max-budget-usd" in args else None
log = Path(os.environ["FAKE_LOG"])
def record(**entry):
    with log.open("a") as f:
        f.write(json.dumps(entry | {"name": os.environ["SWARM_NAME"], "cap": cap}) + "\\n")
def emit(**entry):
    print(json.dumps(entry), flush=True)
def result(cost, **more):
    emit(type="result", is_error=False, subtype="success", total_cost_usd=cost, **more)
if "--input-format" not in args:
    prompt = sys.stdin.read()
    record(prompt=prompt, tools=args[args.index("--tools") + 1])
    result(0.01, result="Sure: " + os.environ["FAKE_" + os.environ["SWARM_NAME"].upper()])
    sys.exit()
def interrupted(*_):
    result(2.0)
    sys.exit(1)
signal.signal(signal.SIGINT, interrupted)
def steps(count):
    for i in range(count):
        emit(type="assistant", message={"content": [
            {"type": "text", "text": f"idea {i}"},
            {"type": "tool_use", "name": "Edit", "input": {"file_path": "v", "new_string": f"code {i}"}},
        ]})
value = Path("src/value.txt")
turn = 0
for line in sys.stdin:
    turn += 1
    text = json.loads(line)["message"]["content"]
    record(prompt=text, turn=turn, start=value.read_text().strip())
    BODY
    result(float(turn))
"""


class RelayTest(SwarmTest):
    def setUp(self):
        super().setUp()
        self.run_dir = self.run_dir.with_name("relay")
        (self.repo / "src").mkdir()
        (self.repo / "src/value.txt").write_text("100\n")
        (self.repo / "bench.py").write_text(
            "print('checked')\nprint(float(open('src/value.txt').read()))\n"
        )
        self.commit()

    def commit(self):
        identity = ["-c", "user.name=Test", "-c", "user.email=test@example.org"]
        for args in (["add", "-A"], [*identity, "commit", "-qm", "work"]):
            subprocess.run(["git", *args], cwd=self.repo, check=True)

    def relay(self, body, *options, ok=True, keep="src/value.txt"):
        self.provider.write_text(HEADER + body)
        return self.team(*self.arguments(*options, keep=keep), ok=ok)

    def arguments(self, *options, keep="src/value.txt"):
        return (
            *("relay", "Lower the value", "--keep", keep, "--min"),
            *("--score", f"{sys.executable} bench.py"),
            *("--provider", self.provider, *options),
        )

    def test_each_worker_starts_from_only_the_best_files(self):
        output = self.relay(
            """
assert not Path("notes.txt").exists()
start = int(value.read_text())
assert f"score {start} now" in brief, brief
assert "SECRET" not in brief and "SWARM_RUN" not in os.environ
seen = [p for p in mail.parent.parent.rglob("notes.txt")]
assert not seen, seen
assert len(os.popen("git log --oneline").read().splitlines()) == 1
Path("notes.txt").write_text("SECRET theory")
value.write_text(f"{start - 10}\\n")
assert score("a")["ok"]
value.write_text("500\\n")
print("SECRET report")
""",
            "--legs",
            "3",
        )
        d = json.loads(self.team("json"))
        self.assertEqual([leg["status"] for leg in d["legs"]], ["done"] * 3, output)
        self.assertEqual([leg["scores"] for leg in d["legs"]][2], [70, 500])
        self.assertEqual((d["baseline"], d["best"], d["status"]), (100, 70, "done"))
        self.assertIn("Best 70, was 100", output)
        self.assertEqual((self.repo / "src/value.txt").read_text(), "100\n")
        self.assertFalse(list(self.run_dir.glob("leg-*")))
        subprocess.run(
            ["git", "apply", self.run_dir / "best.patch"], cwd=self.repo, check=True
        )
        self.assertEqual((self.repo / "src/value.txt").read_text(), "70\n")
        self.assertIn("legs 3/3", self.team("status"))
        self.team("add", "extra", "work", ok=False)

    def test_changes_to_the_scorer_are_discarded(self):
        self.relay(
            """
Path("bench.py").write_text("print(0)")
result = score("a")
assert "Score 100" in result["message"], result
""",
            "--legs",
            "1",
        )
        d = json.loads(self.team("json"))
        self.assertEqual((d["best"], d["legs"][0]["status"]), (100, "done"))
        self.assertFalse((self.run_dir / "best.patch").exists())

    def test_member_client_scores_and_final_files_count(self):
        script = SCRIPTS / "swarm.py"
        self.relay(
            f"""
import subprocess
value.write_text("90")
out = subprocess.check_output([sys.executable, {str(script)!r}, "score"], text=True)
assert "New best, was 100" in out and "checked" in out, out
value.write_text("broken")
bad = subprocess.run([sys.executable, {str(script)!r}, "score"], capture_output=True, text=True)
assert bad.returncode and "exit 1" in bad.stderr and "ValueError" in bad.stderr, bad
value.write_text("80")
""",
            "--legs",
            "1",
        )
        leg = json.loads(self.team("json"))["legs"][0]
        self.assertEqual((leg["status"], leg["scores"]), ("done", [90, None, 80]))

    def test_time_limit_ends_a_worker_and_keeps_its_files(self):
        self.relay(
            "value.write_text(str(int(value.read_text()) - 1))\ntime.sleep(30)\n",
            *("--legs", "2", "--seconds", "1"),
        )
        d = json.loads(self.team("json"))
        self.assertEqual([leg["status"] for leg in d["legs"]], ["timeout"] * 2)
        self.assertEqual(d["best"], 98)

    def test_time_limit_applies_while_scoring(self):
        (self.repo / "bench.py").write_text(
            "import time\nv = float(open('src/value.txt').read())\n"
            "time.sleep(3 if v < 100 else 0)\nprint(v)\n"
        )
        self.commit()
        mark = self.repo.parent / "mark"
        self.relay(
            f"""
value.write_text("90")
(mail / "a.request").write_text('["score"]')
time.sleep(2)
Path({str(mark)!r}).touch()
""",
            *("--legs", "1", "--seconds", "1"),
        )
        d = json.loads(self.team("json"))
        self.assertEqual((d["legs"][0]["status"], d["best"]), ("timeout", 90))
        self.assertFalse(mark.exists())

    def test_symlinked_file_is_refused(self):
        secret = self.repo.parent / "secret"
        secret.write_text("1")
        self.relay(
            f"""
value.unlink()
value.symlink_to({str(secret)!r})
assert "regular file" in score("a")["message"]
""",
            "--legs",
            "1",
        )
        d = json.loads(self.team("json"))
        self.assertEqual((d["legs"][0]["status"], d["best"]), ("done", 100))

    def test_stops_after_two_failed_workers(self):
        self.relay("sys.exit(3)", "--legs", "5", ok=False)
        d = json.loads(self.team("json"))
        self.assertEqual([leg["status"] for leg in d["legs"]], ["failed"] * 2)
        self.assertEqual(d["status"], "failed")

    def test_higher_can_be_better(self):
        self.provider.write_text(HEADER + 'value.write_text("120")')
        arguments = [a for a in self.arguments("--legs", "1") if a != "--min"]
        self.team(*arguments, "--max")
        self.assertEqual(json.loads(self.team("json"))["best"], 120)

    def test_rejects_a_start_that_cannot_work(self):
        self.relay("", keep="missing.txt", ok=False)
        self.relay("", keep="src", ok=False)
        self.relay("", keep="../repo/bench.py", ok=False)
        (self.repo / "src/value.txt").write_text("99")
        self.relay("", ok=False)
        self.assertFalse(self.run_dir.exists())
        (self.repo / "src/value.txt").write_text("none")
        self.commit()
        self.relay("raise SystemExit('never started')", ok=False)
        self.assertFalse(list(self.run_dir.glob("logs/leg-*")))

    def test_interrupt_stops_the_worker_and_keeps_the_best(self):
        self.provider.write_text(
            HEADER
            + """
value.write_text("60")
score("a")
(mail.parent.parent / "pid").write_text(str(os.getpid()))
time.sleep(30)
"""
        )
        with subprocess.Popen(
            [sys.executable, SCRIPTS / "swarm.py", self.run_dir, *self.arguments()],
            cwd=self.repo,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:
            pid = self.run_dir / "pid"
            for _ in range(200):
                if pid.exists() and pid.read_text():
                    break
                time.sleep(0.05)
            self.assertIn("relay running", self.team("status"))
            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(timeout=10), 130)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)
        d = json.loads(self.team("json"))
        self.assertEqual((d["status"], d["best"]), ("stopped", 60))
        self.assertEqual(d["legs"][0]["status"], "stopped")
        self.assertTrue((self.run_dir / "best.patch").exists())

    def claude(self, body, *options, target='{"target": 1}', check="{}", ok=True):
        """Run a relay with a stand-in claude that speaks its JSON format."""
        folder = self.repo.parent / "bin"
        folder.mkdir()
        script = CLAUDE.replace("BODY", body.strip().replace("\n", "\n    "))
        (folder / "claude").write_text(script)
        (folder / "claude").chmod(0o700)
        log = self.repo.parent / "calls"
        values = {
            "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}",
            "FAKE_LOG": str(log),
            "FAKE_TARGET": target,
            "FAKE_CHECK": check,
        }
        with patch.dict(os.environ, values):
            arguments = [
                "claude" if a == self.provider else a for a in self.arguments(*options)
            ]
            self.output = self.team(*arguments, ok=ok)
        return [json.loads(line) for line in log.read_text().splitlines()]

    def test_cost_is_added_up_and_shared_under_a_budget(self):
        calls = self.claude(
            "value.write_text(str(int(value.read_text()) - 1))",
            *("--legs", "2", "--budget-usd", "10", "--check-seconds", "0"),
        )
        d = json.loads(self.team("json"))
        self.assertEqual([leg["cost"] for leg in d["legs"]], [1.0, 1.01])
        caps = [c["cap"] for c in calls if c["name"].startswith("leg")]
        self.assertEqual(caps, ["10.0000", "8.9900"])
        self.assertIn("Reported cost $2.01 of $10.00", self.output)
        self.assertIn("$1.01", self.team("status"))

    def test_budget_ends_the_relay(self):
        self.claude("", "--legs", "9", "--budget-usd", "3.2", "--no-targets")
        d = json.loads(self.team("json"))
        self.assertEqual(len(d["legs"]), 3)
        self.assertEqual(d["status"], "done")

    def test_unreported_cost_counts_as_the_full_share(self):
        self.claude(
            "os._exit(0)", "--legs", "5", "--budget-usd", "8", "--parallel", "2"
        )
        d = json.loads(self.team("json"))
        self.assertEqual(len(d["legs"]), 2)
        self.assertIn("2 workers did not report theirs", self.output)

    def test_budget_needs_a_provider_that_enforces_it(self):
        self.relay("", "--budget-usd", "5", ok=False)
        self.assertFalse(self.run_dir.exists())

    def test_targets_start_after_the_first_worker(self):
        calls = self.claude(
            "value.write_text(str(int(value.read_text()) - 1))",
            *("--legs", "2", "--check-seconds", "0"),
            target='{"target": 77}',
        )
        d = json.loads(self.team("json"))
        self.assertEqual([leg["target"] for leg in d["legs"]], [None, 77])
        asked = next(c for c in calls if c["name"] == "target")
        self.assertIn("100, 99", asked["prompt"])
        self.assertEqual(asked["tools"], "")
        briefs = [c["prompt"] for c in calls if c["name"].startswith("leg")]
        self.assertNotIn("Aim for", briefs[0])
        self.assertIn("Aim for a score below 77", briefs[1])

    def test_useless_target_falls_back_to_a_step(self):
        self.claude(
            "", *("--legs", "2", "--check-seconds", "0"), target='{"target": 200}'
        )
        d = json.loads(self.team("json"))
        self.assertEqual(d["legs"][1]["target"], 98)

    def test_stuck_worker_is_replaced_and_reports_its_cost(self):
        calls = self.claude(
            """
value.write_text("90")
steps(9)
time.sleep(30)
""",
            *("--legs", "1", "--check-seconds", "1"),
            check='{"decision": "RESET", "certainty": 90, "reason": "only tuning"}',
        )
        leg = json.loads(self.team("json"))["legs"][0]
        self.assertEqual((leg["status"], leg["end"], leg["cost"]), ("stuck", 90, 2.01))
        self.assertIn("only tuning", self.team("status"))
        check = next(c for c in calls if c["name"] == "check")
        self.assertIn("edit: Edit v code 8", check["prompt"])

    def test_unsure_check_keeps_the_worker(self):
        for name, check in (
            ("unsure", '{"decision": "RESET", "certainty": 79}'),
            ("broken", "no answer"),
        ):
            with self.subTest(name=name):
                relay = self.fake_check(check)
                self.assertFalse(relay.stuck())

    def fake_check(self, reply):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        from agents import find_json
        from relay import Leg

        leg = Leg.__new__(Leg)
        leg.d = {"goal": "g", "direction": "min", "check_seconds": 1}
        leg.leg = {"start": 1.0, "scores": [None, 2.0]}
        leg.began = time.monotonic()
        leg.session = SimpleNamespace(steps=[(0.0, "edit", "x")] * 30)
        leg.question = lambda role, prompt, key: find_json(reply, key)
        return leg

    def test_worker_that_stops_early_is_told_to_go_on(self):
        calls = self.claude(
            """
if turn < 3:
    value.write_text(str(100 - turn))
    steps(1)
""",
            "--legs",
            "1",
        )
        leg = json.loads(self.team("json"))["legs"][0]
        self.assertEqual(
            (leg["status"], leg["scores"], leg["cost"]), ("done", [99, 98], 3.0)
        )
        self.assertIn("Keep working", calls[1]["prompt"])

    def test_parallel_workers_share_only_the_best_files(self):
        self.provider.write_text(
            HEADER
            + """
if "target" in os.environ["SWARM_NAME"]:
    sys.exit()
together = mail.parent.parent / f"here-{leg}"
together.touch()
if leg < 3:
    while len(list(together.parent.glob("here-*"))) < 2:
        time.sleep(.02)
if leg == 1:
    while not (together.parent / "here-3").exists():
        time.sleep(.02)
else:
    value.write_text(str(int(value.read_text()) - 10))
    message = score("a")["message"]
    assert "New best, was" in message, message
"""
        )
        self.team(*self.arguments("--parallel", "2", "--legs", "3"))
        d = json.loads(self.team("json"))
        self.assertEqual([leg["status"] for leg in d["legs"]], ["done"] * 3)
        self.assertEqual([leg["start"] for leg in d["legs"]], [100, 100, 90])
        self.assertEqual(d["best"], 80)


if __name__ == "__main__":
    unittest.main()
