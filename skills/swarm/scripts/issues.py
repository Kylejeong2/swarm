import os
import re
import shutil
import subprocess as sp
import tempfile
import time
from pathlib import Path

from team import git, post, require, validate_request, workspace

LABELS = {
    "review": "In review",
    "doing": "In progress",
    "open": "Unassigned",
    "done": "Done",
}
MAX_ISSUES = 500


def listing(d):
    lines = []
    for status, label in LABELS.items():
        for i, issue in enumerate(d.get("issues", []), 1):
            if issue["status"] == status:
                owner = f" @{issue['owner']}" if issue["owner"] else ""
                reviewer = (
                    f" reviewer @{issue['reviewer']}" if status == "review" else ""
                )
                lines.append(f"#{i} {label}{owner}{reviewer} · {issue['title']}")
    return "\n".join(lines)


def handled(d, n, body):
    match = re.match(
        r"@([a-z0-9_-]+) #(\d+) (is ready for review\.|needs changes\.|is yours: )",
        body,
    )
    if not match or match[1] != n or int(match[2]) > len(d.get("issues", [])):
        return False
    issue = d["issues"][int(match[2]) - 1]
    if match[3] == "is ready for review.":
        return issue["status"] != "review" or issue["reviewer"] != n
    return issue["status"] != "doing" or issue["owner"] != n


def patch_name(number, issue):
    return f"issue-{number}-r{issue['revision']}.patch"


def full_name(number, issue):
    return patch_name(number, issue).replace(".patch", ".full.patch")


def difference(tree, start, end):
    return sp.check_output(
        [
            "git",
            "-C",
            tree,
            "diff-tree",
            "-p",
            "-M",
            "--binary",
            "--no-ext-diff",
            "--no-textconv",
            start,
            end,
        ]
    )


def freeze(d, root, number, issue):
    w = d["workers"].get(issue["owner"])
    if not w or w["mode"] == "inherit" or not w["attempt"]:
        return
    tree = workspace(d, root, issue["owner"])
    folder = root / "patches"
    folder.mkdir(exist_ok=True)
    index = Path(
        git(tree, "rev-parse", "--path-format=absolute", "--git-path", "index")
    )
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        scratch = Path(tmp) / "index"
        shutil.copy2(index, scratch)
        env = dict(os.environ, GIT_INDEX_FILE=str(scratch))
        sp.run(
            ["git", "-C", tree, "add", "-A"], env=env, check=True, capture_output=True
        )
        current = sp.check_output(
            ["git", "-C", tree, "write-tree"], env=env, text=True
        ).strip()
    previous = w.get("frozen")
    start = previous["tree"] if previous else w["base"]
    since = previous["patch"] if previous else "the starting commit"
    patch = difference(tree, start, current)
    note = f"Changes by {issue['owner']} since {since}.\n"
    if not patch:
        note += f"Nothing new. Read {full_name(number, issue)}.\n"
    (folder / patch_name(number, issue)).write_bytes(note.encode() + patch)
    (folder / full_name(number, issue)).write_bytes(
        difference(tree, w["base"], current)
    )
    w["frozen"] = {"tree": current, "patch": patch_name(number, issue)}


def share_patches(d, root, n, mail):
    for i, issue in enumerate(d.get("issues", []), 1):
        if issue["status"] != "review" or issue["reviewer"] != n:
            continue
        for name in (patch_name(i, issue), full_name(i, issue)):
            source = root / "patches" / name
            if source.exists() and not (mail / name).exists():
                shutil.copyfile(source, mail / name)


def member_name(d, value):
    name = value.removeprefix("@")
    require(
        name == "lead"
        or (
            name in d["workers"]
            and d["workers"][name]["status"] != "killed"
            and not d["workers"][name].get("retire")
        ),
        "Name an active member",
    )
    return name


def find(d, value):
    number = value.removeprefix("#")
    issues = d.setdefault("issues", [])
    require(
        number.isascii() and number.isdigit() and 0 < int(number) <= len(issues),
        "Unknown issue",
    )
    return int(number), issues[int(number) - 1]


def open_issue(d, actor, title, owner=""):
    issues = d.setdefault("issues", [])
    title = " ".join(title.split())
    require(
        0 < len(title) <= 120 and "@" not in title,
        "Use a title up to 120 characters without mentions",
    )
    require(len(issues) < MAX_ISSUES, "Issue limit reached")
    owner = member_name(d, owner) if owner else None
    issues.append(
        {
            "title": title,
            "status": "doing" if owner else "open",
            "owner": owner,
            "reviewer": None,
            "opened_by": actor,
            "revision": 0,
            "updated": time.time(),
        }
    )
    number = len(issues)
    return (
        f"@{owner} #{number} is yours: {title}"
        if owner
        else f"#{number} opened: {title}"
    )


def transition(d, root, actor, verb, args):
    if verb == "open":
        return open_issue(d, actor, *args)
    number, issue = find(d, args[0])
    status, owner = issue["status"], issue["owner"]
    note = " ".join(args[2 if verb in ("ready", "assign") else 1 :])
    suffix = f" {note}" if note else ""
    issue["updated"] = time.time()
    if verb == "pick":
        require(status == "open", f"#{number} is already {LABELS[status].lower()}")
        issue.update(status="doing", owner=actor)
        return f"#{number} picked up: {issue['title']}"
    if verb == "assign":
        require(
            actor in ("lead", issue["opened_by"]), "Only the lead or opener can assign"
        )
        require(status in ("open", "doing"), "Return or drop the issue first")
        issue.update(status="doing", owner=member_name(d, args[1]))
        return f"@{issue['owner']} #{number} is yours: {issue['title']}"
    if verb == "ready":
        require(
            status == "doing" and actor in ("lead", owner),
            "Only the owner can request review",
        )
        reviewer = member_name(d, args[1])
        require(reviewer != owner, "Choose another reviewer")
        issue.update(status="review", reviewer=reviewer, revision=issue["revision"] + 1)
        freeze(d, root, number, issue)
        return f"@{reviewer} #{number} is ready for review.{suffix}"
    if verb == "drop":
        require(
            status != "open" and actor in ("lead", owner),
            "Only the owner or lead can drop",
        )
        require(status != "done" or actor == "lead", "Only the lead can reopen")
        issue.update(status="open", owner=None, reviewer=None)
        return f"#{number} is unassigned again.{suffix}"
    require(status == "review", f"#{number} is not in review")
    require(
        actor in ("lead", issue["reviewer"]) and actor != owner,
        "Only the reviewer can decide",
    )
    if verb == "approve":
        issue.update(status="done")
        return f"#{number} approved.{suffix}"
    if owner in d["workers"] and d["workers"][owner]["status"] == "killed":
        issue.update(status="open", owner=None, reviewer=None)
        return f"#{number} needs changes and a new owner.{suffix}"
    issue.update(status="doing", reviewer=None)
    return f"@{owner} #{number} needs changes.{suffix}"


def apply(root, d, actor, args):
    validate_request(["issue", *args])
    require(
        not re.search(r"[\x00\ud800-\udfff]", " ".join(args)),
        "Use valid Unicode text without NUL bytes or unpaired surrogates",
    )
    body = transition(d, root, actor, args[0], args[1:])
    post(root / "board", actor, body, d)
    return body
