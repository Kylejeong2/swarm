import json
import os
import subprocess
import sys
import time
import unittest

from tests.support import SCRIPTS, SwarmTest


class RuntimeTest(SwarmTest):
    def test_discovery_is_private_until_all_reports_are_ready(self):
        self.provider.write_text("""#!/usr/bin/env python3
import os, sys
from pathlib import Path
mail = Path(os.environ["SWARM_MAIL"])
name = os.environ["SWARM_NAME"]
prompt = sys.stdin.read()
if os.environ["SWARM_ATTEMPT"] == "1":
    assert "Phase: independent discovery" in prompt
    assert "early verdict" not in prompt and "private-" not in prompt
    for item in ["board", "inbox", "pending", "issues", "commands"]:
        assert not (mail / item).read_text()
    assert (mail / "messages.json").read_text() == "[]"
    assert not list(mail.glob("*.discovery"))
    (mail/"bad.request").write_text('["post","@all premature"]')
    print("private-" + name)
else:
    assert "Phase: collaborative verification" in prompt
    assert "early verdict" in (mail / "board").read_text()
    for member in ["panel-1", "panel-2", "panel-3"]:
        assert (mail / (member+".discovery")).read_text().strip()=="private-"+member
    (mail/"good.request").write_text('["tell","lead","checked"]')
    print("Final verdict")
""")
        self.run_dir = self.run_dir.with_name("phases")
        self.team(
            "create",
            "review",
            "--limit",
            "1",
            "--wakes",
            "3",
            "--provider",
            self.provider,
        )
        self.team("add", "panel", "audit", "--n", "3")
        self.team("post", "lead", "@panel early verdict")
        self.team("run")
        self.team("run")
        state = self.snapshot()
        self.assertEqual(state["wakes"], 0)
        self.assertEqual(
            [r[2] for r in state["board"]],
            [
                "@panel early verdict",
                *[f"@lead [tell m{i}] checked" for i in range(2, 5)],
            ],
        )
        for w in state["workers"].values():
            self.assertEqual(
                (w["status"], w["attempt"], w["discovery_attempt"]), ("review", 2, 1)
            )
            self.assertIn("Final verdict", w["checkpoint"])

    def test_discovery_waits_for_a_command_result(self):
        self.provider.write_text("""#!/usr/bin/env python3
import os, sys
from pathlib import Path
prompt = sys.stdin.read()
if os.environ["SWARM_NAME"] == "panel-1" and os.environ["SWARM_ATTEMPT"] == "1":
    mail = Path(os.environ["SWARM_MAIL"])
    (mail / "a.request").write_text('["run","git status","check"]')
    print("BLOCKED on git status")
else:
    print("PASS discovery" if "Phase: independent" in prompt else "PASS verification")
""")
        self.run_dir = self.run_dir.with_name("blocked")
        self.team("init", "review", "--provider", self.provider, "--wakes", "3")
        self.team("add", "panel", "audit", "--n", "2")
        self.team("run")
        phases = [w["phase"] for w in self.snapshot()["workers"].values()]
        self.assertEqual(phases, ["discovery"] * 2)
        self.team("allow", "c1")
        self.team("run")
        state = self.snapshot()
        self.assertEqual(state["wakes"], 0)
        attempts = [w["discovery_attempt"] for w in state["workers"].values()]
        self.assertEqual(attempts, [2, 1])
        for log, text in (("panel-1-2", "discovery"), ("panel-1-3", "verification")):
            report = (self.run_dir / f"logs/{log}.out").read_text()
            self.assertEqual(report.strip(), f"PASS {text}")

    def test_review_budget_and_manual_verification(self):
        self.team("add", "panel", "audit", "--n", "2", "--provider", "/bin/cat")
        self.team("run")
        state = self.snapshot()
        self.assertEqual(state["wakes"], 0)
        self.assertEqual(state["workers"]["panel-1"]["attempt"], 2)
        self.assertEqual(state["workers"]["panel-2"]["phase"], "awaiting verification")
        self.team("resume", "panel-2")
        self.team("run")
        self.assertTrue((self.run_dir / "mail/panel-2-2/panel-1.discovery").exists())
        self.assertEqual(self.snapshot()["wakes"], 0)

    def test_open_groups_keep_immediate_chat(self):
        self.team(
            "add",
            "panel",
            "audit",
            "--n",
            "2",
            "--workflow",
            "open",
            "--provider",
            "/bin/cat",
        )
        self.team("post", "lead", "@panel hello")
        self.team("run")
        brief = (self.run_dir / "logs/panel-1-1.in").read_text()
        self.assertIn("@panel hello", brief)
        self.assertIn("Issues:\nNone yet", brief)
        self.assertEqual(self.snapshot()["wakes"], 1)
        self.team(
            "add",
            "writers",
            "edit",
            "--n",
            "2",
            "--owns",
            "file-{i}",
            "--workflow",
            "two-phase",
            ok=False,
        )

    def test_two_worker_handoff_transcript(self):
        self.provider.write_text("""#!/usr/bin/env python3
import json, os
from pathlib import Path
mail = Path(os.environ["SWARM_MAIL"])
if os.environ["SWARM_NAME"] == "reviewer":
    assert "m2" in (mail / "pending").read_text()
    actions = [["ack", "m2"], ["reply", "m2", "Verified"]]
elif os.environ["SWARM_ATTEMPT"] == "1":
    actions = [["tell", "reviewer", "Fixture ready"], ["ask", "reviewer", "Verify?"]]
else:
    assert "[reply m2] Verified" in (mail / "inbox").read_text()
    actions = [["tell", "reviewer", "Thanks"]]
for i, action in enumerate(actions):
    (mail / f"{i}.request").write_text(json.dumps(action))
print("PASS")
""")
        self.run_dir = self.run_dir.with_name("handoff")
        self.team("init", "review", "--provider", self.provider, "--wakes", "3")
        self.team("add", "reviewer", "verify", "--on-call")
        self.team("add", "author", "request verification")
        self.team("run")
        state = self.snapshot()
        self.assertEqual(state["wakes"], 1)
        self.assertEqual(self.team("pending").strip(), "")
        self.assertEqual(
            [(r[1], r[2]) for r in state["board"]],
            [
                ("author", "@reviewer [tell m1] Fixture ready"),
                ("author", "@reviewer [ask m2] Verify?"),
                ("reviewer", "@author [ack m2]"),
                ("reviewer", "@author [reply m2] Verified"),
                ("author", "@reviewer [tell m5] Thanks"),
            ],
        )

    def test_direct_delivery_and_wake_budget(self):
        self.provider.write_text("""#!/usr/bin/env python3
import json, os
from pathlib import Path
if os.environ["SWARM_ATTEMPT"] == "2":
    mail = Path(os.environ["SWARM_MAIL"])
    for i, action in enumerate([["ack","m2"], ["reply","m2","Confirmed"]]):
        (mail / f"{i}.request").write_text(json.dumps(action))
print("PASS")
""")
        self.team("add", "other", "inspect")
        self.team("add", "reader", "inspect")
        self.team("run")
        self.team("tell", "reader", "FYI @other")
        self.team("run")
        self.assertEqual(self.snapshot()["wakes"], 1)
        self.team("ask", "reader", "Check @other")
        self.assertIn("m2", self.team("pending"))
        self.team("reply", "m2", "spoof", ok=False)
        self.team("run")
        self.assertEqual(self.team("pending").strip(), "")
        self.assertEqual(self.snapshot()["workers"]["other"]["attempt"], 1)
        self.assertEqual(self.team("board", "--to", "other").strip(), "")
        replies = json.loads(self.team("board", "--to", "lead", "--json"))
        self.assertEqual([r["message"]["kind"] for r in replies], ["ack", "reply"])
        self.assertEqual(replies[-1]["message"]["reply_to"], "m2")

    def test_request_answered_during_turn_does_not_wake_again(self):
        self.provider.write_text("""#!/usr/bin/env python3
import os, time
from pathlib import Path
mail = Path(os.environ["SWARM_MAIL"])
if os.environ["SWARM_ATTEMPT"] == "1":
    for _ in range(100):
        if "m1" in (mail / "pending").read_text():
            break
        time.sleep(.05)
    (mail / "answer.request").write_text('["reply","m1","Done"]')
print("PASS")
""")
        self.team("add", "reader", "inspect")
        with subprocess.Popen(
            [sys.executable, SCRIPTS / "swarm.py", self.run_dir, "run"], cwd=self.repo
        ) as proc:
            for _ in range(100):
                if (self.run_dir / "mail/reader-1/pending").exists():
                    break
                time.sleep(0.05)
            self.team("ask", "reader", "Ready?")
            self.assertEqual(proc.wait(timeout=10), 0)
        self.assertFalse(self.team("pending").strip())
        self.assertEqual(self.snapshot()["wakes"], 1)

    def test_ack_leaves_request_open_until_reply(self):
        self.provider.write_text("""#!/usr/bin/env python3
import os
from pathlib import Path
if os.environ["SWARM_ATTEMPT"] == "1":
    (Path(os.environ["SWARM_MAIL"]) / "a.request").write_text('["ask","lead","Proceed?"]')
print("PASS")
""")
        self.team("add", "reader", "inspect")
        self.team("run")
        self.team("ack", "m1")
        self.team("ack", "m1", ok=False)
        self.team("run")
        self.assertIn("acknowledged", self.team("pending"))
        self.assertEqual(self.snapshot()["wakes"], 1)
        self.team("reply", "m1", "yes")
        self.team("reply", "m1", "again", ok=False)
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["reader"]["attempt"], 2)
        self.assertFalse(self.team("pending").strip())

    def test_six_and_wake(self):
        for i in range(6):
            n = f"peer{i}"
            self.team("add", n, "write", "--provider", self.provider, "--owns", n)
        self.team(
            "add",
            "dup",
            "overlap",
            "--owns",
            "peer1/file",
            "--provider",
            self.provider,
            ok=False,
        )
        self.team("run")
        workers = json.loads(self.team("json"))["workers"]
        self.assertEqual([w["status"] for w in workers.values()], ["review"] * 6)
        self.team("post", "peer1", "@peer0 !wake confirm fixture")
        self.team("run")
        self.assertIn("confirm fixture", (self.run_dir / "peer0" / "peer0").read_text())
        self.team("post", "peer1", "@peer0 !wake again")
        self.team("run")
        self.assertEqual(
            json.loads(self.team("json"))["workers"]["peer0"]["attempt"], 2
        )
        self.assertFalse((self.repo / "peer0").exists())

    def test_stop_and_redirect(self):
        self.team("add", "slow", "sleep", "--provider", self.provider)
        script = SCRIPTS / "swarm.py"
        with subprocess.Popen(
            [sys.executable, script, self.run_dir, "run"], cwd=self.repo
        ) as proc:
            for _ in range(50):
                if (
                    json.loads(self.team("json"))["workers"]["slow"]["status"]
                    == "running"
                ):
                    break
                time.sleep(0.05)
            self.team("stop", "slow")
            self.assertEqual(proc.wait(timeout=5), 0)
        self.assertEqual(
            json.loads(self.team("json"))["workers"]["slow"]["status"], "stopped"
        )
        self.team("wake", "slow", "report only", "--provider", "/bin/cat")
        self.team("run")
        self.assertIn("report only", (self.run_dir / "logs/slow-2.out").read_text())

    def test_limits(self):
        self.team("add", "slow", "sleep", "--seconds", "1", "--provider", self.provider)
        self.team("add", "audit", "review", "--provider", self.provider)
        self.team("run")
        workers = json.loads(self.team("json"))["workers"]
        self.assertEqual(workers["slow"]["status"], "timeout")
        self.assertEqual(workers["audit"]["status"], "scope-error")

    def test_group_and_checkpoints(self):
        self.team(
            "add", "all", "inspect", "--n", "2", "--provider", "/bin/cat", ok=False
        )
        self.team(
            "add",
            "check",
            "inspect",
            "--tasks",
            "one",
            "two",
            "--mode",
            "branch",
            "--provider",
            "/bin/cat",
        )
        self.team("pause", "check")
        self.team("model", "check", "other")
        self.team("resume", "check")
        self.team("run")
        self.team(
            "add",
            "reader",
            "read",
            "--mode",
            "inherit",
            "--fork",
            "check-1",
            "--provider",
            "/bin/cat",
        )
        self.team("run")
        workers = self.snapshot()["workers"]
        self.assertEqual(workers["check-2"]["model"], "other")
        self.assertTrue((self.run_dir / "check-1" / ".git").is_dir())
        self.assertIn("inspect one", (self.run_dir / "logs/reader-1.in").read_text())
        self.team("kill", "check")
        self.team("resume", "check-1", ok=False)
        self.assertEqual(self.snapshot()["workers"]["reader"]["status"], "review")

    def test_delegation(self):
        self.run_dir = self.run_dir.with_name("delegates")
        self.team(
            "init",
            "helper test",
            "--provider",
            self.provider,
            "--helpers",
            "1",
            "--wakes",
            "1",
        )
        self.provider.write_text("""#!/usr/bin/env python3
import os,json
from pathlib import Path
if os.environ['SWARM_NAME']=='owner' and os.environ['SWARM_ATTEMPT']=='1':
    for i,req in enumerate([['add','child','verify'],['kill','sibling'],['add','extra','inspect']]):
        (Path(os.environ['SWARM_MAIL'])/f'{i}.request').write_text(json.dumps(req))
print("PASS")
""")
        for n in ("owner", "sibling"):
            self.team("add", n, "inspect", "--provider", self.provider)
        self.team("run")
        d = self.snapshot()
        self.assertEqual(d["workers"]["child"]["parent"], "owner")
        self.assertEqual(d["workers"]["owner"]["attempt"], 2)
        self.assertEqual(d["workers"]["sibling"]["status"], "review")
        self.assertNotIn("extra", d["workers"])
        self.assertIn("No authorized target", self.team("events"))

    def test_monitor(self):
        self.run_dir = self.run_dir.with_name("monitor-test")
        self.team(
            "init", "stall", "--provider", self.provider, "--stall", "1", "--wakes", "0"
        )
        self.team("add", "slow", "stall", "--seconds", "3", "--provider", self.provider)
        self.team("run")
        self.assertEqual(self.team("events").count("@monitor "), 1)

    def test_team_lead_receives_reports(self):
        self.team(
            "add", "captain", "lead", "--mode", "inherit", "--provider", "/bin/cat"
        )
        self.team("run")
        self.team(
            "add", "crew", "build", "--parent", "captain", "--provider", "/bin/cat"
        )
        self.team("add", "lost", "build", "--parent", "nobody", ok=False)
        self.team("run")
        workers = self.snapshot()["workers"]
        self.assertEqual(workers["crew"]["depth"], 2)
        self.assertEqual(workers["captain"]["attempt"], 2)
        self.assertIn("crew: ", (self.run_dir / "logs/captain-2.in").read_text())

    def test_partial_resume(self):
        self.team("add", "team", "inspect", "--n", "3", "--provider", "/bin/cat")
        path = self.run_dir / "state.json"
        d = json.loads(path.read_text())
        a, b, c = d["workers"].values()
        a.update(status="review", cursor=0)
        b.update(status="held", lease_error="pending")
        path.write_text(json.dumps(d))
        self.team("pause", "all")
        self.team("post", "lead", "@team-1 question")
        self.team("run")
        self.assertEqual(self.snapshot()["wakes"], 1)
        self.assertIn("team-2", self.team("resume", "all"))
        self.team("run")
        a, b, c = self.snapshot()["workers"].values()
        self.assertEqual((a["attempt"], b["attempt"], c["attempt"]), (0, 0, 1))

    def test_stop_cursor_and_pause_during_shutdown(self):
        import fcntl
        import signal

        script = SCRIPTS / "swarm.py"
        self.provider.write_text("""#!/bin/sh
if [ "$SWARM_ATTEMPT" = 1 ]; then sleep 10; fi
echo PASS
""")
        for n in ("first", "second"):
            self.team("add", n, "wait", "--provider", self.provider)
        with subprocess.Popen(
            [sys.executable, script, self.run_dir, "serve"], cwd=self.repo
        ) as proc:
            try:
                for _ in range(60):
                    if all(
                        w["status"] == "running"
                        for w in self.snapshot()["workers"].values()
                    ):
                        break
                    time.sleep(0.05)
                with (self.run_dir / "lock").open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    os.kill(proc.pid, signal.SIGSTOP)
                self.team("stop", "first")
                self.team("post", "lead", "@first check after stop")
                self.team("pause", "second")
                self.team("shutdown")
            finally:
                os.kill(proc.pid, signal.SIGCONT)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
        self.assertEqual(self.snapshot()["workers"]["second"]["status"], "held")
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["first"]["attempt"], 2)
        self.assertEqual(self.snapshot()["workers"]["second"]["attempt"], 1)

    def edit_state(self, change):
        path = self.run_dir / "state.json"
        d = json.loads(path.read_text())
        change(d)
        path.write_text(json.dumps(d))

    @unittest.skipIf(os.geteuid() == 0, "root can signal every process")
    def test_recovers_when_pid_belongs_to_another_user(self):
        self.team("add", "gone", "inspect", "--provider", "/bin/cat")
        self.edit_state(lambda d: d["workers"]["gone"].update(status="running", pid=1))
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["gone"]["status"], "stopped")

    def test_terminal_hangup_stops_workers(self):
        import contextlib
        import signal

        self.provider.write_text("#!/bin/sh\nexec sleep 10\n")
        self.team("add", "agent", "wait", "--provider", self.provider)
        with subprocess.Popen(
            [sys.executable, SCRIPTS / "swarm.py", self.run_dir, "run"], cwd=self.repo
        ) as proc:
            for _ in range(100):
                w = self.snapshot()["workers"]["agent"]
                if w["status"] == "running":
                    break
                time.sleep(0.05)
            self.assertEqual(w["status"], "running")
            proc.send_signal(signal.SIGHUP)
            proc.wait(timeout=15)
        status = self.snapshot()["workers"]["agent"]["status"]
        if status == "running":
            with contextlib.suppress(ProcessLookupError):
                os.killpg(w["pid"], signal.SIGKILL)
        self.assertEqual(status, "stopped")

    def test_failed_launch_keeps_undelivered_input(self):
        self.provider.write_text("#!/bin/sh\necho PASS\n")
        self.team(
            "add", "captain", "lead", "--mode", "inherit", "--provider", self.provider
        )
        self.team("run")

        def deliver(d):
            d["workers"]["captain"]["reports"] = ["crew: built it"]
            d["commands"] = [
                {
                    "worker": "captain",
                    "command": "true",
                    "reason": "check",
                    "status": "passed",
                    "exit": 0,
                    "delivered": False,
                    "ended": time.time(),
                }
            ]

        self.edit_state(deliver)
        self.team("post", "lead", "@captain use port 8080")
        self.provider.chmod(0o600)
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["captain"]["status"], "failed")
        self.provider.chmod(0o700)
        self.team("resume", "captain")
        self.team("run")
        prompt = (self.run_dir / "logs/captain-3.in").read_text()
        self.assertIn("crew: built it", prompt)
        self.assertIn("c1 passed exit 0", prompt)
        followup = prompt.split("Follow-up:\n")[1].split("Members:")[0]
        self.assertIn("use port 8080", followup)

    def test_finished_worker_leaves_no_processes(self):
        self.provider.write_text("""#!/bin/sh
(sleep 2; touch "$SWARM_RUN/late") &
echo PASS
""")
        self.team("add", "agent", "inspect", "--provider", self.provider)
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["agent"]["status"], "review")
        time.sleep(2.2)
        self.assertFalse((self.run_dir / "late").exists())

    def test_publish_writes_only_changed_files(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.pop, 0)
        import runtime

        self.team("add", "agent", "inspect", "--provider", "/bin/cat")
        d = self.snapshot()
        mail = self.run_dir / "mail"
        rows, sent = [], {}

        def publish():
            shared = runtime.overview(d, rows)
            runtime.publish(self.run_dir, mail, d, rows, "agent", shared, sent)
            return {p.name: p.stat().st_ino for p in mail.iterdir()}

        first = publish()
        self.assertEqual(publish(), first)
        rows.append(["2026-01-01 00:00:00", "lead", "@agent look"])
        d["workers"]["agent"]["notice"] = "Check the board"
        second = publish()
        changed = {name for name in first if first[name] != second[name]}
        self.assertEqual(changed, {"board", "inbox", "messages.json", "notice"})
        self.assertIn("@agent look", (mail / "inbox").read_text())
        self.assertEqual((mail / "notice").read_text(), "Check the board")

    def test_publish_hides_the_team_during_discovery(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.pop, 0)
        import runtime

        self.team("add", "panel", "audit", "--n", "2", "--provider", "/bin/cat")
        d = self.snapshot()
        mail = self.run_dir / "mail"
        rows, sent = [["2026-01-01 00:00:00", "lead", "@panel early verdict"]], {}

        def publish():
            shared = runtime.overview(d, rows) | {"later": "early verdict"}
            runtime.publish(self.run_dir, mail, d, rows, "panel-1", shared, sent)
            return {p.name: p.read_text() for p in mail.iterdir()}

        files = publish()
        self.assertNotIn("early verdict", "".join(files.values()))
        self.assertNotIn("panel-2", "".join(files.values()))
        d["workers"]["panel-1"]["phase"] = "verification"
        files = publish()
        self.assertIn("early verdict", files["board"])
        self.assertIn("early verdict", files["inbox"])
        self.assertIn("panel-2", files["status"])

    def test_nul_in_prompt_does_not_crash_launch(self):
        from unittest.mock import patch

        fake = self.repo.parent / "agy"
        fake.write_text("""#!/bin/sh
for last; do :; done
printf '%s\\n' "$last"
""")
        fake.chmod(0o700)
        with patch.dict(
            os.environ, {"PATH": str(fake.parent) + os.pathsep + os.environ["PATH"]}
        ):
            self.team("add", "agent", "inspect", "--provider", "agy")
            self.edit_state(
                lambda d: d["workers"]["agent"].update(
                    task="in\0spect", checkpoint="ear\0lier"
                )
            )
            self.team("run")
        self.assertEqual(self.snapshot()["workers"]["agent"]["status"], "review")
        output = (self.run_dir / "logs/agent-1.out").read_text()
        self.assertIn("Assignment: inspect\n", output)
        self.assertIn("Prior checkpoint:\nearlier\n", output)

    def test_nul_in_model_fails_only_that_launch(self):
        self.provider.write_text("#!/bin/sh\necho PASS\n")
        for n in ("bad", "good"):
            self.team("add", n, "inspect", "--provider", self.provider)
        self.edit_state(lambda d: d["workers"]["bad"].update(model="a\0b"))
        self.team("run")
        workers = self.snapshot()["workers"]
        self.assertEqual(workers["bad"]["status"], "failed")
        self.assertEqual(workers["good"]["status"], "review")

    def test_deeply_nested_request_is_rejected(self):
        self.provider.write_text(f"""#!{sys.executable}
import os, time
from pathlib import Path
draft = Path(os.environ["SWARM_MAIL"]) / "draft"
draft.write_text("[" * 16000 + "]" * 16000)
draft.rename(draft.with_name("a.request"))
time.sleep(1)
print("PASS")
""")
        self.team("add", "agent", "inspect", "--provider", self.provider)
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["agent"]["status"], "review")
        self.assertIn("Request from agent rejected", self.team("events"))

    def test_incomplete_provider_config_rejects_helper(self):
        from unittest.mock import patch

        home = self.repo.parent
        (home / ".config/swarm").mkdir(parents=True)
        self.provider.write_text("""#!/bin/sh
for config in '{"x":{}}' '[]'; do
  echo "$config" > "$HOME/.config/swarm/providers.json"
  printf '%s' '["add","child","verify"]' > "$SWARM_MAIL/draft"
  mv "$SWARM_MAIL/draft" "$SWARM_MAIL/a.request"
  while [ -e "$SWARM_MAIL/a.request" ]; do sleep 0.1; done
done
echo PASS
""")
        with patch.dict(os.environ, {"HOME": str(home)}):
            self.team("add", "agent", "inspect", "--provider", self.provider)
            self.edit_state(lambda d: d.update(helpers=1))
            self.team("run")
        d = self.snapshot()
        self.assertEqual(d["workers"]["agent"]["status"], "review")
        self.assertNotIn("child", d["workers"])
        self.assertEqual(d["helpers"], 1)
        self.assertEqual(self.team("events").count("Request from agent rejected"), 2)

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                *args,
            ],
            cwd=self.repo,
            text=True,
        ).strip()

    def test_reader_starts_after_the_project_moves(self):
        self.team(
            "add", "reader", "read", "--mode", "inherit", "--provider", "/bin/cat"
        )
        self.team("run")
        first = (self.run_dir / "logs/reader-1.in").read_text()
        self.assertNotIn("This checkout moved", first)
        self.git("commit", "-q", "--allow-empty", "-m", "next")
        self.team("wake", "reader", "read again")
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["reader"]["status"], "review")
        second = (self.run_dir / "logs/reader-2.in").read_text()
        self.assertIn("This checkout moved", second)

    def test_status_explains_a_failed_member(self):
        self.provider.write_text("#!/bin/sh\nexit 3\n")
        self.team("add", "broken", "build")
        self.team(
            "add", "absent", "build", "--provider", "/bin/cat", "--mode", "branch"
        )
        self.edit_state(lambda d: d["workers"]["absent"].update(base="0" * 40))
        self.team("run")
        status = self.team("status")
        self.assertIn("exit 3, see logs/broken-1.err", status)
        self.assertEqual(self.snapshot()["workers"]["absent"]["status"], "failed")
        self.assertIn("dispatcher offline", status)

    def test_report_does_not_restart_stopped_team_lead(self):
        self.team(
            "add", "captain", "lead", "--mode", "inherit", "--provider", "/bin/cat"
        )
        self.team("run")
        self.team(
            "add", "crew", "build", "--parent", "captain", "--provider", "/bin/cat"
        )
        self.team("stop", "captain")
        self.team("run")
        d = self.snapshot()
        self.assertEqual(d["workers"]["crew"]["status"], "review")
        self.assertEqual(d["workers"]["captain"]["status"], "stopped")
        self.assertEqual(d["workers"]["captain"]["attempt"], 1)
        self.assertEqual(d["wakes"], 1)
        self.team("post", "lead", "@captain continue")
        self.team("run")
        self.assertIn("crew: ", (self.run_dir / "logs/captain-2.in").read_text())

    def test_report_starts_on_call_team_lead(self):
        self.team("add", "captain", "lead", "--on-call", "--provider", "/bin/cat")
        self.team(
            "add", "crew", "build", "--parent", "captain", "--provider", "/bin/cat"
        )
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["captain"]["attempt"], 1)

    def test_team_lead_gets_every_report(self):
        self.team("add", "captain", "lead", "--provider", "/bin/cat")
        reports = [f"crew-{i}: start{i} " + "x" * 1180 for i in range(1, 5)]
        self.edit_state(lambda d: d["workers"]["captain"].update(reports=reports))
        self.team("run")
        prompt = (self.run_dir / "logs/captain-1.in").read_text()
        for i in range(1, 5):
            self.assertIn(f"crew-{i}: start{i} ", prompt)

    def test_report_does_not_start_stopped_on_call_lead(self):
        self.team("add", "captain", "lead", "--on-call", "--provider", "/bin/cat")
        self.team(
            "add", "crew", "build", "--parent", "captain", "--provider", "/bin/cat"
        )
        self.team("stop", "captain")
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["captain"]["attempt"], 0)

    def test_on_call_member_ignores_mentions_before_it_joined(self):
        self.team("add", "builder", "build", "--provider", "/bin/cat")
        self.team("post", "lead", "@builder finish, then @security will review")
        self.team("add", "security", "review", "--on-call", "--provider", "/bin/cat")
        self.team("run")
        d = self.snapshot()
        self.assertEqual(d["workers"]["security"]["attempt"], 0)
        self.assertEqual(d["wakes"], 1)
        self.team("post", "lead", "@security review now")
        self.team("run")
        self.assertEqual(self.snapshot()["workers"]["security"]["attempt"], 1)

    def test_branch_starts_after_base_was_amended(self):
        self.git("commit", "-q", "--amend", "--allow-empty", "-m", "amended")
        self.team("add", "clone", "read", "--mode", "branch", "--provider", "/bin/cat")
        self.team("run")
        d = self.snapshot()
        self.assertEqual(d["workers"]["clone"]["status"], "review", self.team("events"))
        head = self.git("-C", str(self.run_dir / "clone"), "rev-parse", "HEAD")
        self.assertEqual(head, d["base"])


if __name__ == "__main__":
    unittest.main()
