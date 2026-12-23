import json
import os
import unittest

from tests.support import SCRIPTS, SwarmTest


class ComputeTest(SwarmTest):
    def test_compute(self):
        import os
        import unittest.mock

        home = self.repo.parent
        config = home / ".config/swarm"
        config.mkdir(parents=True)
        hook = home / "hook"
        hook.write_text('#!/bin/sh\necho "$1" >> "$SWARM_LEASE"\n')
        hook.chmod(0o700)
        self.provider.write_text("""#!/bin/sh
echo '{"usd":0.025}' > "$SWARM_USAGE"
echo PASS
""")
        (config / "providers.json").write_text(
            json.dumps(
                {"remote": {"executable": str(self.provider), "provisioner": str(hook)}}
            )
        )
        with unittest.mock.patch.dict(os.environ, {"HOME": str(home)}):
            self.team("add", "demo", "verify", "--provider", "remote")
            self.team("run")
        self.assertEqual(self.snapshot()["workers"]["demo"]["reported_usd"], 0.025)
        self.assertEqual(
            (self.run_dir / "logs/demo-1.lease").read_text().splitlines(),
            ["acquire", "release"],
        )

    def test_group_recovery_and_lease(self):
        self.team("add", "group", "task", "--n", "4", "--provider", "/bin/cat")
        path = self.run_dir / "state.json"
        d = self.snapshot()
        d.pop("board")
        a, b, c, e = d["workers"].values()
        a.update(status="review")
        b.update(status="failed")
        c.update(status="running", pid=99999999)
        e.update(status="stopping", retire=True, pid=99999999, provisioner="/missing")
        path.write_text(json.dumps(d))
        self.team("recover", "group-4")
        self.team("pause", "group")
        self.team("recover", "group-3")
        self.assertEqual(self.snapshot()["workers"]["group-3"]["status"], "held")
        self.team("resume", "group")
        workers = self.snapshot()["workers"]
        self.assertEqual(
            [w["status"] for w in workers.values()],
            ["review", "failed", "queued", "killed"],
        )
        self.assertIn("lease_error", workers["group-4"])
        self.team("wake", "group-4", "again", ok=False)

    def test_compute_diagnostics(self):
        import unittest.mock

        home = self.repo.parent
        config = home / ".config/swarm"
        config.mkdir(parents=True)
        hook = home / "hook"
        hook.write_text('#!/bin/sh\necho "$1 diagnostic" >&2\ntest "$1" = acquire\n')
        hook.chmod(0o700)
        self.provider.write_text("""#!/bin/sh
echo '{"usd":true}' > "$SWARM_USAGE"
echo PASS
""")
        (config / "providers.json").write_text(
            json.dumps(
                {"remote": {"executable": str(self.provider), "provisioner": str(hook)}}
            )
        )
        with unittest.mock.patch.dict(os.environ, {"HOME": str(home)}):
            self.team("add", "demo", "inspect", "--provider", "remote")
            self.team("run")
        w = self.snapshot()["workers"]["demo"]
        self.assertTrue(w["usage_error"])
        self.assertIn("lease_error", w)
        self.assertNotIn("reported_usd", w)
        self.team("resume", "demo", ok=False)
        self.assertEqual(
            (self.run_dir / "logs/demo-1.err").read_text().splitlines(),
            ["acquire diagnostic", "release diagnostic"],
        )

        self.team("retry-release", "demo", ok=False)
        hook.write_text("#!/bin/sh\nexit 0\n")
        self.team("retry-release", "demo")
        self.provider.write_text("#!/bin/sh\necho PASS\n")
        self.team("resume", "demo")
        self.team("run")
        w = self.snapshot()["workers"]["demo"]
        self.assertNotIn("usage_error", w)
        self.assertNotIn("lease_error", w)
        self.assertEqual(w["status"], "review")

    def test_failed_acquire_and_release(self):
        from unittest.mock import patch

        home = self.repo.parent
        config = home / ".config/swarm"
        config.mkdir(parents=True)
        (config / "providers.json").write_text(
            json.dumps(
                {"fixture": {"executable": "/bin/cat", "provisioner": "/usr/bin/false"}}
            )
        )
        with patch.dict(os.environ, {"HOME": str(home)}):
            self.team("add", "example", "inspect", "--provider", "fixture")
            self.team("run")
        worker = self.snapshot()["workers"]["example"]
        self.assertTrue(worker["lease_error"])
        self.assertTrue(worker["launch_error"])
        self.assertIn("failed release for example", self.team("events"))
        self.assertEqual(self.snapshot()["board"], [])

    def test_deeply_nested_usage_is_an_error(self):
        import sys
        from unittest.mock import patch

        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.pop, 0)
        import compute

        (self.repo / "usage.json").write_text("[" * 4096)
        worker = {}
        with patch.object(compute.json, "loads", side_effect=RecursionError):
            compute.usage(worker, self.repo)
        self.assertEqual(worker, {"usage_error": True})


if __name__ == "__main__":
    unittest.main()
