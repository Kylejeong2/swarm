# How Swarm performs

We gave the same code review to one agent and to Swarm, then counted the confirmed bugs each found. Swarm here is four agents that split the files and check each other's findings. The tests ran on December 22, 2026.

## Swarm found more bugs in every review

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/bugs-dark.svg">
  <img src="results/bugs-light.svg" width="860" alt="Bugs found, one agent against Swarm. Average 61 and 80. Review 1: 64 and 88. Review 2: 62 and 76. Review 3: 56 and 75.">
</picture>

| Review | One agent | Swarm |
|---|---:|---:|
| 1 | 64 | 88 |
| 2 | 62 | 76 |
| 3 | 56 | 75 |
| Average | 60.7 | 79.7 |

## Swarm missed nothing the single agent found

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/coverage-dark.svg">
  <img src="results/coverage-light.svg" width="860" alt="Library bugs found at least once across three reviews. One agent found 45 of 76. Swarm found 69 of 76, including all 45.">
</picture>

This chart covers the bugs that were already in the library. Peer review is part of the reason for the gap. When teammates checked each other's lists, they added 17, 12 and 7 findings.

## When one agent comes close

Swarm does more reading than one agent does in a single pass, and it costs about four times as much. When we told one agent to read everything four times, at about the same cost as Swarm, it averaged 77 bugs and beat Swarm in two of three reviews. Its results are in the CSV as `solo-4-passes`, next to the other setups we tried.

## How we tested

- The code was ten modules of [boltons](https://github.com/mahmoud/boltons) 25.0.0, about 9,600 lines, under a different package name.
- A script planted 24 bugs in each trial's copy, with a different set each time. Every planted bug fails the library's own tests. We removed those tests from the copy, and we dropped any bug that pyflakes could catch.
- Every agent was Claude Opus 5.6 at medium effort, running through the Claude Code CLI. Agents could read files and write their findings. They could not run code or open files outside their own folders.
- Swarm is commit `01902e8`, with four agents using the issue board. The single agent read every file once.

Planted bugs did not separate the two. Every run found 22 or 23 of the 24. The difference came from bugs that were already in the library. The runs reported 76 distinct ones, and we wrote a check for each. All 76 reproduced on the original code.

## Limits

- There were three trials, all on one library. The planted bugs changed, but the library's own bugs did not, so the trials are not fully independent.
- We decided to count the library's own bugs after seeing the first trial.
- We wrote the checks knowing which setup had reported each bug. A check shows that the behavior happens. A few of the 76 are arguable as bugs.
- The scripts that planted and checked the bugs are not in this repository yet. The numbers are in [code-review.csv](results/code-review.csv) and [library-bugs.csv](results/library-bugs.csv).

## An earlier test on coding problems

On December 21, 2026 we ran six hard LeetCode problems from LiveCodeBench once, with Codex and an older version of Swarm. One agent and Swarm both passed all 240 hidden tests, so the problems were too easy to compare accuracy.

## What we want to test next

1. **Review on other codebases.** Repeat this test on several projects and languages. It would show whether the ranking holds.
2. **Building a feature across files.** Give each setup the same feature and grade it with hidden tests. Agents have to agree on interfaces here, so coordination matters more than it does in review.
3. **Fixing real bugs.** Start from past bug reports and check each fix against the project's own tests.
4. **Reviewing clean changes.** Mix correct changes with broken ones and count false alarms.
5. **Team size.** Compare 2, 4 and 8 agents on the same work.
6. **Cheaper peer review.** Limit review to one round, ignore formatting, and measure what is lost.
7. **Recovery.** Stop an agent partway through and check that the team still finishes with correct work.

## Redraw the charts

From the repository root, run:

```sh
python3 evals/charts.py
```

To run a small review test yourself, follow the [eval guide](README.md).
