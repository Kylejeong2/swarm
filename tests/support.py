import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/swarm/scripts"


class SwarmTest(unittest.TestCase):
    def setUp(self):
        mail = os.environ.pop("SWARM_MAIL", None)
        if mail is not None:
            self.addCleanup(os.environ.__setitem__, "SWARM_MAIL", mail)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.repo = root / "repo"
        self.run_dir = root / "team"
        self.provider = root / "fake"
        self.provider.write_text("""#!/usr/bin/env python3
import os, time, sys
from pathlib import Path
brief=sys.stdin.read()
name=os.environ['SWARM_NAME']
if name=='slow':
    time.sleep(10)
if name.startswith('peer'):
    mark=Path(os.environ['SWARM_RUN'])/'board'/name
    mark.touch()
    end=time.time()+5
    while len(list(mark.parent.glob('peer*')))<6:
        assert time.time()<end
        time.sleep(.05)
Path(name).write_text(brief)
print('PASS')
""")
        self.provider.chmod(0o700)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "commit",
                "-qm",
                "start",
                "--allow-empty",
            ],
            cwd=self.repo,
            check=True,
        )
        self.team("init", "test", "--provider", self.provider, "--wakes", "1")

    def team(self, *args, ok=True):
        script = SCRIPTS / "swarm.py"
        r = subprocess.run(
            [sys.executable, script, self.run_dir, *args],
            cwd=self.repo,
            check=False,
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        return r.stdout

    def snapshot(self):
        return json.loads(self.team("json"))
