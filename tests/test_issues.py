import subprocess
import sys
import unittest

from tests.support import SCRIPTS, SwarmTest


class IssuesTest(SwarmTest):
    def issues(self):
        return self.snapshot()["issues"]

    def test_issue_review_loop(self):
        self.provider.write_text("""#!/usr/bin/env python3
import json, os
from pathlib import Path
mail = Path(os.environ["SWARM_MAIL"])
name, turn = os.environ["SWARM_NAME"], os.environ["SWARM_ATTEMPT"]
requests = []
if name == "builder":
    Path("feature").write_text("draft " + turn)
    if turn == "1":
        requests.append(["issue", "pick", "1"])
    requests.append(["issue", "ready", "1", "@checker", "tests pass"])
    requests.append(["issue", "approve", "1"])
else:
    patch = (mail / f"issue-1-r{turn}.patch").read_text()
    assert "+draft " + turn in patch
    verdict = ["return", "1", "handle empty input"] if turn == "1" else ["approve", "1"]
    requests.append(["issue", *verdict])
for i, request in enumerate(requests):
    (mail / f"{i}.request").write_text(json.dumps(request))
print("PASS")
""")
        self.run_dir = self.run_dir.with_name("issues")
        self.team("init", "ship", "--provider", self.provider, "--wakes", "4")
        self.team("issue", "open", "Handle input")
        self.team("add", "builder", "build", "--owns", "feature")
        self.team("run")
        self.assertEqual(self.issues()[0]["status"], "doing")
        self.team("add", "checker", "review", "--mode", "inherit")
        self.team("issue", "ready", "1", "@checker")
        self.team("run")
        issue = self.issues()[0]
        self.assertEqual((issue["status"], issue["revision"]), ("done", 2))
        self.assertIn("Only the reviewer can decide", self.team("events"))
        bodies = [row[2] for row in self.snapshot()["board"]]
        self.assertIn("@builder #1 needs changes. handle empty input", bodies)
        self.assertEqual(bodies[-1], "#1 approved.")

    def test_on_call_member_waits_for_a_mention(self):
        self.team("add", "reader", "review", "--mode", "inherit", "--on-call")
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["reader"]["attempt"], 0)
        self.team("post", "lead", "@reader look at the parser")
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["reader"]["attempt"], 1)

    def test_handled_review_request_does_not_wake(self):
        self.team("add", "reader", "review", "--mode", "inherit")
        self.team("add", "owner", "build", "--provider", "/bin/cat")
        self.team("stop", "all")
        for title in ("First", "Second"):
            self.team("issue", "open", title, "@owner")
        self.team("stop", "owner")
        self.team("issue", "ready", "1", "@reader")
        self.team("issue", "approve", "1")
        self.team("run")
        self.assertEqual(self.snapshot()["wakes"], 1)
        self.team("issue", "ready", "2", "@reader")
        self.team("run")
        d = self.snapshot()
        self.assertEqual((d["wakes"], d["workers"]["reader"]["attempt"]), (0, 1))

    def test_patches_apply_in_request_order(self):
        self.provider.write_text("""#!/usr/bin/env python3
import json, os, time
from pathlib import Path
mail = Path(os.environ["SWARM_MAIL"])
for i in (1, 2, 3):
    if i < 3:
        Path(f"part{i}").write_text(f"part {i}\\n")
    draft = mail / f"{i}.tmp"
    draft.write_text(json.dumps(["issue", "ready", str(i), "@lead"]))
    draft.rename(mail / f"{i}.request")
    while not (mail / f"{i}.result").exists():
        time.sleep(0.05)
print("PASS")
""")
        self.team("add", "owner", "build", "--owns", "part1", "part2")
        for title in ("First", "Second", "Third"):
            self.team("issue", "open", title, "@owner")
        self.team("run")
        folder = self.run_dir / "patches"
        second = (folder / "issue-2-r1.patch").read_text()
        self.assertIn("part2", second)
        self.assertNotIn("part1", second)
        self.assertIn("part1", (folder / "issue-2-r1.full.patch").read_text())
        self.assertIn("Nothing new", (folder / "issue-3-r1.patch").read_text())
        for i in (1, 2):
            subprocess.run(
                ["git", "apply", folder / f"issue-{i}-r1.patch"],
                cwd=self.repo,
                check=True,
            )
        self.assertEqual((self.repo / "part2").read_text(), "part 2\n")

    def test_reader_decides_in_closing_lines(self):
        self.provider.write_text("""#!/bin/sh
echo 'REQUEST ["issue","drop","1"]'
echo 'PASS'
echo 'REQUEST ["issue","approve","1","read the patch"]'
echo 'REQUEST ["issue","approve","2"]'
""")
        self.team("add", "reader", "review", "--mode", "inherit")
        self.team("add", "owner", "build", "--provider", "/bin/cat")
        for title in ("First", "Second"):
            self.team("issue", "open", title, "@owner")
        self.team("issue", "ready", "1", "@reader")
        self.team("run")
        self.assertEqual([i["status"] for i in self.issues()], ["done", "doing"])
        self.assertIn("#2 is not in review", self.team("events"))

    def test_issue_claims_and_release(self):
        for n in ("first", "second"):
            self.team("add", n, "inspect", "--provider", "/bin/cat")
        self.team("issue", "open", "One owner")
        self.team("run")
        script = SCRIPTS
        sys.path.insert(0, str(script))
        self.addCleanup(sys.path.pop, 0)
        import issues
        from team import state

        with state(self.run_dir) as d:
            issues.apply(self.run_dir, d, "first", ["pick", "1"])
            for args in (["pick", "1"], ["drop", "1"], ["assign", "1", "second"]):
                with self.assertRaises(SystemExit):
                    issues.apply(self.run_dir, d, "second", args)
        self.team("issue", "ready", "1", "@first", ok=False)
        self.team("issue", "approve", "1", ok=False)
        self.team("post", "first", "#1 found the cause")
        self.team("post", "first", "#2 unknown", ok=False)
        self.team("kill", "first")
        self.assertEqual(
            (self.issues()[0]["status"], self.issues()[0]["owner"]), ("open", None)
        )
        self.team("issue", "assign", "1", "@first", ok=False)
        self.assertIn("#1 Unassigned", self.team("issues"))

    def test_patch_ignores_personal_diff_config(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.pop, 0)
        import issues

        def git(*args, **kwargs):
            return subprocess.run(
                ["git", "-C", self.repo, *args],
                check=True,
                capture_output=True,
                **kwargs,
            ).stdout

        git("config", "diff.noprefix", "true")
        git("config", "color.ui", "always")
        (self.repo / "part one").write_text("text\n")
        git("add", "-A")
        tree = git("write-tree", text=True).strip()
        git("reset", "-q")
        patch = issues.difference(self.repo, "HEAD", tree)
        self.assertNotIn(b"\x1b", patch)
        git("apply", "--cached", input=patch)
        self.assertEqual(git("write-tree", text=True).strip(), tree)

    def test_unpaired_surrogate_is_rejected(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.pop, 0)
        import issues

        self.team("add", "owner", "build", "--provider", "/bin/cat")
        d = self.snapshot()
        for args in (["open", "Broken \ud83d"], ["open", "Fine \U0001f600"]):
            with self.subTest(args=args):
                if "\ud83d" in args[1]:
                    with self.assertRaises(SystemExit):
                        issues.apply(self.run_dir, d, "owner", args)
                else:
                    issues.apply(self.run_dir, d, "owner", args)
        self.assertEqual(len(d["issues"]), 1)
        issues.listing(d).encode()

    def test_nul_byte_is_rejected(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.pop, 0)
        import issues

        self.team("add", "owner", "build", "--provider", "/bin/cat")
        self.team("issue", "open", "Title", "@owner")
        d = self.snapshot()
        for args in (["open", "Broken\0title"], ["drop", "1", "broken\0note"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                issues.apply(self.run_dir, d, "owner", args)
        self.assertEqual([i["status"] for i in d["issues"]], ["doing"])

    def test_only_automatic_messages_count_as_handled(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.pop, 0)
        import issues

        d = {"issues": [{"status": "open", "owner": None, "reviewer": None}]}
        for body, handled in (
            ("@helper #1 is yours: Title", True),
            ("@helper #1 is ready for review.", True),
            ("@helper #1 is yours if you want it", False),
            ("@checker #1 is ready for review. @helper check the parser", False),
        ):
            with self.subTest(body=body):
                self.assertEqual(issues.handled(d, "helper", body), handled)


if __name__ == "__main__":
    unittest.main()
