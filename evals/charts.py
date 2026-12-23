"""Draw the result charts from results/code-review.csv. Standard library only."""

import csv
from pathlib import Path
from statistics import mean

HERE = Path(__file__).parent / "results"
SETUPS = {
    "solo": ("One agent, 1 pass", "single"),
    "solo-2-passes": ("One agent, 2 passes", "single"),
    "solo-4-passes": ("One agent, 4 passes", "single"),
    "team-split": ("Team, split files", "team"),
    "team-chat": ("Team, chat", "team"),
    "team-review": ("Team, peer review", "team"),
}
THEMES = {
    "light": {
        "surface": "#ffffff",
        "ink": "#191919",
        "muted": "#666666",
        "grid": "#e7e7e7",
        "team": "#257de0",
        "single": "#f47230",
        "added": "#00b894",
    },
    "dark": {
        "surface": "#191919",
        "ink": "#efefef",
        "muted": "#9c9c9c",
        "grid": "#303030",
        "team": "#338ced",
        "single": "#e76624",
        "added": "#00a888",
    },
}
KINDS = [("team", "Team of 4 agents"), ("single", "One agent")]
WIDTH = 760
LEFT = 170
RIGHT = 700


def text(x, y, body, fill, size=13, anchor="start", weight=400):
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}" font-size="{size}" '
        f'text-anchor="{anchor}" font-weight="{weight}">{body}</text>'
    )


def line(x1, y1, x2, y2, stroke):
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
        f'stroke="{stroke}"/>'
    )


def dot(x, y, fill, ring, r=5):
    return (
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" '
        f'stroke="{ring}" stroke-width="2"/>'
    )


def bar(x, y, width, fill, height=20):
    end = x + width
    return (
        f'<path d="M{x:.1f} {y}H{end - 4:.1f}q4 0 4 4V{y + height - 4}'
        f'q0 4 -4 4H{x:.1f}Z" fill="{fill}"/>'
    )


def legend(entries, c, y=74):
    out, x = [], 24
    for fill, label in entries:
        out.append(
            f'<rect x="{x}" y="{y - 10}" width="12" height="12" rx="3" fill="{fill}"/>'
        )
        out.append(text(x + 18, y, label, c["muted"], 12))
        x += 40 + 7 * len(label)
    return out


def frame(title, subtitle, height, c, body):
    opening = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" '
        f'width="{WIDTH}" height="{height}" role="img" aria-label="{title}" '
        "font-family=\"-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif\">"
    )
    return "\n".join(
        [
            opening,
            f'<rect width="{WIDTH}" height="{height}" fill="{c["surface"]}"/>',
            text(24, 32, title, c["ink"], 18, weight=600),
            text(24, 53, subtitle, c["muted"], 12),
            *body,
            "</svg>\n",
        ]
    )


def ranked(rows, field):
    pairs = [
        (name, [float(r[field]) for r in rows if r["setup"] == name]) for name in SETUPS
    ]
    return sorted(pairs, key=lambda p: mean(p[1]), reverse=field == "total_bugs")


def bars(rows, c, field, title, subtitle, ticks, scale, show):
    def at(value):
        return LEFT + (RIGHT - LEFT) * value / ticks[-1]

    data = ranked(rows, field)
    bottom = 98 + 38 * len(data)
    body = legend([(c[k], label) for k, label in KINDS], c)
    for tick in ticks:
        body.append(line(at(tick), 92, at(tick), bottom, c["grid"]))
        body.append(text(at(tick), bottom + 18, tick, c["muted"], 12, "middle"))
    for i, (name, values) in enumerate(data):
        label, kind = SETUPS[name]
        values = [v / scale for v in values]
        y = 100 + 38 * i
        body.append(text(LEFT - 10, y + 15, label, c["ink"], 13, "end"))
        body.append(bar(LEFT, y, at(mean(values)) - LEFT, c[kind]))
        body += [dot(at(v), y + 10, c["ink"], c["surface"], 4) for v in values]
        edge = max(at(mean(values)), at(max(values)))
        body.append(
            text(edge + 12, y + 15, show(mean(values)), c["ink"], 13, weight=600)
        )
    return frame(title, subtitle, bottom + 34, c, body)


