#!/usr/bin/env python3
"""Swarm. Use swarm RUN ACTION or swarm mcp."""

import argparse
import json
import os
import re
import subprocess as sp
import sys
import time
from pathlib import Path

import commands
import compute
import issues
import relay
from runtime import alive, detach, dispatch, recover, worker_env
from team import (
    DIRECT,
    ISSUE_ARGUMENTS,
    LIVE,
    NAME,
    SCRIPT,
    WAIT,
    addressed,
    check_name,
    control,
    direct_message,
    encodable,
    event,
    executable,
    git,
    host_provider,
    listing_requests,
    messages,
    models,
    pending_requests,
    positive,
    post,
    queue,
    recipients,
    register,
    render,
    require,
    search,
    search_options,
    state,
    validate,
    workspace,
)


def display(root, action):
    d = json.loads((root / "state.json").read_text())
    rows = messages(root / "board")
    if action == "json":
        print(json.dumps(dict(d, board=rows)))
        return
    print(
        d["title"],
        "| slots",
        d["limit"],
        "| wakes",
        d["wakes"],
        "| helpers",
        d["helpers"],
        "" if d.get("daemon") else "| dispatcher offline",
    )
    edges = set()
    for n, w in d["workers"].items():
        print(
            f"@{n:23} {w['status']:12} {w['provider']} {w['model']} x{w['slots']}  {','.join(w['owns']) or 'read only'}"
        )
        if w.get("phase"):
            print(f"  {w['phase']}")
        edges.add((w["parent"], n))
        if w["status"] == "failed":
            reason = (
                w.get("launch_error")
                or f"exit {w.get('exit')}, see logs/{n}-{w['attempt']}.err"
            )
            print(f"  {reason}")
    for row in rows:
        sender = row[1]
        for target in recipients(row):
            if target in d["workers"] or target == "lead":
                edges.add((sender, target))
    print("  ".join(f"{a} → {b}" for a, b in sorted(edges)))
    print(issues.listing(d))
    print(commands.listing(d, "pending"))
    print(render(rows[-12:]))
    if pending := pending_requests(rows):
        print(listing_requests(pending))


