import argparse
import contextlib
import fcntl
import json
import os
import re
import shutil
import subprocess as sp
import time
from pathlib import Path

os.umask(0o077)
SCRIPT = Path(__file__).with_name("swarm.py").resolve()


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def git(root, *args):
    return sp.check_output(["git", "-C", root, *args], text=True).strip()


def positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("expected positive integer")
    return n


@contextlib.contextmanager
def locked(path, exclusive=False):
    with path.open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (fcntl.LOCK_NB if exclusive else 0))
        except BlockingIOError:
            time.sleep(0.05)
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit("Another dispatcher owns this run") from None
        yield


@contextlib.contextmanager
def state(root):
    path = root / "state.json"
    with locked(root / "lock"):
        old = path.read_text() if path.exists() else ""
        data = json.loads(old) if old else {}
        yield data
        payload = json.dumps(data, indent=2)
        if old == payload:
            return
        tmp = root / "state.tmp"
        tmp.write_text(payload)
        tmp.replace(path)


def append(board, name, body, stream, metadata=None):
    record = [time.strftime("%Y-%m-%d %H:%M:%S"), name, body]
    if metadata:
        record.append(metadata)
    with locked(board / "lock"), (board / stream).open("ab+") as f:
        if f.seek(0, os.SEEK_END):
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
        f.write(json.dumps(record).encode() + b"\n")


def event(board, name, body):
    append(board, name, body, "events")


def addressed(body):
    return re.findall(r"(?<![\w@])@([a-z0-9_-]+)", body)


def encodable(*texts):
    try:
        "".join(texts).encode()
    except UnicodeEncodeError:
        raise SystemExit("Expected valid UTF-8 text") from None
    require("\0" not in "".join(texts), "Expected text without NUL characters")


def concise(body):
    encodable(body)
    text = " ".join(body.split())
    require(
        len(text) <= 280,
        "Keep messages within 280 characters. Leave reports in worker output.",
    )
    require(
        re.match(r"^(?:@[a-z0-9_-]+|#\d+)\s+\S", text),
        "Start with @recipient or #issue followed by a message",
    )
    return text


def post(board, name, body, d):
    text = concise(body)
    workers = d["workers"]
    recipients = set(workers) | {"lead", "all"} | {w["group"] for w in workers.values()}
    require(name in workers or name == "lead", "Unknown sender")
    if text.startswith("#"):
        number = int(text[1:].split()[0])
        require(0 < number <= len(d.get("issues", [])), "Unknown issue")
    else:
        require(addressed(text)[0] in recipients, "Unknown recipient")
    append(board, name, text, "posts")


DIRECT = {"tell": 2, "ask": 2, "ack": 1, "reply": 2}


def recipients(row):
    return [row[3]["to"]] if len(row) > 3 else addressed(row[2])


def pending_requests(rows):
    pending = {}
    for row in rows:
        if len(row) == 3:
            continue
        meta = row[3]
        kind = meta["kind"]
        if kind == "ask":
            pending[meta["id"]] = {
                "sender": row[1],
                "to": meta["to"],
                "body": row[2],
                "acknowledged": False,
            }
        elif kind == "ack":
            pending[meta["reply_to"]]["acknowledged"] = True
        elif kind == "reply":
            pending.pop(meta["reply_to"])
    return pending


def listing_requests(pending):
    return "\n".join(
        f"{'acknowledged' if item['acknowledged'] else 'open'} @{item['sender']} {item['body']}"
        for item in pending.values()
    )


def direct_message(board, d, actor, parts):
    validate_request(parts)
    kind, target, *args = parts
    rows = messages(board)
    ident = f"m{len(rows) + 1}"
    meta = {"id": ident, "kind": kind}
    if kind in ("reply", "ack"):
        item = pending_requests(rows).get(target)
        require(
            item and item["to"] == actor, "Expected an open request addressed to you"
        )
        require(kind != "ack" or not item["acknowledged"], "Already acknowledged")
        meta["reply_to"] = target
        recipient = item["sender"]
    else:
        recipient = target.removeprefix("@")
        require(recipient != actor, "Choose another recipient")
        require(
            recipient == "lead" or recipient in d["workers"],
            "Expected one member or lead",
        )
        if kind == "ask" and recipient != "lead":
            require(d["workers"][recipient]["status"] != "killed", "Member is retired")
    meta["to"] = recipient
    text = " ".join(args[0].split()) if args else ""
    require(kind == "ack" or text, "Expected message text")
    label = kind + " " + meta.get("reply_to", ident)
    body = concise(f"@{recipient} [{label}] {text}")
    append(board, actor, body, "posts", meta)
    return meta


