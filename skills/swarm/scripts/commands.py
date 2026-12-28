import contextlib
import os
import shlex
import signal
import subprocess as sp
import time

from team import event, post, require, validate_request, workspace

MAX_COMMANDS = 200
MAX_PENDING = 5
MAX_OUTPUT = 10_000_000
SECONDS = 120
FINISHED = {"passed", "failed", "timeout", "denied", "interrupted"}
IDLED = {"stopping", "stopped", "pausing", "held"}
OPERATORS = {"&&", "||", "|", ";", "&", ">", ">>", "<", "<<", "2>&1", "2>"}
ENVIRONMENT = ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "SHELL")


def parse(text):
    require(
        0 < len(text) <= 500 and text.isprintable(),
        "Use one printable line up to 500 characters",
    )
    argv = shlex.split(text)
    require(argv, "Empty command")
    require(
        OPERATORS.isdisjoint(argv),
        "Commands run without a shell. Request each one separately.",
    )
    return argv


def request(root, d, actor, text, reason):
    validate_request(["run", text, reason])
    parse(text)
    reason = " ".join(reason.split())
    require(
        0 < len(reason) <= 200 and reason.isprintable(),
        "Give a reason up to 200 characters",
    )
    require(
        d["workers"][actor]["mode"] != "inherit",
        "Only members with their own checkout can request commands",
    )
    items = d.setdefault("commands", [])
    require(len(items) < MAX_COMMANDS, "Command limit reached")
    require(
        sum(c["worker"] == actor and c["status"] == "pending" for c in items)
        < MAX_PENDING,
        "Wait for the lead to answer earlier requests",
    )
    standing = [actor, text] in d.get("allowed_commands", [])
    items.append(
        {
            "worker": actor,
            "command": text,
            "reason": reason,
            "status": "allowed" if standing else "pending",
            "delivered": False,
        }
    )
    ident = f"c{len(items)}"
    if standing:
        event(root / "board", actor, f"{ident} runs under standing approval: {text}")
        return f"{ident} is approved already and will run now"
    shown = text if len(text) <= 200 else "a long command. Read it in commands."
    post(root / "board", actor, f"@lead {ident} asks to run: {shown}", d)
    return f"{ident} is waiting for the lead"


def find(d, value):
    number = value.removeprefix("c")
    items = d.get("commands", [])
    require(
        number.isascii() and number.isdigit() and 0 < int(number) <= len(items),
        "Unknown command",
    )
    return int(number), items[int(number) - 1]


def preapprove(d, actor, texts):
    require(
        d["workers"][actor]["mode"] != "inherit",
        "Only members with their own checkout can run commands",
    )
    rules = d.setdefault("allowed_commands", [])
    for text in texts:
        parse(text)
        if [actor, text] not in rules:
            rules.append([actor, text])


def approved(d, actor):
    return [text for name, text in d.get("allowed_commands", []) if name == actor]


def allow(d, value, scope="once"):
    number, item = find(d, value)
    require(item["status"] == "pending", f"c{number} is already {item['status']}")
    require(
        d["workers"][item["worker"]]["status"] != "killed", "This member is retired"
    )
    item["status"] = "allowed"
    if scope == "always":
        d.setdefault("allowed_commands", []).append([item["worker"], item["command"]])
    return f"c{number} allowed {scope} for {item['worker']}: {item['command']}"


def deny(d, value, reason=""):
    number, item = find(d, value)
    rule = [item["worker"], item["command"]]
    rules = d.get("allowed_commands", [])
    revoked = rule in rules
    if revoked:
        d["allowed_commands"] = [r for r in rules if r != rule]
        for c in d["commands"]:
            if c["status"] == "allowed" and [c["worker"], c["command"]] == rule:
                c.update(status="denied", note=reason, ended=time.time())
    require(
        revoked or item["status"] in ("pending", "allowed"),
        f"c{number} is already {item['status']}",
    )
    if item["status"] in ("pending", "allowed"):
        item.update(status="denied", note=reason, ended=time.time())
    return f"c{number} denied for {item['worker']}. {reason}".strip()


