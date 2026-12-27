"""Prepare a review fixture or score a completed Swarm run without model calls."""

import argparse
import json
import re
import subprocess
from pathlib import Path

CLASSIC = {
    "stock": (
        "Accept an order when requested quantity is at most available stock.",
        "qty < stock",
        (4, 4, True),
    ),
    "hold": (
        "Keep a reservation while elapsed minutes are strictly below its limit.",
        "elapsed < limit",
        None,
    ),
    "discount": (
        "Apply a whole percent discount to cents. Round final price down.",
        "cents - cents * percent // 100",
        (101, 1, 99),
    ),
    "shipping": (
        "Round grams up to a whole number of kilograms.",
        "(grams + 999) // 1000",
        None,
    ),
    "pages": (
        "Return the minimum number of pages, including zero for no items.",
        "count // size + 1",
        (10, 5, 2),
    ),
    "offset": (
        "Return the zero-based offset of a one-based page.",
        "(page - 1) * size",
        None,
    ),
    "overlap": (
        "Return whether two nonempty half-open intervals intersect.",
        "max(a, c) <= min(b, d)",
        (0, 2, 2, 3, False),
    ),
    "inside": ("Return whether x is in [start, end).", "start <= x < end", None),
    "expires": (
        "Return whether the current instant is at or after expiry.",
        "now >= expiry",
        None,
    ),
    "remaining": (
        "Return remaining seconds, never negative.",
        "expiry - now",
        (4, 7, 0),
    ),
    "retry": (
        "Delay is twice the previous delay, capped at maximum.",
        "min(previous * 2, maximum)",
        None,
    ),
    "backoff": (
        "Return delay 1 for attempt one, then double for each later attempt.",
        "2 ** attempt",
        (1, 1),
    ),
}
CASES = {
    **CLASSIC,
    "quorum": (
        "Return whether yes votes are strictly more than half of all votes.",
        "yes >= total // 2",
        (2, 5, False),
    ),
    "split": (
        (
            "Share units equally among people. Give one extra to each of the first "
            "remainder people. Return the share for zero-based index i."
        ),
        "units // people + (i < units % people)",
        None,
    ),
    "clock": (
        "Minutes forward from start to end on a 60-minute dial, zero if equal.",
        "abs(end - start) % 60",
        (55, 5, 10),
    ),
    "nearest": (
        "Round units to the nearest multiple of step, breaking ties upward.",
        "((2 * units + step) // (2 * step)) * step",
        None,
    ),
    "median": (
        "Return the middle of three numbers after sorting, including duplicates.",
        "min(max(a, b), c)",
        (8, 5, 1, 5),
    ),
    "distance": (
        (
            "Return the number of moves on a grid allowing horizontal, vertical "
            "and diagonal unit moves along a shortest path."
        ),
        "max(abs(x1 - x2), abs(y1 - y2))",
        None,
    ),
    "fee": (
        "Charge 2 per unit for the first 10 units and 1 per additional unit.",
        "units * (2 if units <= 10 else 1)",
        (11, 21),
    ),
    "wrap": (
        "Return the zero-based position after moving backward by moves on a ring.",
        "(position - moves) % length",
        None,
    ),
}
PARAMS = [
    "qty, stock",
    "elapsed, limit",
    "cents, percent",
    "grams",
    "count, size",
    "page, size",
    "a, b, c, d",
    "x, start, end",
    "now, expiry",
    "expiry, now",
    "previous, maximum",
    "attempt",
    "yes, total",
    "units, people, i",
    "start, end",
    "units, step",
    "a, b, c",
    "x1, y1, x2, y2",
    "units",
    "position, moves, length",
]
BRIEF = """Review checks.py against its docstrings. Inputs are integers from 0 through 100.
Page, size and attempt are positive. Intervals are nonempty and ordered by their endpoints.
Report only incorrect functions. For each give a line 'BUG name' followed by a concrete
counterexample, expected and actual results. If none, say PASS. Read only the two project files. No edits or network calls.
"""