def messages(board, stream="posts"):
    rows = []
    with locked(board / "lock"):
        path = board / stream
        lines = path.read_bytes().splitlines() if path.exists() else []
    for line in lines:
        with contextlib.suppress(ValueError):
            rows.append(json.loads(line))
    return rows


def search_options(p):
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--from", dest="sender")
    p.add_argument("--to", dest="recipient")
    p.add_argument("--after", type=int)
    p.add_argument("--limit", type=positive, default=20)
    p.add_argument("--json", action="store_true")


def search(rows, args, inbox=None):
    matched = []
    for i, row in enumerate(rows, 1):
        t, sender, body = row[:3]
        if i <= (args.after or 0) or args.query.casefold() not in body.casefold():
            continue
        if args.sender and sender != args.sender.lstrip("@"):
            continue
        targets = recipients(row)
        if args.recipient and args.recipient.lstrip("@") not in targets:
            continue
        if inbox and set(inbox).isdisjoint(targets):
            continue
        item = {"id": i, "time": t, "sender": sender, "body": body}
        if len(row) > 3:
            item["message"] = row[3]
        matched.append(item)
    page = matched[: args.limit] if args.after is not None else matched[-args.limit :]
    if args.json:
        return json.dumps(page)
    return "\n".join(f"m{m['id']} {m['time']} @{m['sender']} {m['body']}" for m in page)


def render(rows):
    return "\n".join(f"{t} @{n} {body}" for t, n, body, *_ in rows)


BUILTINS = {"codex": "codex", "claude": "claude", "agy": "agy"}
NAME = r"[a-z0-9][a-z0-9_-]{0,22}"
RESERVED = {
    "board",
    "logs",
    "dispatcher",
    "lock",
    "lead",
    "all",
    "coordinator",
    "monitor",
    "mail",
    "daemon",
    "system",
    "patches",
}
LIVE = {"running", "stopping", "pausing"}
WAIT = {"review", "waiting", "stopped"}


def host_provider(client=""):
    configured = os.getenv("SWARM_PROVIDER")
    if configured:
        return configured
    label = re.sub(r"[^a-z0-9]", "", client.lower())
    if label in ("claude", "claudecode", "claudeai"):
        return "claude"
    if label in ("codex", "codexcli", "openaicodex", "codexdesktop", "codexmcpclient"):
        return "codex"
    if label in ("agy", "antigravity", "googleantigravity"):
        return "agy"
    markers = {
        "codex": ("CODEX_THREAD_ID", "CODEX_SESSION_ID"),
        "claude": ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID"),
        "agy": ("ANTIGRAVITY_SESSION_ID", "AGY_SESSION_ID"),
    }
    found = [n for n, keys in markers.items() if any(os.getenv(k) for k in keys)]
    if len(found) != 1:
        raise ValueError(
            "Cannot identify a unique orchestrator. Set --provider or SWARM_PROVIDER."
        )
    return found[0]


def catalog():
    file = Path.home() / ".config/swarm/providers.json"
    try:
        entries = json.loads(file.read_text()) if file.exists() else {}
    except (OSError, ValueError) as error:
        raise SystemExit(f"Cannot read {file}. {error}") from None
    require(isinstance(entries, dict), f"Expected a JSON object in {file}")
    for name, item in entries.items():
        require(
            re.fullmatch(NAME, name) and isinstance(item, dict),
            f"Invalid provider {name!r} in {file}",
        )
        require(
            name in BUILTINS or Path(str(item.get("executable", ""))).is_absolute(),
            f"Expected absolute executable path for {name} in {file}",
        )
        require(
            isinstance(item.get("provisioner") or "", str),
            f"Expected provisioner path for {name} in {file}",
        )
    return entries


def executable(provider):
    if provider in BUILTINS:
        return BUILTINS[provider]
    if Path(provider).is_absolute():
        return provider
    require(provider in catalog(), f"Unknown provider {provider}")
    return catalog()[provider]["executable"]


def models(strict=False):
    try:
        entries = catalog()
    except SystemExit:
        if strict:
            raise
        entries = {}
    return {
        n: {
            "available": bool(
                shutil.which(BUILTINS.get(n) or entries[n]["executable"])
            ),
            "models": entries.get(n, {}).get("models", []),
        }
        for n in sorted(set(BUILTINS) | set(entries))
    }


