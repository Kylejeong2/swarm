"""MCP stdio entry point. Bind to a trusted project at startup."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import Context, FastMCP
from team import NAME, SCRIPT, git, host_provider, models

parser = argparse.ArgumentParser()
parser.add_argument("--workspace", type=Path, default=Path.cwd())
args = parser.parse_args()
repo = Path(git(args.workspace, "rev-parse", "--show-toplevel")).resolve()
home = Path(os.getenv("SWARM_HOME", Path.home() / ".local/state/swarm")).resolve()
server = FastMCP(
    "swarm",
    instructions="Manage local teams. Create, add named members, detach once, then check status or post messages. Always shut down completed teams. Only use approved providers and budgets.",
)


def invoke(team, action, *parts):
    if not re.fullmatch(NAME, team):
        raise ValueError("Use a short lowercase team name")
    root = home / team
    if root.is_symlink():
        raise ValueError("Invalid run directory")
    if action != "create":
        import json

        if Path(json.loads((root / "state.json").read_text())["repo"]) != repo:
            raise ValueError("Team belongs to another project")
    r = subprocess.run(
        [sys.executable, SCRIPT, root, action, *map(str, parts)],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if r.returncode:
        raise ValueError(r.stderr[-3000:])
    return r.stdout.strip() or "Accepted"


def configured():
    try:
        return models(strict=True)
    except SystemExit as error:
        raise ValueError(str(error)) from None


def check_provider(provider):
    if provider and provider not in configured():
        raise ValueError("Choose a configured provider")


@server.tool()
def swarm_models() -> dict:
    """Return local providers, availability and configured model IDs."""
    return configured()


@server.tool()
def swarm_create(
    team: str,
    goal: str,
    ctx: Context,
    provider: str = "",
    slots: int = 6,
    wakes: int = 6,
    helpers: int = 0,
    max_workers: int = 32,
    max_depth: int = 3,
    stall: int = 300,
    model: str = "",
    context: str = "",
) -> str:
    """Start a private team on the orchestrator provider. Only override for explicit requests."""
    if not provider:
        params = ctx.session.client_params
        provider = host_provider(params.clientInfo.name if params else "")
    check_provider(provider)
    if not provider or any(x.startswith("-") for x in [goal, context, model]):
        raise ValueError("Use a provider and plain text arguments")
    return invoke(
        team,
        "create",
        goal,
        "--provider",
        provider,
        "--limit",
        slots,
        "--wakes",
        wakes,
        "--helpers",
        helpers,
        "--max-workers",
        max_workers,
        "--stall",
        stall,
        "--max-depth",
        max_depth,
        "--model",
        model,
        "--context",
        context,
    )


@server.tool()
def swarm_add(
    team: str,
    name: str,
    task: str,
    owns: list[str] | None = None,
    provider: str = "",
    model: str = "",
    mode: Literal["share", "branch", "inherit"] = "share",
    fork: str = "",
    n: int | None = None,
    tasks: list[str] | None = None,
    slots: int = 1,
    seconds: int = 900,
    base: str = "HEAD",
    race: bool = False,
    parent: str = "lead",
    on_call: bool = False,
    allow: list[str] | None = None,
    workflow: Literal["two-phase", "open"] | None = None,
) -> str:
    """Queue one worker or a group. Allow lists exact commands it may run unsandboxed without asking. On call members start at their first mention, which suits reviewers. Set parent to a member who should lead them. For groups use n or tasks. Read-only n > 1 groups discover independently then spend up to one wake each verifying together. Choose open for immediate chat. Ownership supports {i} and {task}. No owns means review only."""
    check_provider(provider)
    parts = ["--mode", mode, "--slots", slots, "--seconds", seconds, "--base", base]
    parts.append("--parent=" + parent)
    for key, value in (("provider", provider), ("model", model), ("fork", fork)):
        if value:
            parts.extend(["--" + key, value])
    if workflow:
        parts.extend(["--workflow", workflow])
    if race:
        parts.append("--race")
    if on_call:
        parts.append("--on-call")
    if tasks is not None and n is not None:
        raise ValueError("Choose n or tasks, not both")
    if tasks == []:
        raise ValueError("Empty tasks")
    if tasks:
        parts.extend(["--tasks", *tasks])
    elif n is not None:
        parts.extend(["--n", n])
    if owns:
        parts.extend(["--owns", *owns])
    if allow:
        parts.extend(["--allow", *allow])
    if any(
        str(x).startswith("-")
        for x in [
            name,
            task,
            base,
            model,
            fork,
            *(tasks or []),
            *(owns or []),
            *(allow or []),
        ]
    ):
        raise ValueError("Invalid option-like argument")
    return invoke(team, "add", name, task, *parts)


@server.tool()
def swarm_issue(
    team: str,
    action: Literal[
        "list", "open", "assign", "pick", "ready", "approve", "return", "drop"
    ],
    issue: int = 0,
    title: str = "",
    member: str = "",
    note: str = "",
) -> str:
    """Track shared work. Open needs a title and optional member as owner. Assign and ready need a member. Return needs a note. Changes post to the board and mentions can spend a wake credit."""
    if action == "list":
        return invoke(team, "issues")
    if member and action not in {"open", "assign", "ready"}:
        raise ValueError("Only open, assign and ready take a member")
    if note and action in {"open", "assign", "pick"}:
        raise ValueError("Post the note to the board instead")
    parts = [title if action == "open" else issue, member, note]
    return invoke(team, "issue", "--", action, *(x for x in parts if x))


@server.tool()
def swarm_command(
    team: str,
    action: Literal["list", "allow", "deny"],
    command: int = 0,
    always: bool = False,
    reason: str = "",
) -> str:
    """Answer members who ask to run a command. Read the exact command first. It runs unsandboxed as the user in the member's checkout. Always also allows the same command from the same member later. Deny revokes that."""
    if action == "list":
        return invoke(team, "commands")
    if action == "allow":
        return invoke(team, "allow", command, "always" if always else "once")
    return invoke(team, "deny", "--", command, reason)


