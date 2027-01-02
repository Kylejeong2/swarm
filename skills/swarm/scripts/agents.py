"""Run agent CLIs for a relay. Follows their activity and cost where the CLI reports it."""

import contextlib
import json
import os
import shutil
import signal
import subprocess as sp
import time

import commands
import compute
from team import command

FOLLOWED = {"claude", "codex"}
WRAP_UP = 5


def squeeze(text, limit=200):
    return " ".join(str(text).split())[:limit]


def describe(entry):
    """Turn one line of JSON output into (kind, text) steps. Kind is edit, tool or note."""
    steps = []
    if entry.get("type") == "assistant":
        for block in entry["message"]["content"]:
            if block["type"] == "text":
                steps.append(("note", block["text"]))
            elif block["type"] == "tool_use":
                args = block["input"]
                body = args.get("new_string") or args.get("content")
                kind = "edit" if body is not None else "tool"
                where = args.get("file_path") or args.get("pattern") or ""
                steps.append((kind, f"{block['name']} {where} {body or ''}"))
    elif entry.get("type") == "item.completed":
        item = entry["item"]
        if item["type"] in ("agent_message", "reasoning"):
            steps.append(("note", item["text"]))
        elif item["type"] == "command_execution":
            output = item["aggregated_output"][-100:]
            steps.append(("tool", f"{item['command'][:100]} → {output}"))
        elif item["type"] == "file_change":
            paths = ", ".join(change["path"] for change in item["changes"])
            steps.append(("edit", f"Changed {paths}"))
    return [(kind, squeeze(text)) for kind, text in steps if text.strip()]


class Session:
    """One worker process. Claude Code stays open between turns so it can be told to go on."""

    def __init__(self, d, tree, mail, prefix, env, prompt, cap=None):
        self.provider = d["provider"]
        self.mail = mail
        self.output = prefix.with_suffix(".out")
        self.offset = 0
        self.steps = []
        self.cost = None
        self.idle = False
        self.problem = ""
        self.began = time.monotonic()
        source = prefix.with_suffix(".in")
        source.write_text(prompt)
        argv = command(d, mail)
        if self.provider == "claude":
            argv[argv.index("text")] = "stream-json"
            argv += ["--input-format", "stream-json", "--verbose"]
            if cap is not None:
                argv += ["--max-budget-usd", f"{cap:.4f}"]
        elif self.provider == "codex":
            argv.insert(-1, "--json")
        elif self.provider == "agy":
            argv.append(prompt)
        with (
            source.open() as src,
            self.output.open("w") as out,
            prefix.with_suffix(".err").open("w") as err,
        ):
            self.proc = sp.Popen(
                argv,
                cwd=tree,
                env=env,
                stdin={"claude": sp.PIPE, "agy": sp.DEVNULL}.get(self.provider, src),
                stdout=out,
                stderr=err,
                start_new_session=True,
            )
        if self.provider == "claude":
            self.say(prompt)

    def say(self, text):
        self.idle = False
        message = {"type": "user", "message": {"role": "user", "content": text}}
        with contextlib.suppress(OSError):
            self.proc.stdin.write(json.dumps(message).encode() + b"\n")
            self.proc.stdin.flush()

    def running(self):
        return self.proc.poll() is None

    def read(self):
        if self.provider not in FOLLOWED:
            return
        with self.output.open("rb") as f:
            f.seek(self.offset)
            data = f.read()
        data = data[: data.rfind(b"\n") + 1]
        self.offset += len(data)
        for line in data.splitlines():
            try:
                entry = json.loads(line)
                steps = describe(entry)
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            at = time.monotonic() - self.began
            self.steps += [(at, kind, text) for kind, text in steps]
            if entry.get("type") == "result":
                self.idle = True
                self.cost = entry.get("total_cost_usd", self.cost)
                if entry.get("is_error"):
                    self.problem = entry.get("subtype") or "error"

    def close(self, interrupt=False):
        """End the process and return its exit code. Claude Code reports its cost on the way out."""
        if self.provider == "claude" and self.running():
            if interrupt and not self.idle:
                self.proc.send_signal(signal.SIGINT)
            else:
                with contextlib.suppress(OSError):
                    self.proc.stdin.close()
            with contextlib.suppress(sp.TimeoutExpired):
                self.proc.wait(WRAP_UP)
        code = commands.end_group(self.proc)
        if self.proc.stdin:
            with contextlib.suppress(OSError):
                self.proc.stdin.close()
        self.read()
        if self.provider not in FOLLOWED:
            self.cost = reported(self.mail)
        return code


def reported(mail):
    usage = {}
    compute.usage(usage, mail)
    return usage.get("reported_usd")


def supervise(proc, seconds, tick, size=lambda: 0):
    """Wait for proc and always end its group. Returns its exit code, or None at a limit."""
    end = time.monotonic() + seconds
    finished = True
    try:
        while proc.poll() is None:
            if time.monotonic() > end or size() > commands.MAX_OUTPUT:
                finished = False
                break
            tick()
            time.sleep(0.05)
    finally:
        code = commands.end_group(proc)
    return code if finished else None


def ask(d, folder, role, prompt, tick, cap=None, seconds=120):
    """Put one question to the same model without tools. Returns its answer and cost."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    model = ["--model", d["model"]] if d["model"] else []
    if d["provider"] == "claude":
        argv = ["claude", "-p", "--no-session-persistence", "--tools", "", *model]
        argv += ["--output-format", "json"]
        if cap is not None:
            argv += ["--max-budget-usd", f"{cap:.4f}"]
    elif d["provider"] == "codex":
        argv = ["codex", "exec", "--ephemeral", "--no-subagents"]
        argv += ["--skip-git-repo-check", "--sandbox", "read-only", *model, "-"]
    else:
        argv = command(dict(d, mode="inherit"), folder)
        if d["provider"] == "agy":
            argv.append(prompt)
    env = dict(
        os.environ,
        SWARM_NAME=role,
        SWARM_MAIL=str(folder),
        SWARM_MODEL=d["model"],
        SWARM_TIMEOUT=str(seconds),
        SWARM_USAGE=str(folder / "usage.json"),
    )
    env.pop("SWARM_RUN", None)
    source, answer = folder / "prompt", folder / "answer"
    source.write_text(prompt)
    text, cost = "", None
    try:
        with source.open() as src, answer.open("w") as out:
            proc = sp.Popen(
                argv,
                cwd=folder,
                env=env,
                stdin=sp.DEVNULL if d["provider"] == "agy" else src,
                stdout=out,
                stderr=sp.DEVNULL,
                start_new_session=True,
            )
        supervise(proc, seconds, tick)
        text = answer.read_text(errors="replace")
        cost = reported(folder)
        if d["provider"] == "claude":
            entry = json.loads(text)
            text, cost = entry.get("result") or "", entry.get("total_cost_usd")
    except (OSError, ValueError, AttributeError):
        text = ""
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return text, cost


def find_json(text, key):
    """Return the last JSON object in text that has key."""
    decoder = json.JSONDecoder()
    for start in reversed([i for i, c in enumerate(text) if c == "{"]):
        with contextlib.suppress(ValueError):
            value, _ = decoder.raw_decode(text[start:])
            if key in value:
                return value
    return {}
