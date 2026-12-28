"""Relays. One worker at a time on a scored task, each starting fresh from the best files."""

import contextlib
import json
import math
import os
import shlex
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

import commands
from issues import difference
from team import SCRIPT, command, git, host_provider, require, validate

STRIKES = 2


def index(repo, tree, path, *steps):
    """Run git steps against a temporary index that starts at tree."""
    env = dict(os.environ, GIT_INDEX_FILE=str(path))
    out = ""
    for step in (("read-tree", tree), *steps):
        out = sp.check_output(["git", "-C", repo, *step], env=env, text=True).strip()
    return out


def export(d, target, files):
    """Write the base commit to target without Git history, then add the kept files."""
    target.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        index(
            d["repo"],
            d["base"],
            Path(tmp) / "index",
            ("checkout-index", "-a", f"--prefix={target}/"),
        )
    write(target, files)


def write(target, files):
    for name, body in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)


def collect(tree, keep):
    files = {}
    for name in keep:
        path = tree / name
        require(
            path.resolve() == path and path.is_file(),
            f"{name} must stay a regular file",
        )
        files[name] = path.read_bytes()
    return files


def read_score(text):
    lines = text.strip().splitlines()
    try:
        value = float(lines[-1])
    except (IndexError, ValueError):
        value = math.nan
    require(math.isfinite(value), "The last line of output must be the score")
    return value


def evaluate(root, d, files, tick=lambda: None):
    """Score files in a clean copy of the base commit. Returns score, problem, output."""
    d["evaluations"] += 1
    log = root / "logs" / f"score-{d['evaluations']}.out"
    errors = log.with_suffix(".err")
    copy = root / "scoring"
    shutil.rmtree(copy, ignore_errors=True)
    score, problem = None, ""
    try:
        export(d, copy, files)
        with log.open("w") as out, errors.open("w") as err:
            proc = sp.Popen(
                commands.parse(d["score"]),
                cwd=copy,
                env=commands.environment(),
                stdin=sp.DEVNULL,
                stdout=out,
                stderr=err,
                start_new_session=True,
            )
            end = time.monotonic() + d["score_seconds"]
            try:
                while proc.poll() is None:
                    size = log.stat().st_size + errors.stat().st_size
                    if time.monotonic() > end or size > commands.MAX_OUTPUT:
                        problem = "The scorer reached its time or output limit"
                        break
                    tick()
                    time.sleep(0.05)
            finally:
                code = commands.end_group(proc)
        if not problem and code:
            problem = f"The scorer ended with exit {code}"
        if not problem:
            score = read_score(log.read_text(errors="replace"))
    except (OSError, SystemExit) as error:
        problem = str(error)
    finally:
        shutil.rmtree(copy, ignore_errors=True)
    output = "".join(
        p.read_text(errors="replace")[-2000:] for p in (log, errors) if p.exists()
    )
    return score, problem, output


def better(d, score):
    return score < d["best"] if d["direction"] == "min" else score > d["best"]


def save(root, d):
    tmp = root / "relay.tmp"
    tmp.write_text(json.dumps(d, indent=2))
    tmp.replace(root / "relay.json")


def keep_best(root, d, files, score):
    write(root / "best", files)
    with tempfile.TemporaryDirectory() as tmp:
        steps = []
        for name in files:
            mode = git(d["repo"], "ls-tree", d["base"], "--", name).split()[0]
            blob = git(
                d["repo"],
                "hash-object",
                "-w",
                f"--path={name}",
                "--",
                str(root / "best" / name),
            )
            steps.append(("update-index", "--cacheinfo", f"{mode},{blob},{name}"))
        tree = index(d["repo"], d["base"], Path(tmp) / "index", *steps, ("write-tree",))
    (root / "best.patch").write_bytes(difference(d["repo"], d["base"], tree))
    d["best"] = score
    save(root, d)


