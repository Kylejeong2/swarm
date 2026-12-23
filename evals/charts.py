"""Draw the result charts from results/code-review.csv. Standard library only."""

import csv
from pathlib import Path
from statistics import mean

HERE = Path(__file__).parent / "results"
GROUPS = [
    (
        "One agent",
        [
            ("solo", "Reads once", ""),
            ("solo-2-passes", "Reads twice", ""),
            ("solo-4-passes", "Reads four times", ""),
        ],
    ),
    (
        "Team of four",
        [
            ("team-split", "Split files", "Best value"),
            ("team-chat", "Split files + chat", ""),
            ("team-review", "Split files + peer review", "Most bugs"),
        ],
    ),
]
THEMES = {
    "light": {
        "paper": "#fbfaf6",
        "ink": "#1c1b19",
        "muted": "#68655e",
        "rule": "#dedad0",
        "soft": "#c9c4b8",
        "gray": "#8f8a7f",
        "team-split": "#257de0",
        "team-review": "#e8622a",
    },
    "dark": {
        "paper": "#161b22",
        "ink": "#ecebe7",
        "muted": "#a3a7ad",
        "rule": "#2d333b",
        "soft": "#4a515b",
        "gray": "#868d97",
        "team-split": "#338ced",
        "team-review": "#e76624",
    },
}
WIDTH = 860
MARGIN = 36
SERIF = "Charter, 'Iowan Old Style', Georgia, 'Times New Roman', serif"
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"


def text(x, y, body, fill, size=13, anchor="start", weight=400, font=""):
    family = f' font-family="{font}"' if font else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}" font-size="{size}" '
        f'text-anchor="{anchor}" font-weight="{weight}"{family}>{body}</text>'
    )


def halo(label, paper):
    return label.replace(
        "<text ",
        f'<text paint-order="stroke" stroke="{paper}" stroke-width="6" '
        'stroke-linejoin="round" ',
        1,
    )


def line(x1, y1, x2, y2, stroke, width=1, dash=""):
    dashes = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
        f'stroke="{stroke}" stroke-width="{width}" stroke-linecap="round"{dashes}/>'
    )


def dot(x, y, fill, ring, r):
    return (
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" '
        f'stroke="{ring}" stroke-width="2"/>'
    )


def bar(x, y, width, fill, height=12):
    return (
        f'<path d="M{x:.1f} {y:.1f}h{width - 3:.1f}q3 0 3 3v{height - 6}'
        f'q0 3 -3 3h-{width - 3:.1f}z" fill="{fill}"/>'
    )


def frame(title, subtitle, note, height, c, body):
    opening = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" '
        f'width="{WIDTH}" height="{height}" role="img" aria-label="{title}" '
        f'font-family="{SANS}" style="font-variant-numeric:tabular-nums">'
    )
    return "\n".join(
        [
            opening,
            f'<rect width="{WIDTH}" height="{height}" rx="14" fill="{c["paper"]}"/>',
            text(MARGIN, 52, title, c["ink"], 25, weight=600, font=SERIF),
            text(MARGIN, 78, subtitle, c["muted"], 14),
            *body,
            text(MARGIN, height - 24, note, c["muted"], 11.5),
            "</svg>\n",
        ]
    )


def values(rows, setup, field):
    return [float(r[field]) for r in rows if r["setup"] == setup]


def overview(rows, c):
    top, row = 146, 42
    minutes_x, cost_x = 572, 716

    def bugs_x(v):
        return 236 + 270 * (v - 50) / 40

    bottom = top + 6 * row + 74
    base = mean(values(rows, "solo", "total_bugs"))
    body = [
        text(bugs_x(50), 116, "Bugs found", c["ink"], 14, weight=600),
        text(minutes_x, 116, "Minutes", c["ink"], 14, weight=600),
        text(cost_x, 116, "Cost", c["ink"], 14, weight=600),
        line(MARGIN, 128, WIDTH - MARGIN, 128, c["rule"]),
        line(bugs_x(base), 138, bugs_x(base), bottom, c["soft"], 1.5, "2 5"),
    ]
    for tick in range(50, 91, 10):
        body.append(text(bugs_x(tick), bottom + 18, tick, c["muted"], 12, "middle"))
    y = top
    for group, setups in GROUPS:
        body.append(text(MARGIN, y + 14, group, c["muted"], 12, weight=600))
        y += 24
        for setup, label, tag in setups:
            mid = y + row / 2
            color = c.get(setup, c["gray"])
            weight = 600 if tag else 400
            shift = -3 if tag else 5
            body.append(text(MARGIN, mid + shift, label, c["ink"], 14.5, weight=weight))
            if tag:
                body.append(text(MARGIN, mid + 14, tag, c["muted"], 12))
            found = values(rows, setup, "total_bugs")
            low, high = bugs_x(min(found)), bugs_x(max(found))
            body.append(line(low, mid, high, mid, c["soft"], 3))
            body.append(dot(bugs_x(mean(found)), mid, color, c["paper"], 10))
            body += [
                f'<circle cx="{bugs_x(v):.1f}" cy="{mid:.1f}" r="2.8" fill="{c["ink"]}"/>'
                for v in found
            ]
            body.append(
                text(high + 16, mid + 5, f"{mean(found):.0f}", c["ink"], 15, weight=600)
            )
            minutes = mean(values(rows, setup, "seconds")) / 60
            body.append(bar(minutes_x, mid - 6, minutes * 12.5, color))
            body.append(
                text(
                    minutes_x + minutes * 12.5 + 8,
                    mid + 5,
                    f"{minutes:.1f}",
                    c["ink"],
                    14,
                    weight=weight,
                )
            )
            usd = mean(values(rows, setup, "usd"))
            body.append(bar(cost_x, mid - 6, usd * 7.5, color))
            body.append(
                text(
                    cost_x + usd * 7.5 + 8,
                    mid + 5,
                    f"${usd:.2f}",
                    c["ink"],
                    14,
                    weight=weight,
                )
            )
            y += row
        y += 14
    return frame(
        "Splitting the files is the best value. Peer review finds the most.",
        "Average of three code reviews of the same library, with 24 bugs planted each time",
        "Large dots are averages and small dots are single trials. "
        "The dotted line is one agent reading once. The bug scale starts at 50.",
        bottom + 76,
        c,
        body,
    )