def warn_unreachable(d, text):
    for n in sorted(set(addressed(text)) & set(d["workers"])):
        w = d["workers"][n]
        if w["status"] == "killed":
            print(f"@{n} is retired and will not answer.")
        elif w.get("muted") or w["status"] not in WAIT | LIVE | {"queued"}:
            print(
                f"@{n} is {'paused' if w.get('muted') else w['status']}. Run resume {n} to start it."
            )
        elif not d["wakes"] and w["status"] in WAIT:
            print(f"No automatic wakes left. Run resume {n} to start it.")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    sub = p.add_subparsers(dest="action", required=True)
    for op in ("board", "events"):
        search_options(sub.add_parser(op))
    init = sub.add_parser("init", aliases=["create"])
    init.add_argument("goal")
    init.add_argument("--repo", default=".")
    init.add_argument("--provider", help="Defaults to the orchestrator provider")
    init.add_argument("--model", default="")
    init.add_argument("--context", default="")
    init.add_argument("--limit", type=positive, default=6)
    init.add_argument("--max-workers", type=positive, default=32)
    init.add_argument("--max-depth", type=positive, default=3)
    init.add_argument("--stall", type=positive, default=300)
    init.add_argument("--helpers", type=int, default=0)
    init.add_argument("--wakes", type=int, default=6)
    add = sub.add_parser("add")
    add.add_argument("--owns", nargs="+", default=[])
    add.add_argument("--base", default="HEAD")
    add.add_argument("--fork")
    add.add_argument("--parent", default="lead", help="Team lead who gets the report")
    add.add_argument(
        "--workflow",
        choices=["open", "two-phase"],
        help="Defaults to two-phase for identical read-only replicas, open otherwise",
    )
    add.add_argument("--race", action="store_true")
    add.add_argument(
        "--on-call", action="store_true", help="Start at the first mention"
    )
    add.add_argument("--mode", choices=["share", "inherit", "branch"], default="share")
    add.add_argument(
        "--allow", nargs="+", default=[], help="Commands to run without asking"
    )
    group = add.add_mutually_exclusive_group()
    group.add_argument("--n", type=positive)
    group.add_argument("--tasks", nargs="+")
    for item in (add, sub.add_parser("wake")):
        item.add_argument("name")
        item.add_argument("task")
        item.add_argument("--provider")
        item.add_argument("--model")
        item.add_argument("--seconds", type=positive)
        item.add_argument("--slots", type=positive)
    baton = sub.add_parser("relay", help="Improve a score with fresh workers")
    baton.add_argument("goal")
    baton.add_argument("--keep", nargs="+", required=True, help="Files workers improve")
    baton.add_argument(
        "--score", required=True, help="Command that prints the score last"
    )
    way = baton.add_mutually_exclusive_group(required=True)
    way.add_argument("--min", action="store_true", help="Lower scores are better")
    way.add_argument("--max", action="store_true", help="Higher scores are better")
    baton.add_argument("--parallel", type=positive, default=1, help="Workers at once")
    baton.add_argument(
        "--legs", type=positive, help="Workers in total, by default 4 per parallel one"
    )
    baton.add_argument("--budget-usd", type=float, help="Cost limit for Claude Code")
    baton.add_argument(
        "--check-seconds", type=int, default=300, help="Stuck check interval, 0 for off"
    )
    baton.add_argument("--no-targets", action="store_true")
    baton.add_argument("--seconds", type=positive, default=900, help="Limit per worker")
    baton.add_argument("--score-seconds", type=positive, default=120)
    baton.add_argument("--repo", default=".")
    baton.add_argument("--provider", help="Defaults to the orchestrator provider")
    baton.add_argument("--model", default="")
    issue = sub.add_parser("issue")
    issue.add_argument("verb", choices=ISSUE_ARGUMENTS)
    issue.add_argument("arguments", nargs="+")
    allow = sub.add_parser("allow", help="Let a member run one requested command")
    allow.add_argument("command")
    allow.add_argument("scope", nargs="?", choices=["once", "always"], default="once")
    deny = sub.add_parser("deny", help="Refuse a command or revoke standing approval")
    deny.add_argument("command")
    deny.add_argument("reason", nargs="?", default="")
    pending = sub.add_parser("commands")
    pending.add_argument("--wait", type=positive, default=None)
    for op in ("limit", "provision"):
        sub.add_parser(op).add_argument("value", type=positive)
    sub.add_parser("title").add_argument("value")
    for op in (
        "stop",
        "pause",
        "hold",
        "release",
        "resume",
        "recover",
        "retry-release",
        "kill",
        "clean",
        "model",
    ):
        cmd = sub.add_parser(op)
        cmd.add_argument("name")
        if op == "model":
            cmd.add_argument("value")
    for op, count in DIRECT.items():
        cmd = sub.add_parser(op)
        cmd.add_argument("target", metavar="TARGET" if op in ("ask", "tell") else "mID")
        if count == 2:
            cmd.add_argument("body")
    sub.add_parser("pending")
    send = sub.add_parser("post")
    send.add_argument("name")
    send.add_argument("body")
    for op in (
        "run",
        "watch",
        "status",
        "json",
        "issues",
        "serve",
        "detach",
        "attach",
        "shutdown",
        "dashboard",
        "models",
    ):
        sub.add_parser(op)
    return p


def create(root, a):
    try:
        a.provider = a.provider or host_provider()
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    executable(a.provider)
    repo = Path(git(a.repo, "rev-parse", "--show-toplevel")).resolve()
    require(
        not root.is_relative_to(repo), "Choose a run directory outside the checkout"
    )
    require(min(a.wakes, a.helpers) >= 0, "Budgets cannot be negative")
    base = git(repo, "rev-parse", "HEAD")
    root.mkdir(parents=True)
    for folder in ("board", "logs", "mail"):
        (root / folder).mkdir()
    with state(root) as d:
        d.update(
            version=2,
            repo=str(repo),
            base=base,
            title=a.goal,
            workers={},
            **{
                k: vars(a)[k]
                for k in (
                    "goal",
                    "model",
                    "provider",
                    "context",
                    "wakes",
                    "helpers",
                    "max_workers",
                    "max_depth",
                    "limit",
                    "stall",
                )
            },
        )
    event(root / "board", "lead", a.goal)
    print(root)


IDLE_SECONDS = 2


def wait_for_requests(root, seconds):
    end = time.monotonic() + (seconds or 0)
    idle_since = None
    while True:
        d = json.loads((root / "state.json").read_text())
        busy = any(
            w["status"] in LIVE | {"queued"} for w in d["workers"].values()
        ) or any(c["status"] in ("allowed", "running") for c in d.get("commands", []))
        now = time.monotonic()
        idle_since = None if busy else idle_since or now
        settled = idle_since and now - idle_since >= IDLE_SECONDS
        pending = commands.listing(d, "pending")
        if pending or settled or now >= end:
            print(commands.listing(d))
            if seconds and settled and not pending:
                print("The team is idle. Nothing changes until you act.")
                if not d["wakes"]:
                    print("No automatic wakes left. Run resume NAME to start a member.")
            return
        time.sleep(0.5)