def brief(d, mail):
    helper = shlex.join([sys.executable, str(SCRIPT), "member", str(mail), "score"])
    goal = "Lower" if d["direction"] == "min" else "Higher"
    return f"""Goal: {d["goal"]}
{goal} scores are better. The files here score {d["best"]:g} now.
You may change only these files: {", ".join(d["keep"])}
Changes to any other file are discarded, including helper scripts and tests.

To get a score, run: {helper}
If you cannot run commands, write a new file named NAME.request in {mail}
containing ["score"]. Read NAME.result beside it for the answer. Use a new NAME each time.
Scoring uses a clean copy of the project with your files added. The scorer is: {d["score"]}
It has up to {d["score_seconds"]} seconds. Wait for the result before you edit the files again.
Each new best is saved automatically. Get a score early and after every promising change.

You have {d["seconds"]} seconds, including scoring. The session can end at any moment.
Rethinking the approach is welcome. Do not stop at a small improvement while time remains.
No commits, publishing, spending, external messages or secrets. No nested agents.
Your files are scored once more when you finish.
""".replace("\0", "")


def stage(d, folder, best):
    """Make a checkout with one commit, so no earlier work can be read from its history."""
    tree = folder / "work"
    export(d, tree, best)
    identity = ("-c", "user.name=Swarm", "-c", "user.email=swarm@localhost")
    quiet = ("-c", "core.hooksPath=/dev/null", "-c", "commit.gpgSign=false")
    git(tree, "init", "-q", "--template=")
    git(tree, "add", "-A", "-f")
    git(tree, *identity, *quiet, "commit", "-q", "--allow-empty", "-m", "Start")
    return tree


def answer(path, outcome):
    path.unlink(missing_ok=True)
    draft = path.with_suffix(".tmp")
    draft.unlink(missing_ok=True)
    draft.write_text(json.dumps(outcome))
    draft.replace(path.with_suffix(".result"))


def run_leg(root, d, best):
    number = len(d["legs"]) + 1
    folder = root / f"leg-{number}"
    mail = folder / "mail"
    mail.mkdir(parents=True)
    leg = {"status": "running", "start": d["best"], "scores": []}
    d["legs"].append(leg)
    save(root, d)
    prefix = root / "logs" / f"leg-{number}"
    proc = None
    began = time.monotonic()

    def expire():
        if proc.poll() is None and time.monotonic() - began > d["seconds"]:
            leg["status"] = "timeout"
            commands.end_group(proc)

    def attempt():
        nonlocal best, last
        last = files = collect(tree, d["keep"])
        score, problem, output = evaluate(root, d, files, expire)
        leg["scores"].append(score)
        if score is None:
            save(root, d)
            return {"ok": False, "message": f"{problem}\n{output}".strip()}
        improved = better(d, score)
        note = f"Score {score:g}. " + (
            f"New best, was {d['best']:g}."
            if improved
            else f"The best is still {d['best']:g}."
        )
        if improved:
            keep_best(root, d, files, score)
            best = files
            print(f"Leg {number}: {note}", flush=True)
        save(root, d)
        return {"ok": True, "message": f"{note}\n{output}".strip()}

    try:
        tree = stage(d, folder, best)
        last = best
        prompt = brief(d, mail)
        env = dict(
            os.environ,
            SWARM_NAME=f"leg-{number}",
            SWARM_MAIL=str(mail),
            SWARM_MODEL=d["model"],
            SWARM_TIMEOUT=str(d["seconds"]),
        )
        env.pop("SWARM_RUN", None)
        prefix.with_suffix(".in").write_text(prompt)
        argv = command(d, mail)
        if d["provider"] == "agy":
            argv.append(prompt)
        with (
            prefix.with_suffix(".in").open() as src,
            prefix.with_suffix(".out").open("w") as out,
            prefix.with_suffix(".err").open("w") as err,
        ):
            began = time.monotonic()
            proc = sp.Popen(
                argv,
                cwd=tree,
                env=env,
                stdin=sp.DEVNULL if d["provider"] == "agy" else src,
                stdout=out,
                stderr=err,
                start_new_session=True,
            )
        while proc.poll() is None:
            for path in sorted(mail.glob("*.request")):
                expire()
                if proc.poll() is not None:
                    break
                try:
                    outcome = attempt()
                except (OSError, SystemExit) as error:
                    outcome = {"ok": False, "message": str(error)}
                answer(path, outcome)
            expire()
            time.sleep(0.1)
        code = commands.end_group(proc)
        if leg["status"] == "running":
            leg["status"] = "failed" if code else "done"
        with contextlib.suppress(OSError, SystemExit):
            if collect(tree, d["keep"]) != last:
                attempt()
    except BaseException:
        leg["status"] = "stopped"
        raise
    finally:
        if proc:
            commands.end_group(proc)
        leg.update(end=d["best"], seconds=round(time.monotonic() - began))
        shutil.rmtree(folder, ignore_errors=True)
        save(root, d)
    print(f"Leg {number} {leg['status']}. Best {d['best']:g}.", flush=True)
    return best