def listing(d, only=None):
    lines = []
    for i, c in enumerate(d.get("commands", []), 1):
        if only and c["status"] != only:
            continue
        code = f" exit {c['exit']}" if c.get("exit") is not None else ""
        lines.append(
            f"c{i} {c['status']}{code} @{c['worker']} · {c['command']} · {c['reason']}"
        )
    return "\n".join(lines)


def output(root, number, item, limit=20000):
    path = root / "logs" / f"command-{number}.out"
    body = path.read_text(errors="replace") if path.exists() else ""
    body = body.replace("\0", "\ufffd")[-limit:]
    code = f" exit {item['exit']}" if item.get("exit") is not None else ""
    note = f"\n{item['note']}" if item.get("note") else ""
    return f"c{number} {item['status']}{code}: {item['command']}{note}\n{body}"


def share(d, root, n, mail):
    for i, c in enumerate(d.get("commands", []), 1):
        target = mail / f"command-{i}.out"
        if c["worker"] == n and c["status"] in FINISHED and not target.exists():
            draft = mail / f"command-{i}.tmp"
            draft.unlink(missing_ok=True)
            draft.write_text(output(root, i, c))
            draft.replace(target)


def undelivered(d, n):
    return [
        (i, c)
        for i, c in enumerate(d.get("commands", []), 1)
        if c["worker"] == n and c["status"] in FINISHED and not c["delivered"]
    ]


def deliver(d, root, n):
    parts = []
    for i, c in undelivered(d, n):
        c["delivered"] = True
        parts.append(output(root, i, c, 3000))
    return "\n".join(parts)[-8000:]


def settle(d, n, blocked):
    for _, c in undelivered(d, n):
        if not blocked and time.time() - c["ended"] > 10:
            c["delivered"] = True


def environment():
    env = {k: os.environ[k] for k in ENVIRONMENT if k in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def start(root, d, number, item):
    path = root / "logs" / f"command-{number}.out"
    with path.open("w") as out:
        return sp.Popen(
            parse(item["command"]),
            cwd=workspace(d, root, item["worker"]),
            env=environment(),
            stdin=sp.DEVNULL,
            stdout=out,
            stderr=sp.STDOUT,
            start_new_session=True,
        )


def end_group(proc):
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    return proc.wait()


def conclude(root, item, number, status, code=None, note=""):
    item.update(status=status, exit=code, note=note, ended=time.time())
    suffix = f" exit {code}" if code is not None else ""
    event(root / "board", "system", f"c{number} {status}{suffix} for {item['worker']}")


def poll(root, d, jobs):
    items = d.get("commands", [])
    for number, (proc, deadline) in list(jobs.items()):
        item = items[number - 1]
        size = (root / "logs" / f"command-{number}.out").stat().st_size
        status = d["workers"][item["worker"]]["status"]
        code = proc.poll()
        if code is not None:
            end_group(proc)
            conclude(root, item, number, "failed" if code else "passed", code)
        elif status in IDLED | {"killed"}:
            end_group(proc)
            conclude(root, item, number, "interrupted", note="The member was stopped.")
        elif time.monotonic() > deadline or size > MAX_OUTPUT:
            end_group(proc)
            conclude(
                root, item, number, "timeout", note="Time or output limit reached."
            )
        else:
            continue
        del jobs[number]
    busy = {items[number - 1]["worker"] for number in jobs}
    for number, item in enumerate(items, 1):
        n = item["worker"]
        if item["status"] == "running" and number not in jobs:
            conclude(root, item, number, "interrupted", note="The dispatcher exited.")
        status = d["workers"][n]["status"]
        if item["status"] in ("pending", "allowed") and status == "killed":
            conclude(root, item, number, "denied", note="The member is retired.")
        if item["status"] != "allowed" or n in busy:
            continue
        if status not in IDLED:
            try:
                proc = start(root, d, number, item)
            except OSError as error:
                conclude(root, item, number, "failed", note=str(error))
                continue
            item["status"] = "running"
            jobs[number] = proc, time.monotonic() + SECONDS
            busy.add(n)


def close(root, d, jobs):
    for number, (proc, _) in jobs.items():
        end_group(proc)
        conclude(
            root,
            d["commands"][number - 1],
            number,
            "interrupted",
            note="The dispatcher shut down.",
        )
    jobs.clear()