@server.tool()
def swarm_post(team: str, message: str) -> str:
    """Send a message starting with @recipient or #issue, max 280 characters. Mentions can spend a wake credit."""
    return invoke(team, "post", "--", "lead", message)


@server.tool()
def swarm_message(
    team: str,
    action: Literal["tell", "ask", "ack", "reply"],
    target: str,
    message: str = "",
) -> str:
    """Tell a member silently or ask for an answer. For ack and reply use the request ID as target. Only ask and reply can wake a member."""
    if action == "ack":
        if message:
            raise ValueError("Use reply to send an answer")
        return invoke(team, action, "--", target)
    return invoke(team, action, "--", target, message)


@server.tool()
def swarm_search(
    team: str,
    query: str = "",
    sender: str = "",
    recipient: str = "",
    after: int | None = None,
    limit: int = 20,
) -> str:
    """Search team messages by text, exact sender or recipient, and message ID. Returns JSON."""
    parts = ["--json", "--limit", limit]
    if after is not None:
        parts.extend(["--after", after])
    if sender:
        parts.append("--from=" + sender)
    if recipient:
        parts.append("--to=" + recipient)
    return invoke(team, "board", *parts, "--", query)


@server.tool()
def swarm_control(
    team: str,
    action: Literal[
        "status",
        "json",
        "board",
        "pending",
        "events",
        "detach",
        "shutdown",
        "pause",
        "resume",
        "stop",
        "kill",
        "recover",
        "retry-release",
        "clean",
        "model",
        "title",
        "provision",
        "wake",
    ],
    target: str = "",
    value: str = "",
    provider: str = "",
    model: str | None = None,
    slots: int | None = None,
    seconds: int | None = None,
) -> str:
    """Use target for names, group, all, title or slot count. For model/wake supply value as model ID or new assignment. Only wake supports changing provider."""
    parts = []
    if action in {
        "pause",
        "resume",
        "stop",
        "kill",
        "recover",
        "retry-release",
        "clean",
        "model",
        "title",
        "provision",
        "wake",
    }:
        parts.append(target)
    if action in {"wake", "model"}:
        parts.append(value)
    if action != "wake" and (
        provider or any(x is not None for x in (model, slots, seconds))
    ):
        raise ValueError("Provider, model, slots and seconds overrides require wake")
    if action == "wake":
        for key, x in (("model", model), ("slots", slots), ("seconds", seconds)):
            if x is not None:
                parts.append(f"--{key}={x}")
    if action == "wake" and provider:
        check_provider(provider)
        parts.extend(["--provider", provider])
    if target.startswith("-") or value.startswith("-"):
        raise ValueError("Invalid option-like argument")
    return invoke(team, action, *parts)


if __name__ == "__main__":
    server.run(transport="stdio")
