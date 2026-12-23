# How Swarm performs

This page compares one Claude Code instance with Swarm on public benchmarks. Both use the same model and tools. The runs ended on December 23, 2026.

**One Claude Code instance did better.** It had the higher overall score on Code Review Bench, in total and in each of the five projects.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/by-project-dark.svg">
  <img src="results/by-project-light.svg" width="860" alt="Code Review Bench F1 scores. All 50 pull requests: one Claude Code 48.6, Swarm 44.6. One Claude Code scored higher in Cal.com, Discourse, Grafana, Keycloak and Sentry.">
</picture>

## Code Review Bench

[Code Review Bench](https://github.com/withmartian/code-review-benchmark) has 50 real pull requests from Sentry, Grafana, Cal.com, Discourse and Keycloak. People listed the issues a good reviewer should find in each one.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/code-review-dark.svg">
  <img src="results/code-review-light.svg" width="860" alt="Code Review Bench. Known issues caught: one Claude Code 70%, Swarm 73%. Reports that were known issues: 37% and 32%. Overall F1 score: 49% and 45%.">
</picture>

| | One Claude Code | Swarm |
|---|---:|---:|
| Known issues caught, of 158 | 111 | 115 |
| Issues reported | 304 | 379 |
| Recall | 70.3% | 72.8% |
| Precision | 37.2% | 32.2% |
| F1 | 48.6% | 44.6% |

**One Claude Code instance scored higher overall.** Its F1 was higher in 28 pull requests, lower in 8 and equal in 14. We chose F1 as the main score before the runs. The gap is 4.0 points, with a 95% range of 1.6 to 6.3.

**Swarm caught slightly more.** It found more known issues in 6 pull requests, fewer in 2 and the same number in 42. The gain is 2.5 points, with a 95% range of -0.7 to 6.1, so it could be chance.

**Swarm reported more issues that are not on the list.** They count against it here. Some may be real problems that the list leaves out. We did not check them.

Swarm cost 6.4 times as much, $215 against $34.

## SWE-bench Pro

We stopped this run early because the two setups were tied. One Claude Code instance and Swarm both solved the first five coding tasks. Five tasks are too few to compare them.

The plan was 40 tasks from the HARD-51 set of [SWE-bench Pro](https://github.com/scaleapi/SWE-bench_Pro-os). Two more tasks were under way when we stopped. The single instance solved both, and Swarm's patches were not graded. Agents could edit files but could not run code, so do not compare these results with the public leaderboard.

## How we tested Code Review Bench

- Every agent was Claude Opus 5.6 at medium effort, running through the Claude Code CLI. Agents could read the diff and the repository. They could not run code or use the network.
- Swarm is commit `01902e8` with four agents. Three review the whole pull request with a different focus and check each other's findings. A lead merges them into one review.
- Claude Sonnet 5.6 matched each review to the known issues, without knowing which setup wrote it. Claude Opus 5.6 repeated the matching and gave F1 scores of 47.8% and 44.6%.
- The scores use the benchmark's default Core profile, which leaves out style and speculative issues.

## Limits

- We ran each pull request once per setup.
- We used the benchmark's matching rule but sent all of a review's issues to the judge in one request, where the official pipeline sends one pair at a time. Do not compare these scores with the public leaderboard.
- The pull requests are public, so the model may have seen them in training.

The numbers for each pull request are in [code-review-bench.csv](results/code-review-bench.csv).

## Redraw the charts

From the repository root, run:

```sh
python3 evals/charts.py
```