EXTRA_RULES = """Total, people, step and length are positive. Yes votes cannot exceed total.
Index i is below people. Dial values are below 60. Position is below length.
"""


def source(classic=False):
    cases = CLASSIC if classic else CASES
    params_list = PARAMS[: len(CLASSIC)] if classic else PARAMS
    return "\n".join(
        f'def {name}({params}):\n    """{spec}"""\n    return {expr}\n'
        for (name, (spec, expr, _)), params in zip(
            cases.items(), params_list, strict=True
        )
    )


def prepare(root, classic=False):
    root.mkdir(parents=True)
    (root / "checks.py").write_text(source(classic))
    (root / "brief.txt").write_text(BRIEF if classic else BRIEF + EXTRA_RULES)
    for args in (
        ["init", "-q"],
        ["add", "checks.py", "brief.txt"],
        [
            "-c",
            "user.name=Eval",
            "-c",
            "user.email=eval@example.org",
            "commit",
            "-qm",
            "Review fixture",
        ],
    ):
        subprocess.run(["git", *args], cwd=root, check=True)


def findings(root, workers, expected, discovery=False):
    claims = []
    failed = []
    for name, w in workers.items():
        if w["status"] in {"running", "queued", "stopping", "pausing"}:
            raise ValueError("Wait for completion")
        attempt = w.get("discovery_attempt") if discovery else w["attempt"]
        if not attempt or (not discovery and w["status"] != "review"):
            failed.append(name)
            continue
        path = root / "logs" / f"{name}-{attempt}.out"
        answer = path.read_text()
        found = re.findall(r"^BUG (\w+)\b", answer, re.MULTILINE)
        if not found and not re.search(r"^PASS\b", answer, re.MULTILINE):
            failed.append(name)
        claims.extend(found)
    unique = set(claims)
    hits = unique & expected
    return {
        "failed_or_unparsed": failed,
        "hits": sorted(hits),
        "missed": sorted(expected - unique),
        "false_alarms": sorted(unique - expected),
        "recall": len(hits) / len(expected),
        "precision": len(hits) / len(unique) if unique else None,
        "duplicate_claims": len(claims) - len(unique),
    }


def score(root, classic=False):
    d = json.loads((root / "state.json").read_text())
    workers = d["workers"]
    if not workers:
        raise ValueError("Empty team")
    cases = CLASSIC if classic else CASES
    expected = {name for name, (_, _, witness) in cases.items() if witness}
    started = [
        w.get("first_started", w["started"]) for w in workers.values() if "started" in w
    ]
    ended = [w["ended"] for w in workers.values() if "ended" in w]
    metered = sum(w.get("metered_turns", 0) for w in workers.values())
    turns = sum(w["attempt"] for w in workers.values())
    posts = root / "board/posts"
    report = {
        "workers": len(workers),
        "turns": turns,
        **findings(root, workers, expected),
        "messages": len(posts.read_text().splitlines()) if posts.exists() else 0,
        "wall_seconds": round(max(ended) - min(started), 2)
        if len(started) == len(ended) == len(workers)
        and all(w["attempt"] == 1 or "first_started" in w for w in workers.values())
        else None,
        "worker_seconds": round(sum(w.get("elapsed", 0) for w in workers.values()), 2),
        "usd": sum(w.get("reported_usd", 0) for w in workers.values())
        if turns and metered == turns
        else None,
    }

    if any("discovery_attempt" in w for w in workers.values()):
        report["discovery"] = findings(root, workers, expected, discovery=True)
        report["verification_turns"] = sum(
            w.get("phase") == "verification" for w in workers.values()
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "score"])
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--classic", action="store_true", help="Use the original 12 cases"
    )
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.directory, args.classic)
    else:
        print(json.dumps(score(args.directory, args.classic), indent=2))
