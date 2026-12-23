import json
import os
import subprocess
import sys
import unittest

from tests.support import SCRIPTS, SwarmTest


class InterfaceTest(SwarmTest):
    def test_agy_print_argument(self):
        from unittest.mock import patch

        fake = self.repo.parent / "agy"
        fake.write_text("""#!/usr/bin/env python3
import sys
assert sys.argv[-2] == "--print"
assert "Assignment: inspect" in sys.argv[-1]
assert not sys.stdin.read()
print("PASS")
""")
        fake.chmod(0o700)
        with patch.dict(
            os.environ, {"PATH": str(fake.parent) + os.pathsep + os.environ["PATH"]}
        ):
            self.team("add", "operator", "inspect", "--provider", "agy")
            self.team("run")
        self.assertEqual(self.snapshot()["workers"]["operator"]["status"], "review")

    def test_board_filters_and_member_validation(self):
        self.team("add", "reader", "inspect", "--provider", "/bin/cat")
        self.team("add", "reader2", "inspect", "--provider", "/bin/cat")
        self.team("post", "lead", "no recipient", ok=False)
        self.team("post", "lead", "@unknown hello", ok=False)
        self.team("post", "lead", "@reader " + "z" * 280, ok=False)
        self.team("post", "lead", "@reader2 Verify CRLF")
        self.team("post", "reader2", "@reader Check CRLF")
        self.team("post", "lead", "@all compare notes")
        self.team("run")
        rows = json.loads(
            self.team("board", "crlf", "--to", "reader", "--from", "reader2", "--json")
        )
        self.assertEqual([r["id"] for r in rows], [2])
        self.assertEqual(len(self.snapshot()["board"]), 3)
        self.assertEqual(
            json.loads(self.team("board", "--after", "1", "--limit", "1", "--json")),
            rows,
        )
        script = SCRIPTS / "swarm.py"
        mail = self.run_dir / "mail/reader-1"
        client = [sys.executable, script, "member", mail]
        inbox = json.loads(subprocess.check_output([*client, "inbox", "--json"]))
        self.assertEqual([r["id"] for r in inbox], [2, 3])
        filtered = json.loads(
            subprocess.check_output(
                [
                    *client,
                    "inbox",
                    "crlf",
                    "--from",
                    "reader2",
                    "--to",
                    "reader",
                    "--after",
                    "0",
                    "--limit",
                    "1",
                    "--json",
                ]
            )
        )
        self.assertEqual(filtered, rows)
        self.team(
            "add",
            "large",
            "test",
            "--tasks",
            *(["task"] * 31),
            "--provider",
            "/bin/cat",
            ok=False,
        )
        self.assertEqual(len(self.snapshot()["workers"]), 2)
        for args in (["post", "reader", "@lead bad"], ["invalid"], ["status", "arg"]):
            self.assertNotEqual(
                subprocess.run(
                    [*client, *args], check=False, capture_output=True
                ).returncode,
                0,
            )
        self.assertFalse(list(mail.glob("*.request")))

    def test_orchestrator_provider(self):
        from unittest.mock import patch

        home = self.repo.parent
        for name in ("codex", "claude", "agy"):
            (home / name).symlink_to(self.provider)
        env = {"HOME": str(home), "PATH": str(home) + os.pathsep + os.environ["PATH"]}
        for marker, provider in (
            ("CODEX_THREAD_ID", "codex"),
            ("CLAUDECODE", "claude"),
            ("AGY_SESSION_ID", "agy"),
            ("SWARM_PROVIDER", "claude"),
        ):
            with (
                self.subTest(marker=marker),
                patch.dict(os.environ, {**env, marker: provider}, clear=True),
            ):
                self.run_dir = home / marker
                self.team("create", "review", "--model", "pinned")
                self.team("add", "review", "verify", "--n", "6")
                d = self.snapshot()
                self.assertEqual(
                    {w["provider"] for w in d["workers"].values()}, {provider}
                )
                self.team("add", "explicit", "inspect", "--provider", self.provider)
                self.assertEqual(self.snapshot()["workers"]["explicit"]["model"], "")
        with patch.dict(os.environ, env, clear=True):
            self.run_dir = home / "ambiguous"
            self.team("create", "review", ok=False)
            os.environ.update(CODEX_SESSION_ID="a", CLAUDECODE="1")
            self.team("create", "review", ok=False)
            self.team("create", "review", "--provider", "claude")
            self.assertEqual(self.snapshot()["provider"], "claude")

    def failure(self, *args):
        r = subprocess.run(
            [sys.executable, SCRIPTS / "swarm.py", self.run_dir, *args],
            cwd=self.repo,
            check=False,
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("Traceback", r.stderr)
        return r.stderr

    def adapter(self, body):
        path = self.repo.parent / "adapter"
        path.write_text("#!/bin/sh\ncat >/dev/null\n" + body)
        path.chmod(0o700)
        return path

    def test_name_errors_state_the_reason(self):
        self.team("add", "reader", "inspect", "--provider", "/bin/cat")
        for name, reason in (
            ("dispatcher", "reserved"),
            ("coordinator-1", "reserved"),
            ("Reader", "lowercase"),
            ("reader", "already used"),
        ):
            for extra in ((), ("--n", "2")):
                with self.subTest(name=name, extra=extra):
                    error = self.failure(
                        "add", name, "inspect", "--provider", "/bin/cat", *extra
                    )
                    self.assertIn(reason, error)

    def test_patch_folder_name_is_reserved(self):
        self.team("add", "patches", "inspect", "--provider", "/bin/cat", ok=False)

    def test_broken_unicode_request_keeps_dispatcher_alive(self):
        provider = self.adapter(
            """printf '%s' '["post","@lead done \\ud83d"]' > "$SWARM_MAIL/a.draft"
mv "$SWARM_MAIL/a.draft" "$SWARM_MAIL/a.request"
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
  [ -e "$SWARM_MAIL/a.result" ] && break
  sleep 0.2
done
echo PASS
"""
        )
        self.team("add", "reader", "inspect", "--provider", provider)
        self.team("run")
        d = self.snapshot()
        self.assertEqual(d["workers"]["reader"]["status"], "review")
        self.assertEqual(d["board"], [])
        result = json.loads((self.run_dir / "mail/reader-1/a.result").read_text())
        self.assertFalse(result["ok"])

    def test_nul_request_is_rejected(self):
        provider = self.adapter(
            """printf '%s' '["post","@lead done \\u0000"]' > "$SWARM_MAIL/a.draft"
mv "$SWARM_MAIL/a.draft" "$SWARM_MAIL/a.request"
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
  [ -e "$SWARM_MAIL/a.result" ] && break
  sleep 0.2
done
echo PASS
"""
        )
        self.team("add", "reader", "inspect", "--provider", provider)
        self.team("run")
        d = self.snapshot()
        self.assertEqual(d["workers"]["reader"]["status"], "review")
        self.assertEqual(d["board"], [])
        result = json.loads((self.run_dir / "mail/reader-1/a.result").read_text())
        self.assertFalse(result["ok"])

    def test_undecodable_argument_is_rejected(self):
        for args in (
            ("add", "reader", b"caf\xe9", "--provider", "/bin/cat"),
            ("post", "lead", b"@lead caf\xe9"),
        ):
            with self.subTest(action=args[0]):
                self.assertIn("UTF-8", self.failure(*args))
        d = self.snapshot()
        self.assertEqual(d["workers"], {})
        self.assertEqual(d["board"], [])

    def test_broken_provider_file(self):
        from unittest.mock import patch

        config = self.repo.parent / ".config/swarm/providers.json"
        config.parent.mkdir(parents=True)
        provider = self.adapter(
            """printf '{' > "$HOME/.config/swarm/providers.json"
sleep 1
echo PASS
"""
        )
        with patch.dict(os.environ, {"HOME": str(self.repo.parent)}):
            self.team("add", "reader", "inspect", "--provider", provider)
            self.team("run")
            self.assertEqual(self.snapshot()["workers"]["reader"]["status"], "review")
            for text in (
                "{",
                "[]",
                '{"local": {}}',
                '{"codex": []}',
                '{"local": {"executable": "/bin/cat", "provisioner": 5}}',
            ):
                with self.subTest(text=text):
                    config.write_text(text)
                    self.assertIn("providers.json", self.failure("models"))
                    self.assertIn(
                        "providers.json",
                        self.failure("add", "next", "inspect", "--provider", "local"),
                    )

    def test_member_without_mail_directory(self):
        r = subprocess.run(
            [sys.executable, SCRIPTS / "swarm.py", "member"],
            check=False,
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("mail directory", r.stderr)

    def test_broken_state_file(self):
        path = self.run_dir / "state.json"
        for text in ("{", "", "[]"):
            path.write_text(text)
            for args in (("status",), ("post", "lead", "@all hello")):
                with self.subTest(text=text, action=args[0]):
                    self.assertIn("state.json", self.failure(*args))
            self.assertEqual(path.read_text(), text)

    def test_broken_provider_file_keeps_mcp_server_alive(self):
        home = self.repo.parent
        config = home / ".config/swarm/providers.json"
        config.parent.mkdir(parents=True)
        config.write_text('{"local": {"executable": "relative"}}')
        code = """
import sys, types
class Server:
    def __init__(self, *args, **kwargs): pass
    def tool(self): return lambda f: f
for name in ("mcp", "mcp.server", "mcp.server.fastmcp"):
    sys.modules[name] = types.ModuleType(name)
sys.modules["mcp.server.fastmcp"].FastMCP = Server
sys.modules["mcp.server.fastmcp"].Context = object
import bridge
for call in (bridge.swarm_models, lambda: bridge.check_provider("local")):
    try:
        call()
    except ValueError as error:
        assert "providers.json" in str(error)
    else:
        raise AssertionError("accepted")
print("alive")
"""
        r = subprocess.run(
            [sys.executable, "-c", code],
            cwd=self.repo,
            env={**os.environ, "HOME": str(home), "PYTHONPATH": str(SCRIPTS)},
            check=False,
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(r.stdout.strip(), "alive", r.stderr)

    def test_partial_board_line_does_not_brick_the_run(self):
        self.team("add", "reader", "inspect", "--provider", "/bin/cat")
        self.team("post", "lead", "@all first")
        with (self.run_dir / "board/posts").open("a") as f:
            f.write('["2026-01-01 00:00:00", "lead", "@all par')
        self.team("post", "lead", "@all second")
        self.team("run")
        d = self.snapshot()
        self.assertEqual([r[2] for r in d["board"]], ["@all first", "@all second"])
        self.assertEqual(d["workers"]["reader"]["status"], "review")

    def test_run_directory_can_be_reused_after_deletion(self):
        import shutil

        for _ in range(2):
            self.team("add", "reader", "inspect", "--provider", "/bin/cat")
            self.team("run")
            self.assertEqual(self.snapshot()["workers"]["reader"]["status"], "review")
            shutil.rmtree(self.run_dir)
            self.team("init", "test", "--provider", self.provider)

    def test_post_names_members_it_cannot_wake(self):
        self.team("add", "crew", "build", "--n", "3")
        self.team("pause", "crew-1")
        self.team("kill", "crew-2")
        self.assertIn("Run resume crew-1", self.team("post", "lead", "@crew-1 go"))
        self.assertIn("retired", self.team("post", "lead", "@crew-2 go"))
        self.assertEqual(self.team("post", "lead", "@crew-3 go"), "")
        self.team("stop", "crew-3")
        self.edit_wakes(0)
        self.assertIn("No automatic wakes", self.team("post", "lead", "@crew-3 go"))

    def edit_wakes(self, count):
        path = self.run_dir / "state.json"
        d = json.loads(path.read_text())
        path.write_text(json.dumps(d | {"wakes": count}))


if __name__ == "__main__":
    unittest.main()
