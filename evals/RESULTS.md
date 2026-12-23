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

## On a larger library, planted bugs were a tie

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/larger-dark.svg">
  <img src="results/larger-light.svg" width="860" alt="Three reviews of networkx. Planted bugs: one agent 114 of 120, Swarm 116 of 120. Different library bugs: one agent 2, Swarm 12.">
</picture>

We repeated the test on 24 networkx modules with 40 planted bugs per review. We chose planted bugs as the main score before running it, and the two were level.

| Review | One agent, planted | Swarm, planted | One agent, library | Swarm, library |
|---|---:|---:|---:|---:|
| 1 | 38 | 39 | 2 | 8 |
| 2 | 37 | 38 | 1 | 6 |
| 3 | 39 | 39 | 1 | 8 |

The gap was in bugs already in networkx. The reviews reported 12 different ones, and all 12 reproduced on the original code. Swarm found all 12. One agent found 2 of them. We decided to check these after seeing the reports. Swarm cost about 2.6 times as much here.

## When one agent comes close

On boltons, Swarm does more reading than one agent does in a single pass, and it costs about four times as much. When we told one agent to read everything four times, at about the same cost as Swarm, it averaged 77 bugs and beat Swarm in two of three reviews. Its results are in the CSV as `solo-4-passes`, next to the other setups we tried.

## How we tested

- The networkx test used version 3.4.2 and the same prompts, model and tools. The points below describe the boltons test.
- The code was ten modules of [boltons](https://github.com/mahmoud/boltons) 25.0.0, about 9,600 lines, under a different package name.
- A script planted 24 bugs in each trial's copy, with a different set each time. Every planted bug fails the library's own tests. We removed those tests from the copy, and we dropped any bug that pyflakes could catch.
- Every agent was Claude Opus 5.6 at medium effort, running through the Claude Code CLI. Agents could read files and write their findings. They could not run code or open files outside their own folders.
- Swarm is commit `01902e8`, with four agents using the issue board. The single agent read every file once.

Planted bugs did not separate the two. Every run found 22 or 23 of the 24. The difference came from bugs that were already in the library. The runs reported 76 distinct ones, and we wrote a check for each. All 76 reproduced on the original code.

## Limits

- There were three trials on each of two libraries. The planted bugs changed, but each library's own bugs did not, so the trials are not fully independent.
- We did not run the four-read agent on networkx, so we do not know if it would close the gap there.
- Both libraries are public, so the model may have seen them in training.
- We decided to count the library's own bugs after seeing the first trial.
- We wrote the checks knowing which setup had reported each bug. A check shows that the behavior happens. A few of the 76 are arguable as bugs.
- The scripts that planted and checked the bugs are not in this repository yet. The numbers are in [code-review.csv](results/code-review.csv) and [library-bugs.csv](results/library-bugs.csv).

## An earlier test on coding problems

On December 21, 2026 we ran six hard LeetCode problems from LiveCodeBench once, with Codex and an older version of Swarm. One agent and Swarm both passed all 240 hidden tests, so the problems were too easy to compare accuracy.

## What we want to test next

1. **Review real pull requests.** [Code Review Bench](https://github.com/withmartian/code-review-benchmark) has 50 pull requests with 173 known issues.
2. **Build two features at once.** [CooperBench](https://github.com/cooperbench/CooperBench) compares one agent with a team on the same work.
3. **Build one large feature.** [FeatureBench](https://github.com/LiberCoders/FeatureBench) grades features with hidden tests.
4. **Fix real bugs.** [SWE-bench Pro](https://github.com/scaleapi/SWE-bench_Pro-os) checks that Swarm does no worse than one agent on ordinary fixes.

Each test should include one agent with the same budget as Swarm.

## Redraw the charts

From the repository root, run:

```sh
python3 evals/charts.py
```

To run a small review test yourself, follow the [eval guide](README.md).