def prepare(root, a):
    try:
        provider = a.provider or host_provider()
    except ValueError as error:
        raise SystemExit(str(error)) from error
    repo = Path(git(a.repo, "rev-parse", "--show-toplevel")).resolve()
    require(
        not root.is_relative_to(repo), "Choose a run directory outside the checkout"
    )
    require(not root.exists(), "Choose a run directory that does not exist yet")
    commands.parse(a.score)
    base = git(repo, "rev-parse", "HEAD")
    keep = sorted({Path(p).as_posix() for p in a.keep})
    for name in keep:
        entry = git(repo, "--literal-pathspecs", "ls-tree", base, "--", name)
        require(
            not Path(name).is_absolute()
            and ".." not in Path(name).parts
            and entry.startswith("100")
            and "\n" not in entry,
            f"{name} must be a file committed in this repository",
        )
        require(
            not git(repo, "--literal-pathspecs", "status", "--porcelain", "--", name),
            f"Commit or undo your changes to {name} first. A relay starts from HEAD.",
        )
    d = {
        "goal": a.goal,
        "repo": str(repo),
        "base": base,
        "keep": keep,
        "score": a.score,
        "score_seconds": a.score_seconds,
        "direction": "min" if a.min else "max",
        "max_legs": a.legs,
        "seconds": a.seconds,
        "provider": provider,
        "model": a.model,
        "mode": "share",
        "slots": 1,
        "limit": 1,
        "evaluations": 0,
        "legs": [],
        "status": "running",
        "pid": os.getpid(),
    }
    validate(d, d)
    require(not d["provisioner"], "Relays do not support compute hooks")
    return d


def relay(root, a):
    d = prepare(root, a)
    (root / "logs").mkdir(parents=True)

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    if signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:
        signal.signal(signal.SIGHUP, interrupt)
    try:
        copy = root / "start"
        export(d, copy, {})
        best = collect(copy, d["keep"])
        shutil.rmtree(copy)
        score, problem, output = evaluate(root, d, best)
        require(
            score is not None,
            f"Cannot score the current commit. {problem}\n{output}".strip(),
        )
        d.update(baseline=score, best=score)
        save(root, d)
        print(f"Baseline {score:g}", flush=True)
        while len(d["legs"]) < d["max_legs"]:
            best = run_leg(root, d, best)
            recent = d["legs"][-STRIKES:]
            require(
                len(recent) < STRIKES or any(x["status"] != "failed" for x in recent),
                f"Stopped after {STRIKES} failed workers in a row. "
                f"See {root}/logs/leg-{len(d['legs'])}.out and .err",
            )
        d["status"] = "done"
    except KeyboardInterrupt:
        d["status"] = "stopped"
        raise
    finally:
        if d["status"] == "running":
            d["status"] = "failed"
        d["pid"] = None
        save(root, d)
        if "best" in d:
            print(summary(root, d), flush=True)


def summary(root, d):
    if d["best"] == d["baseline"]:
        return f"No improvement on {d['baseline']:g}."
    return f"Best {d['best']:g}, was {d['baseline']:g}. Patch: {root}/best.patch"


def display(root, action):
    d = json.loads((root / "relay.json").read_text())
    if action == "json":
        print(json.dumps(d))
        return
    status = d["status"]
    if status == "running":
        try:
            os.kill(d["pid"], 0)
        except (ProcessLookupError, PermissionError):
            status = "interrupted"
    print(d["goal"], "| relay", status, "| legs", f"{len(d['legs'])}/{d['max_legs']}")
    for i, leg in enumerate(d["legs"], 1):
        end = f"{leg['end']:g}" if "end" in leg else f"{d['best']:g} so far"
        print(
            f"leg-{i} {leg['status']:8} {leg['start']:g} → {end}"
            f"  {len(leg['scores'])} scored"
        )
    if "best" in d:
        print(summary(root, d))