def bugs(rows, c):
    return bars(
        rows,
        c,
        "total_bugs",
        "Peer review found the most bugs on average",
        "Verified bugs per review. Bars are the average of three trials. Dots are the trials.",
        [0, 20, 40, 60, 80, 100],
        1,
        lambda v: f"{v:.0f}",
    )


def minutes(rows, c):
    return bars(
        rows,
        c,
        "seconds",
        "Splitting the files was the fastest way to review",
        "Minutes per review. Bars are the average of three trials. Dots are the trials.",
        [0, 2, 4, 6, 8],
        60,
        lambda v: f"{v:.1f}",
    )


def cost(rows, c):
    top, bottom, left = 96, 366, 64

    def x(v):
        return left + (RIGHT - left) * v / 9

    def y(v):
        return bottom - (bottom - top) * (v - 55) / 30

    body = legend([(c[k], label) for k, label in KINDS], c)
    for tick in range(55, 86, 5):
        body.append(line(left, y(tick), RIGHT, y(tick), c["grid"]))
        body.append(text(left - 10, y(tick) + 4, tick, c["muted"], 12, "end"))
    for tick in range(10):
        body.append(text(x(tick), bottom + 20, f"${tick}", c["muted"], 12, "middle"))
    body.append(
        text(
            (left + RIGHT) / 2, bottom + 42, "Cost per review", c["muted"], 12, "middle"
        )
    )
    offsets = {
        "solo-2-passes": (-12, -6, "end"),
        "team-chat": (12, -6, "start"),
        "solo-4-passes": (0, 22, "middle"),
    }
    for name, (label, kind) in SETUPS.items():
        mine = [r for r in rows if r["setup"] == name]
        px = x(mean(float(r["usd"]) for r in mine))
        py = y(mean(float(r["total_bugs"]) for r in mine))
        dx, dy, anchor = offsets.get(name, (12, 4, "start"))
        body.append(dot(px, py, c[kind], c["surface"], 7))
        body.append(text(px + dx, py + dy, label, c["ink"], 13, anchor))
    return frame(
        "Spending more finds more bugs, but each extra bug costs more",
        "Verified bugs per review against cost, average of three trials. The bug axis starts at 55.",
        bottom + 58,
        c,
        body,
    )


def review(rows, c):
    data = [r for r in rows if r["setup"] == "team-review"]
    left, bottom = 90, 98 + 38 * len(data)

    def at(value):
        return left + (RIGHT - left) * value / 100

    body = legend([(c["team"], "First draft"), (c["added"], "Added in review")], c)
    for tick in range(0, 101, 20):
        body.append(line(at(tick), 92, at(tick), bottom, c["grid"]))
        body.append(text(at(tick), bottom + 18, tick, c["muted"], 12, "middle"))
    for i, r in enumerate(data):
        first, final = int(r["first_draft_claims"]), int(r["final_claims"])
        y = 100 + 38 * i
        body.append(text(left - 10, y + 15, f"Trial {r['trial']}", c["ink"], 13, "end"))
        body.append(
            f'<rect x="{left}" y="{y}" width="{at(first) - left - 2:.1f}" '
            f'height="20" fill="{c["team"]}"/>'
        )
        body.append(bar(at(first), y, at(final) - at(first), c["added"]))
        body.append(
            text(at(final) + 10, y + 15, f"+{final - first}", c["ink"], 13, weight=600)
        )
    return frame(
        "Peer review added findings in every trial",
        "Findings reported by the peer review team, before and after teammates checked them.",
        bottom + 34,
        c,
        body,
    )


def main():
    with (HERE / "code-review.csv").open() as f:
        rows = list(csv.DictReader(f))
    for chart in (bugs, minutes, cost, review):
        for theme, colors in THEMES.items():
            path = HERE / f"{chart.__name__}-{theme}.svg"
            path.write_text(chart(rows, colors))


if __name__ == "__main__":
    main()