def add_group(d, a, cursor):
    count = len(a.tasks) if a.tasks else (a.n or 1)
    require(count + len(d["workers"]) <= d["max_workers"], "Group exceeds roster")
    replicas = (a.n or 0) > 1 and not (a.owns or a.on_call or a.race)
    require(
        a.workflow != "two-phase" or replicas,
        "Two-phase review requires --n 2 or more, read-only, without --race or --on-call",
    )
    grouped = bool(a.tasks or a.n)
    if grouped:
        check_name(a.name, d["workers"])
    base = (
        d["base"]
        if a.base == "HEAD"
        else git(
            d["repo"], "rev-parse", "--verify", "--end-of-options", a.base + "^{commit}"
        )
    )
    briefs = []
    for i, slice_ in enumerate(a.tasks or [""] * (a.n or 1), 1):
        n = f"{a.name}-{i}" if grouped else a.name
        paths = [o.replace("{i}", str(i)).replace("{task}", slice_) for o in a.owns]
        briefs.append(
            register(
                d,
                n,
                (a.task + " " + slice_).strip(),
                mode=a.mode,
                owns=paths,
                base=base,
                race=a.race,
                provider=a.provider,
                model=a.model,
                slots=a.slots or 1,
                seconds=a.seconds or 900,
                group=a.name if grouped else None,
                fork=a.fork,
                parent=a.parent.removeprefix("@"),
                on_call=a.on_call,
                cursor=cursor,
            )
        )
        if replicas and a.workflow != "open":
            d["workers"][n]["phase"] = "discovery"
        if a.allow:
            commands.preapprove(d, n, a.allow)
            briefs.append(f"{n} may run without asking: {', '.join(a.allow)}")
    return briefs


def change(root, d, a):
    op = a.action
    if op == "allow":
        return [commands.allow(d, a.command, a.scope)]
    if op == "deny":
        return [commands.deny(d, a.command, " ".join(a.reason.split())[:300])]
    if op == "add":
        return add_group(d, a, len(messages(root / "board")))
    if op in ("limit", "provision"):
        d["limit"] = a.value
        return [f"Provisioned {a.value} admission slots"]
    if op == "title":
        d["title"] = a.value
        return [a.value]
    if op == "shutdown":
        d["shutdown"] = True
        return ["Dispatcher shutdown requested"]
    if op in ("recover", "wake", "clean", "retry-release"):
        require(a.name in d["workers"], "Unknown worker")
        w = d["workers"][a.name]
        if op == "recover":
            require(w["status"] in LIVE and not alive(w["pid"]), "No exited orphan")
            recover(root, a.name, w)
        elif op == "retry-release":
            require(
                w["status"] not in LIVE
                and w.get("lease_error")
                and w.get("provisioner"),
                "No pending release",
            )
            ident = f"{a.name}-{w['attempt']}"
            env = worker_env(
                root, a.name, w, root / "logs" / ident, root / "mail" / ident
            )
            require(env["SWARM_LEASE"] == w["lease_error"], "Lease identity mismatch")
            compute.release(w, env)
            require(
                not w.get("lease_error"),
                "Release still failed. Check the turn error log.",
            )
        elif op == "clean":
            require(
                w["status"] == "killed" and w["mode"] == "share",
                "Only retired shared worktrees can be removed",
            )
            tree = workspace(d, root, a.name)
            require(
                git(tree, "rev-parse", "HEAD") == w["base"]
                and not git(tree, "status", "--porcelain", "--ignored"),
                "Preserve changed work first",
            )
            git(d["repo"], "worktree", "remove", str(tree))
        else:
            require(
                w["status"] not in LIVE | {"queued", "killed"},
                "Cannot wake active or retired worker",
            )
            if a.provider and a.provider != w["provider"] and a.model is None:
                w["model"] = ""
            for key in ("model", "provider", "slots", "seconds"):
                if getattr(a, key) is not None:
                    w[key] = getattr(a, key)
            validate(w, d)
            w.pop("muted", None)
            w.update(task=a.task, status="queued")
            return [f"@{a.name} {a.task}"]
        return [f"{op} {a.name}"]
    if op in ("resume", "release"):
        for n, w in d["workers"].items():
            if w.get("muted") and a.name in ("all", n, w["group"]):
                w["cursor"] = len(messages(root / "board"))
    result = control(d, op, a.name, value=getattr(a, "value", None))
    if "skipped pending lease release" in result:
        print(result)
    if op == "stop":
        cursor = len(messages(root / "board"))
        for n, w in d["workers"].items():
            if a.name in ("all", n, w["group"]):
                w["cursor"] = cursor
    return [result]


