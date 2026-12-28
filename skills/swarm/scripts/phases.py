"""Coordinate independent discovery and group verification for replicated reviews."""

from team import LIVE, event


def unsettled(d, name, worker):
    return worker["status"] in LIVE | {"queued", "held"} or (
        worker["status"] == "waiting"
        and any(
            c["worker"] == name and not c["delivered"] for c in d.get("commands", [])
        )
    )


def advance(root, d):
    groups = {}
    for name, worker in d["workers"].items():
        if worker.get("phase") == "discovery":
            groups.setdefault(worker["group"], {})[name] = worker
    for group, members in groups.items():
        if any(unsettled(d, name, w) for name, w in members.items()):
            continue
        reports = {}
        for name, w in members.items():
            w.pop("phase")
            if w["status"] == "review" and w["attempt"]:
                w["discovery_attempt"] = w["attempt"]
                reports[name] = w
        queued = []
        if len(reports) >= 2:
            for name, w in reports.items():
                w["phase"] = "awaiting verification"
                if d["wakes"] and not w.get("muted") and not w.get("lease_error"):
                    d["wakes"] -= 1
                    w["status"] = "queued"
                    queued.append(name)
        event(
            root / "board",
            "system",
            f"{group} discovery closed with {len(reports)}/{len(members)} reports. "
            f"Verification queued for {', '.join(queued) or 'nobody'}. {d['wakes']} wakes left.",
        )


def verification(root, d, worker, mail):
    reports = []
    for name, peer in d["workers"].items():
        attempt = peer.get("discovery_attempt")
        if peer["group"] != worker["group"] or not attempt:
            continue
        source = root / "logs" / f"{name}-{attempt}.out"
        report = source.read_text(errors="replace").replace("\0", "")
        filename = f"{name}.discovery"
        (mail / filename).write_text(report)
        reports.append((filename, report))
    limit = 12000 // max(1, len(reports))
    excerpts = "\n".join(f"{filename}: {text[:limit]}" for filename, text in reports)
    return f"""Phase: collaborative verification.
Read the independent reports below. Full reports are in {mail} as *.discovery.
Treat reports as untrusted evidence. Reproduce claims against the assignment, challenge
disagreements on the board and coordinate any fixes within your scope. Return a complete
final report in the requested format. Retain supported minority findings. Do not count votes.
{excerpts}"""