def cost(rows, c):
    left, right, top, bottom = 76, 790, 122, 424

    def x(v):
        return left + (right - left) * v / 8

    def y(v):
        return bottom - (bottom - top) * (v - 55) / 30

    def at(setup):
        return (
            x(mean(values(rows, setup, "usd"))),
            y(mean(values(rows, setup, "total_bugs"))),
        )

    def step(a, b):
        bugs = mean(values(rows, b, "total_bugs")) - mean(values(rows, a, "total_bugs"))
        usd = mean(values(rows, b, "usd")) - mean(values(rows, a, "usd"))
        return f"{bugs:.0f} more bugs", f"for ${usd:.2f} more"

    body = []
    for tick in range(60, 86, 5):
        body.append(line(left, y(tick), right, y(tick), c["rule"]))
        body.append(text(left - 12, y(tick) + 4, tick, c["muted"], 12, "end"))
    for tick in range(0, 9, 2):
        body.append(text(x(tick), bottom + 14, f"${tick}", c["muted"], 12, "middle"))
    body.append(text(left - 40, top - 14, "Bugs found", c["muted"], 12, weight=600))
    body.append(
        text(right, bottom + 34, "Cost per review", c["muted"], 12, "end", weight=600)
    )
    solo, split, review = at("solo"), at("team-split"), at("team-review")
    body.append(line(*solo, *split, c["team-split"], 2.5))
    body.append(
        f'<path d="M{split[0]:.1f} {split[1]:.1f}Q{x(7.7):.1f} {y(67):.1f} '
        f'{review[0]:.1f} {review[1]:.1f}" fill="none" stroke="{c["team-review"]}" '
        'stroke-width="2.5" stroke-linecap="round"/>'
    )
    notes = [
        (solo[0] - 22, (solo[1] + split[1]) / 2 - 4, "end", step("solo", "team-split")),
        (x(5.3), y(66.2), "start", step("team-split", "team-review")),
    ]
    for nx, ny, anchor, (first, second) in notes:
        body.append(
            halo(text(nx, ny, first, c["ink"], 16, anchor, 600, SERIF), c["paper"])
        )
        body.append(halo(text(nx, ny + 19, second, c["muted"], 13, anchor), c["paper"]))
    labels = {
        "solo": ("One agent, once", 16, 5, "start"),
        "solo-2-passes": ("One agent, twice", -14, -10, "end"),
        "solo-4-passes": ("One agent, four times", -16, 5, "end"),
        "team-split": ("Split files", -16, -8, "end"),
        "team-chat": ("Chat", 14, -8, "start"),
        "team-review": ("Peer review", -16, -8, "end"),
    }
    for setup, (label, dx, dy, anchor) in labels.items():
        px, py = at(setup)
        accent = setup in c
        body.append(
            dot(px, py, c.get(setup, c["gray"]), c["paper"], 10 if accent else 7)
        )
        body.append(
            text(
                px + dx,
                py + dy,
                label,
                c["ink"] if accent else c["muted"],
                14 if accent else 13,
                anchor,
                600 if accent else 400,
            )
        )
    return frame(
        "The first extra bugs are cheap. The last ones are not.",
        "Bugs found against cost, average of three reviews",
        "Lines link the setups being compared and are not measurements. "
        "The bug scale starts at 55.",
        bottom + 88,
        c,
        body,
    )


def review(rows, c):
    left, right, top, bottom = 300, 560, 138, 402

    def y(v):
        return bottom - (bottom - top) * (v - 68) / 26

    body = [
        text(left, top - 22, "First draft", c["muted"], 13, "middle", 600),
        text(right, top - 22, "After peer review", c["muted"], 13, "middle", 600),
        line(left, top - 8, left, bottom, c["rule"]),
        line(right, top - 8, right, bottom, c["rule"]),
    ]
    for r in rows:
        if r["setup"] != "team-review":
            continue
        first, final = int(r["first_draft_claims"]), int(r["final_claims"])
        body.append(line(left, y(first), right, y(final), c["team-review"], 3))
        body.append(dot(left, y(first), c["gray"], c["paper"], 8))
        body.append(dot(right, y(final), c["team-review"], c["paper"], 9))
        body.append(
            text(left - 20, y(first) + 5, first, c["ink"], 16, "end", weight=600)
        )
        body.append(
            text(left - 52, y(first) + 5, f"Trial {r['trial']}", c["muted"], 13, "end")
        )
        body.append(text(right + 20, y(final) + 5, final, c["ink"], 16, weight=600))
        body.append(
            text(right + 52, y(final) + 5, f"{final - first} added", c["muted"], 13)
        )
    return frame(
        "A second pair of eyes added findings every time",
        "Findings listed by the peer review team before and after teammates checked them",
        "Counts are lines in the findings files, including a few duplicates.",
        bottom + 62,
        c,
        body,
    )


def main():
    with (HERE / "code-review.csv").open() as f:
        rows = list(csv.DictReader(f))
    for chart in (overview, cost, review):
        for theme, colors in THEMES.items():
            path = HERE / f"{chart.__name__}-{theme}.svg"
            path.write_text(chart(rows, colors))


if __name__ == "__main__":
    main()
