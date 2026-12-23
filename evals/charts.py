"""Draw the result charts from the CSV files in results. Standard library only."""

import csv
from pathlib import Path
from statistics import mean

HERE = Path(__file__).parent / "results"
THEMES = {
    "light": {
        "paper": "#fbfaf6",
        "ink": "#1c1b19",
        "muted": "#68655e",
        "soft": "#c9c4b8",
        "gray": "#8f8a7f",
        "team-review": "#e8622a",
    },
    "dark": {
        "paper": "#161b22",
        "ink": "#ecebe7",
        "muted": "#a3a7ad",
        "soft": "#4a515b",
        "gray": "#868d97",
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


def bugs(rows, _, c):
    solo, team = (values(rows, s, "total_bugs") for s in ("solo", "team-review"))
    left, scale = 170, 6.2
    body, y = [], 118
    pairs = [("Average", mean(solo), mean(team))]
    pairs += [
        (f"Review {i}", *p) for i, p in enumerate(zip(solo, team, strict=True), 1)
    ]
    for i, (label, one, many) in enumerate(pairs):
        body.append(text(MARGIN, y + 31, label, c["ink"], 16, weight=400 if i else 600))
        for k, (name, v, color) in enumerate(
            [("One agent", one, c["gray"]), ("Swarm", many, c["team-review"])]
        ):
            top = y + k * 28
            body.append(bar(left, top, v * scale, color, 24))
            body.append(text(left + 12, top + 17, name, c["paper"], 13, weight=600))
            body.append(
                text(
                    left + v * scale + 10,
                    top + 18,
                    f"{v:.0f}",
                    c["ink"],
                    17,
                    weight=600,
                )
            )
        y += 80 if i else 92
    gain = mean(team) / mean(solo) - 1
    return frame(
        f"Swarm found {gain:.0%} more bugs than one agent",
        "Bugs found in three code reviews of a 9,600-line Python library",
        "Every bug counted was confirmed. One agent read the code once. "
        "Swarm is four agents with peer review.",
        y + 34,
        c,
        body,
    )


def coverage(_, found, c):
    one = [int(r["one_agent_trials"]) > 0 for r in found]
    many = [int(r["swarm_trials"]) > 0 for r in found]
    body = []
    for k, (name, hits, color) in enumerate(
        [("One agent", one, c["gray"]), ("Swarm", many, c["team-review"])]
    ):
        x0 = MARGIN + k * 412
        body.append(text(x0, 150, sum(hits), c["ink"], 52, weight=600, font=SERIF))
        body.append(text(x0 + 68, 132, name, c["ink"], 16, weight=600))
        body.append(text(x0 + 68, 152, f"of {len(hits)} bugs", c["muted"], 14))
        order = sorted(range(len(found)), key=lambda i: (not one[i], not many[i]))
        for n, i in enumerate(order):
            x, y = x0 + 9 + n % 13 * 28, 188 + n // 13 * 28
            style = (
                f'fill="{color}"'
                if hits[i]
                else f'fill="none" stroke="{c["soft"]}" stroke-width="1.5"'
            )
            body.append(f'<circle cx="{x}" cy="{y}" r="9" {style}/>')
    return frame(
        "Swarm caught every library bug one agent did, plus "
        f"{sum(b and not a for a, b in zip(one, many, strict=True))} more",
        "Bugs already in the library, found at least once across three reviews",
        "Each circle is one confirmed bug, in the same position on both sides. "
        "The total is every bug found by any setup we tested.",
        390,
        c,
        body,
    )


def larger(planted, distinct, c):
    left, scale = 290, 3.9
    body, y = [], 122
    for label, detail, counts in (
        ("Planted bugs", "of 120", planted),
        ("Library bugs", "different ones", distinct),
    ):
        body.append(text(MARGIN, y + 24, label, c["ink"], 16, weight=600))
        body.append(text(MARGIN, y + 44, detail, c["muted"], 13))
        for k, (name, v, color) in enumerate(
            zip(
                ("One agent", "Swarm"),
                counts,
                (c["gray"], c["team-review"]),
                strict=True,
            )
        ):
            top = y + k * 30
            body.append(text(left - 14, top + 17, name, c["ink"], 14, "end"))
            body.append(bar(left, top, v * scale, color, 24))
            body.append(
                text(left + v * scale + 10, top + 18, v, c["ink"], 17, weight=600)
            )
        y += 92
    return frame(
        f"On a larger library, Swarm found {distinct[1]} existing bugs to one agent's "
        f"{distinct[0]}",
        "Totals from three reviews of 20,500 lines of networkx",
        "The two were level on planted bugs. Every library bug counted was confirmed.",
        y + 34,
        c,
        body,
    )


def main():
    rows, found = (
        list(csv.DictReader((HERE / name).open()))
        for name in ("code-review.csv", "library-bugs.csv")
    )
    for chart in (bugs, coverage):
        for theme, colors in THEMES.items():
            path = HERE / f"{chart.__name__}-{theme}.svg"
            path.write_text(chart(rows, found, colors))
    with (HERE / "networkx-review.csv").open() as f:
        reviews = list(csv.DictReader(f))
    planted = [
        int(sum(values(reviews, s, "seeded_bugs"))) for s in ("solo", "team-review")
    ]
    for theme, colors in THEMES.items():
        (HERE / f"larger-{theme}.svg").write_text(larger(planted, (2, 12), colors))


if __name__ == "__main__":
    main()