def command(w, mail):
    provider = w["provider"]
    model = ["--model", w["model"]] if w["model"] else []
    if provider == "codex":
        return [
            "codex",
            "exec",
            "--ephemeral",
            "--no-subagents",
            "--sandbox",
            "workspace-write" if w["mode"] != "inherit" else "read-only",
            "--add-dir",
            str(mail),
            *model,
            "-",
        ]
    if provider == "claude":
        return [
            "claude",
            "-p",
            "--no-session-persistence",
            "--permission-mode",
            "acceptEdits",
            "--tools",
            "Read,Write,Edit,Glob,Grep" if w["mode"] != "inherit" else "Read,Glob,Grep",
            "--add-dir",
            str(mail),
            "--output-format",
            "text",
            *model,
        ]
    if provider == "agy":
        return [
            "agy",
            "--sandbox",
            *(["--mode", "plan"] if w["mode"] == "inherit" else []),
            "--disable-slash-commands",
            "--add-dir",
            str(mail),
            *model,
            "--print",
        ]
    return [w["executable"]]


def validate(w, d):
    require(0 < w["slots"] <= d["limit"], "Increase slot limit first")
    w["executable"] = shutil.which(executable(w["provider"]))
    require(w["executable"], "Provider executable unavailable")
    require(
        not w.get("lease_error"), "Check the failed release before reusing this worker"
    )
    require(not w["model"].startswith("-"), "Invalid model")
    hook = catalog().get(w["provider"], {}).get("provisioner")
    require(
        not hook or (Path(hook).is_absolute() and shutil.which(hook)),
        "Missing compute provisioner",
    )
    w["provisioner"] = hook


def workspace(d, root, n):
    w = d["workers"][n]
    if w["mode"] == "inherit":
        return Path(d["repo"])
    return root / n


def prepare(d, root, n):
    w = d["workers"][n]
    tree = workspace(d, root, n)
    if w["mode"] != "inherit" and not w["attempt"]:
        if w["mode"] == "branch":
            git(
                d["repo"],
                "clone",
                "--no-local",
                "--no-checkout",
                "--",
                d["repo"],
                str(tree),
            )
            git(tree, "-c", "protocol.version=2", "fetch", "-q", "origin", w["base"])
            git(tree, "checkout", "--detach", w["base"])
        else:
            git(
                d["repo"],
                "worktree",
                "add",
                "--force",
                "--detach",
                str(tree),
                w["base"],
            )
    require((tree / ".git").exists(), f"Missing checkout {tree}")
    return tree


def overlap(p, q):
    a, b = Path(p.casefold()), Path(q.casefold())
    return a.is_relative_to(b) or b.is_relative_to(a)


def check_name(n, members):
    require(
        n not in RESERVED and not n.startswith("coordinator-"),
        f"The name {n} is reserved. Choose another",
    )
    require(
        re.fullmatch(NAME, n),
        f"Invalid name {n!r}. Use up to 23 lowercase letters, digits, - or _, starting with a letter or digit",
    )
    require(
        n not in members and not any(m.get("group") == n for m in members.values()),
        f"The name {n} is already used",
    )


def register(
    d,
    n,
    task,
    *,
    parent="lead",
    mode="share",
    base=None,
    owns=(),
    race=False,
    provider=None,
    model=None,
    slots=1,
    seconds=900,
    fork=None,
    group=None,
    on_call=False,
    cursor=0,
):
    members = d["workers"]
    require(len(members) < d["max_workers"], "Roster budget exhausted")
    check_name(n, members)
    require(
        mode in {"share", "inherit", "branch"} and (mode != "inherit" or not owns),
        "Inherited checkouts are for readers",
    )
    paths = [str(Path(p)) for p in owns]
    for path in paths:
        require(
            path != "."
            and not Path(path).is_absolute()
            and not {".git", ".."} & set(Path(path.lower()).parts),
            "Invalid ownership path",
        )
        for peer, v in members.items():
            if v["status"] == "killed" or (race and v["race"]):
                continue
            require(
                not any(overlap(path, q) for q in v["owns"]), f"Overlap with {peer}"
            )
    require(parent == "lead" or parent in members, "Unknown parent")
    caller = members.get(parent, {})
    require(caller.get("status") != "killed", "Retired workers cannot delegate")
    require(not caller.get("retire"), "Retired workers cannot delegate")
    depth = caller.get("depth", 0) + 1
    require(depth <= d["max_depth"], "Depth limit reached")
    context = ""
    if fork:
        require(
            fork in members or fork in ("lead", "coordinator"), "Unknown checkpoint"
        )
        context = (
            members[fork]["checkpoint"] if fork in members else d.get("context", "")
        )
        require(context, "No checkpoint available")
    inherited = caller.get("provider", d["provider"])
    default_model = (
        caller.get("model", d["model"]) if not provider or provider == inherited else ""
    )
    w = {
        "task": task,
        "owns": paths,
        "mode": mode,
        "base": base or caller.get("base", d["base"]),
        "race": race,
        "attempt": 0,
        "provider": provider or inherited,
        "model": model if model is not None else default_model,
        "slots": slots,
        "seconds": seconds,
        "parent": parent,
        "depth": depth,
        "group": group,
        "status": "stopped" if on_call else "queued",
        "checkpoint": context,
    }
    if on_call:
        w.update(cursor=cursor, on_call=True)
    validate(w, d)
    members[n] = w
    return f"@{n} {task}"