def await_outcome(result, seconds=15):
    for _ in range(seconds * 10):
        if result.exists():
            outcome = json.loads(result.read_text())
            require(outcome["ok"], outcome.get("message"))
            print(outcome["message"])
            return
        time.sleep(0.1)
    raise SystemExit(f"No answer yet. Check {result} before continuing.")


def member(mail, parts):
    require(parts, "Expected member operation")
    if parts[0] in ("board", "inbox"):
        parser = argparse.ArgumentParser()
        search_options(parser)
        identity = (
            json.loads((mail / "identity").read_text()) if parts[0] == "inbox" else None
        )
        print(
            search(
                json.loads((mail / "messages.json").read_text()),
                parser.parse_args(parts[1:]),
                identity,
            )
        )
    elif parts[0] in ("status", "models", "notice", "issues", "commands", "pending"):
        require(len(parts) == 1, "Unexpected member arguments")
        print((mail / parts[0]).read_text())
    elif parts[0] == "score":
        await_outcome(queue(mail, parts), int(os.getenv("SWARM_TIMEOUT", "900")))
    elif parts[0] in ("issue", "run", *DIRECT):
        await_outcome(queue(mail, parts))
    else:
        queue(mail, parts)


def main():
    encodable(*sys.argv[1:])
    if sys.argv[1:2] == ["member"]:
        require(len(sys.argv) > 2, "Expected member mail directory and operation")
        return member(Path(sys.argv[2]), sys.argv[3:])
    if os.getenv("SWARM_MAIL"):
        return member(Path(os.environ["SWARM_MAIL"]), sys.argv[1:])
    if sys.argv[1:2] == ["mcp"]:
        os.execvp(
            "uv",
            [
                "uv",
                "run",
                "--no-project",
                "--with",
                "mcp>=1.12,<2",
                "python",
                str(SCRIPT.with_name("bridge.py")),
                *sys.argv[2:],
            ],
        )
    if sys.argv[1:] == ["models"]:
        print(json.dumps(models(strict=True), indent=2))
        return
    a = parser().parse_args()
    root = a.run.resolve()
    board = root / "board"
    op = a.action
    if op in ("init", "create"):
        return create(root, a)
    if op == "relay":
        return relay.relay(root, a)
    if (root / "relay.json").exists():
        require(op in ("status", "json"), "A relay supports only status and json")
        return relay.display(root, op)
    path = root / "state.json"
    require(path.exists(), "Unknown swarm run")
    try:
        saved = json.loads(path.read_text())
    except ValueError as error:
        raise SystemExit(f"Cannot read {path}. {error}") from None
    require(isinstance(saved, dict), f"Expected a JSON object in {path}")
    require(
        saved.get("version") == 2,
        "Legacy run. Preserve its files and start a v2 run.",
    )
    if op == "pending":
        print(listing_requests(pending_requests(messages(board))))
        return
    if op in DIRECT:
        parts = [op, a.target]
        if DIRECT[op] == 2:
            parts.append(a.body)
        with state(root) as d:
            meta = direct_message(board, d, "lead", parts)
            print(meta["id"])
            if op in ("ask", "reply"):
                warn_unreachable(d, "@" + meta["to"])
        return
    if op == "post":
        require(re.fullmatch(NAME, a.name), "Invalid sender")
        with state(root) as d:
            post(board, a.name, a.body, d)
        return warn_unreachable(saved, a.body)
    if op in ("board", "events"):
        print(search(messages(board, "posts" if op == "board" else "events"), a))
        return
    if op == "models":
        print(json.dumps(models(strict=True), indent=2))
        return
    if op in ("run", "serve"):
        return dispatch(root, op == "serve")
    if op == "detach":
        return detach(root)
    if op == "dashboard":
        from dashboard import serve

        return serve(root)
    if op in ("watch", "attach"):
        while True:
            print("\033[2J\033[H", end="")
            display(root, op)
            time.sleep(1)
    if op in ("status", "json"):
        return display(root, op)
    if op == "issues":
        print(issues.listing(json.loads((root / "state.json").read_text())))
        return
    if op == "commands":
        return wait_for_requests(root, a.wait)
    if op == "issue":
        with state(root) as d:
            body = issues.apply(root, d, "lead", [a.verb, *a.arguments])
            print(body)
            warn_unreachable(d, body)
        return
    with state(root) as d:
        for body in change(root, d, a):
            event(board, "lead", body)
        if op in ("allow", "deny"):
            print(body)
            if op == "allow" and not d.get("daemon"):
                print("The dispatcher is offline. Run detach to start the command.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, sp.CalledProcessError) as e:
        sys.exit(str(e))
