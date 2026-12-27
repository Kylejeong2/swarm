import os
import subprocess
import sys
import time
import unittest

from tests.support import SCRIPTS, SwarmTest


class CommandsTest(SwarmTest):
    def command_worker(self, command, *options, wakes="4"):
        self.provider.write_text(f"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
brief = sys.stdin.read()
if "Command results:\\nNone" in brief:
    path = Path(os.environ["SWARM_MAIL"]) / "ask.request"
    path.write_text(json.dumps(["run", {command!r}, "check"]))
    print("**BLOCKED:** need output")
else:
    print("PASS")
""")
        self.run_dir = self.run_dir.with_name("commands")
        self.team("init", "test", "--provider", self.provider, "--wakes", wakes)
        self.team("add", "maker", "build", "--owns", "made", *options)
        self.team("run")

    def test_preapproved_command_runs_without_asking(self):
        self.command_worker("touch made", "--allow", "touch made")
        d = self.snapshot()
        self.assertEqual(d["commands"][0]["status"], "passed")
        self.assertEqual(d["board"], [])
        self.assertEqual(d["workers"]["maker"]["status"], "review")
        brief = (self.run_dir / "logs/maker-1.in").read_text()
        self.assertIn("run without asking:\ntouch made", brief)
        self.team("deny", "c1")
        self.assertEqual(self.snapshot()["allowed_commands"], [])

    def test_preapproval_covers_one_exact_command(self):
        self.command_worker("touch made", "--allow", "touch other")
        self.assertEqual(self.snapshot()["commands"][0]["status"], "pending")

    def test_preapproval_rejections(self):
        for options in (
            ("--allow", "true && touch made"),
            ("--mode", "inherit", "--allow", "true"),
        ):
            with self.subTest(options=options):
                self.team("add", "maker", "build", *options, ok=False)
        self.assertEqual(self.snapshot()["workers"], {})

    def test_command_needs_approval(self):
        self.command_worker("sh -c 'echo $SWARM_RUN$SECRET_TOKEN-ran > made; cat made'")
        d = self.snapshot()
        self.assertEqual(d["commands"][0]["status"], "pending")
        self.assertEqual(d["workers"]["maker"]["status"], "waiting")
        self.assertFalse((self.run_dir / "maker/made").exists())
        self.assertIn("@lead c1 asks to run: sh -c", d["board"][0][2])
        os.environ["SECRET_TOKEN"] = "private"
        self.addCleanup(os.environ.pop, "SECRET_TOKEN")
        self.team("allow", "c1", "always")
        self.team("allow", "c1", ok=False)
        self.team("run")
        d = self.snapshot()
        self.assertEqual(d["commands"][0]["status"], "passed")
        self.assertEqual((self.run_dir / "maker/made").read_text(), "-ran\n")
        self.assertEqual(d["workers"]["maker"]["status"], "review")
        brief = (self.run_dir / "logs/maker-2.in").read_text()
        self.assertIn("c1 passed exit 0", brief)
        self.team("wake", "maker", "again")
        self.team("run")
        self.assertEqual(self.snapshot()["commands"][1]["status"], "passed")
        self.team("deny", "c1")
        self.assertEqual(self.snapshot()["allowed_commands"], [])

    def test_wait_covers_an_allowed_command(self):
        self.command_worker("true")
        self.assertIn("dispatcher is offline", self.team("allow", "c1"))
        start = time.monotonic()
        self.team("commands", "--wait", "1")
        self.assertGreater(time.monotonic() - start, 0.9)

    def test_wait_reports_an_idle_team(self):
        self.team("add", "agent", "inspect", "--provider", "/bin/cat")
        self.team("run")
        self.assertNotIn("wakes left", self.team("commands", "--wait", "5"))
        self.team("post", "lead", "@agent check again")
        self.team("run")
        output = self.team("commands", "--wait", "5")
        self.assertIn("The team is idle", output)
        self.assertIn("No automatic wakes left", output)

    def test_short_wait_does_not_report_an_unsettled_team(self):
        self.team("add", "agent", "inspect", "--provider", "/bin/cat")
        self.team("run")
        self.assertNotIn("The team is idle", self.team("commands", "--wait", "1"))

    def test_wait_covers_a_member_that_a_mention_wakes(self):
        self.team("add", "agent", "inspect", "--provider", "/bin/cat", "--on-call")
        self.team("detach")
        self.addCleanup(self.team, "shutdown")
        self.team("post", "lead", "@agent look at this")
        self.team("commands", "--wait", "15")
        self.assertEqual(self.snapshot()["workers"]["agent"]["status"], "review")

    def test_command_denial_reaches_member(self):
        self.command_worker("touch made")
        self.team("deny", "c1", "use the fixture instead")
        self.team("run")
        self.assertFalse((self.run_dir / "maker/made").exists())
        self.assertIn(
            "use the fixture instead", (self.run_dir / "logs/maker-2.in").read_text()
        )

    def test_command_rejections(self):
        script = SCRIPTS
        sys.path.insert(0, str(script))
        self.addCleanup(sys.path.pop, 0)
        import commands

        self.team("add", "maker", "build", "--owns", "made")
        self.team("add", "reader", "read", "--mode", "inherit")
        d = self.snapshot()
        for actor, text in (
            ("maker", "true && touch made"),
            ("maker", "true\ntouch made"),
            ("maker", "echo \u202e hidden"),
            ("maker", ""),
            ("reader", "true"),
        ):
            with self.subTest(text=text), self.assertRaises(SystemExit):
                commands.request(self.run_dir, d, actor, text, "check")
        self.assertFalse(d.get("commands"))

    def load(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.pop, 0)
        import commands

        self.team("add", "maker", "build", "--owns", "made")
        return commands, self.snapshot()

    def test_binary_output_can_be_a_prompt_argument(self):
        commands, d = self.load()
        commands.request(self.run_dir, d, "maker", "git ls-files -z", "check")
        d["commands"][0].update(status="passed", exit=0)
        (self.run_dir / "logs/command-1.out").write_bytes(b"one\0two\0")
        text = commands.deliver(d, self.run_dir, "maker")
        subprocess.run([sys.executable, "-c", "", text], check=True)
        self.assertIn("one\ufffdtwo", text)

    def test_retired_member_leaves_no_pending_request(self):
        commands, d = self.load()
        commands.request(self.run_dir, d, "maker", "true", "check")
        d["workers"]["maker"]["status"] = "killed"
        commands.poll(self.run_dir, d, {})
        self.assertEqual(commands.listing(d, "pending"), "")
        self.assertEqual(d["commands"][0]["status"], "denied")

    def test_revoked_approval_stops_queued_requests(self):
        commands, d = self.load()
        commands.request(self.run_dir, d, "maker", "touch made", "check")
        commands.allow(d, "c1", "always")
        d["commands"][0].update(status="passed", exit=0)
        commands.request(self.run_dir, d, "maker", "touch made", "check")
        self.assertEqual(d["commands"][1]["status"], "allowed")
        commands.deny(d, "c1", "stop")
        self.assertEqual(d["commands"][1]["status"], "denied")


if __name__ == "__main__":
    unittest.main()