def select(d, target, actor="lead"):
    result = [
        (n, w)
        for n, w in d["workers"].items()
        if w["status"] != "killed"
        and not w.get("retire")
        and (target in ("all", n, w["group"]))
        and (actor in ("lead", n, w["parent"]))
    ]
    require(result, "No authorized target")
    return result


def control(d, op, target, actor="lead", value=None):
    chosen = select(d, target, actor)
    group = target not in d["workers"]
    skipped = []
    for n, w in chosen:
        s = w["status"]
        if group and op in ("pause", "hold") and s not in ("running", "queued"):
            w["muted"] = True
            continue
        if op in ("resume", "release", "stop"):
            w.pop("muted", None)
        if group and op in ("resume", "release"):
            if w.get("lease_error"):
                skipped.append(n)
                continue
            if s != "held":
                continue
        if op == "model":
            require(value and not value.startswith("-"), "Expected a model")
            if s in LIVE:
                w["next_model"] = value
            else:
                w["model"] = value
        elif op in ("pause", "hold", "stop"):
            require(actor == "lead", "Lead only")
            require(s not in ("stopping", "pausing"), "Transition in progress")
            if op == "stop":
                w.pop("on_call", None)
            w["status"] = (
                ("stopping" if op == "stop" else "pausing")
                if s == "running"
                else ("stopped" if op == "stop" else "held")
            )
        elif op in ("resume", "release"):
            if s in LIVE or s == "queued":
                continue
            require(not w.get("lease_error"), "Resolve the compute lease first")
            w["status"] = "queued"
        elif op == "kill":
            require(
                actor == "lead" or w["parent"] == actor,
                "Only direct helpers can be retired",
            )
            w["status"] = "stopping" if s in LIVE else "killed"
            w["retire"] = True
            for issue in d.get("issues", []):
                if issue["owner"] == n and issue["status"] == "doing":
                    issue.update(status="open", owner=None)
        else:
            raise SystemExit("Unknown control")
    message = (
        f"{op} "
        + ", ".join(n for n, _ in chosen if n not in skipped)
        + (" " + value if value else "")
    )
    if skipped:
        message += "; skipped pending lease release: " + ", ".join(skipped)
    return message


ISSUE_ARGUMENTS = {
    "open": (1, 2),
    "pick": (1, 1),
    "assign": (2, 2),
    "ready": (2, 3),
    "approve": (1, 2),
    "return": (2, 2),
    "drop": (1, 2),
}


def validate_request(parts):
    require(
        isinstance(parts, list) and parts and all(isinstance(x, str) for x in parts),
        "Expected argument array",
    )
    encodable(*parts)
    op, *args = parts
    if op == "issue":
        low, high = ISSUE_ARGUMENTS.get(args[0] if args else "", (1, 0))
        require(low <= len(args) - 1 <= high, "Invalid issue action or argument count")
        return
    require(
        {
            **DIRECT,
            "post": 1,
            "run": 2,
            "add": 2,
            "model": 2,
            "kill": 1,
            "score": 0,
        }.get(op)
        == len(args),
        "Invalid member operation or argument count",
    )
    if op == "post":
        concise(args[0])


def worker_request(d, n, parts):
    validate_request(parts)
    op, *args = parts
    if op == "post" and len(args) == 1:
        return args[0]
    if op == "add" and len(args) == 2:
        require(d["helpers"] > 0, "Helper budget exhausted")
        brief = register(d, *args, parent=n)
        d["helpers"] -= 1
        return brief
    if (op == "model" and len(args) == 2) or (op == "kill" and len(args) == 1):
        return control(d, op, args[0], n, args[1] if len(args) > 1 else None)
    raise SystemExit("Unsupported worker action")


def roster(d):
    return {
        n: {
            key: w.get(key)
            for key in ("status", "parent", "task", "model", "provider", "owns")
        }
        for n, w in d["workers"].items()
    }


def queue(mail, parts):
    import uuid

    validate_request(parts)
    path = mail / f"{time.time_ns()}-{uuid.uuid4().hex}.tmp"
    path.write_text(json.dumps(parts))
    path.rename(path.with_suffix(".request"))
    return path.with_suffix(".result")
