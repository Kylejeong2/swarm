"""Optional external compute leases for configured adapters."""

import json
import math
import subprocess


def lease(path, action, env):
    with open(env["SWARM_LEASE"].removesuffix(".lease") + ".err", "a") as err:
        subprocess.run(
            [path, action],
            stderr=err,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            check=True,
            timeout=20,
        )


def start(argv, env, w, **kwargs):
    hook = w.get("provisioner")
    if not hook:
        return subprocess.Popen(argv, env=env, **kwargs)
    try:
        lease(hook, "acquire", env)
        return subprocess.Popen(argv, env=env, **kwargs)
    except (OSError, subprocess.SubprocessError):
        release(w, env)
        raise


def release(w, env):
    if w.get("provisioner"):
        try:
            lease(w["provisioner"], "release", env)
            w.pop("lease_error", None)
        except (OSError, subprocess.SubprocessError):
            w["lease_error"] = env["SWARM_LEASE"]


def usage(w, mail):
    w.pop("usage_error", None)
    path = mail / "usage.json"
    if not path.exists():
        return
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 4096:
            raise ValueError
        value = json.loads(path.read_text())["usd"]
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or value < 0
            or not math.isfinite(value)
        ):
            raise ValueError
        w["reported_usd"] = w.get("reported_usd", 0) + value
        w["metered_turns"] = w.get("metered_turns", 0) + 1
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
        RecursionError,
    ):
        w["usage_error"] = True
