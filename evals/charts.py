"""Draw the result charts from the CSV files in results. Standard library only."""

import csv
from pathlib import Path

HERE = Path(__file__).parent / "results"
CORE_JUDGE = "claude-sonnet-5-6"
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


def score(rows, setup, judge=CORE_JUDGE):
    rows = [r for r in rows if r["setup"] == setup and r["judge"] == judge]
    known, found, reported, matched = (
        sum(int(r[k]) for r in rows)
        for k in ("known_issues", "known_found", "reported", "reported_matched")
    )
    recall, precision = found / known, matched / reported
    return recall, precision, 2 * recall * precision / (recall + precision)


def code_review(rows, c):
    left, scale = 330, 4.4
    one, many = score(rows, "claude-code"), score(rows, "swarm")
    labels = [
        ("Known issues caught", "Recall"),
        ("Reports that were known issues", "Precision"),
        ("Overall score", "F1, the main score"),
    ]
    body, y = [], 122
    for (label, detail), a, b in zip(labels, one, many, strict=True):
        body.append(text(MARGIN, y + 24, label, c["ink"], 15, weight=600))
        body.append(text(MARGIN, y + 44, detail, c["muted"], 13))
        for k, (v, color) in enumerate(((a, c["gray"]), (b, c["team-review"]))):
            top = y + k * 28
            name = ("One Claude Code", "Swarm")[k]
            body.append(bar(left, top, v * 100 * scale, color, 24))
            body.append(text(left + 12, top + 17, name, c["paper"], 13, weight=600))
            body.append(
                text(
                    left + v * 100 * scale + 10,
                    top + 18,
                    f"{v:.0%}",
                    c["ink"],
                    17,
                    weight=600,
                )
            )
        y += 84
    return frame(
        "Swarm caught slightly more, and scored lower overall",
        "Code Review Bench: 50 real pull requests with 158 known issues",
        "A report that matches no known issue counts against precision, even if it is a real problem.",
        y + 34,
        c,
        body,
    )


def main():
    with (HERE / "code-review-bench.csv").open() as f:
        rows = list(csv.DictReader(f))
    for theme, colors in THEMES.items():
        (HERE / f"code-review-{theme}.svg").write_text(code_review(rows, colors))


if __name__ == "__main__":
    main()
