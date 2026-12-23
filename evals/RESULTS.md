# How Swarm performs

We gave the same code review to one agent and to teams of four, then counted the bugs each found. The tests ran on December 22, 2026.

- **For everyday reviews, split the files across a team.** Four agents that each read different files found 13% more bugs than one agent, in half the time, for 14% more money.
- **For the most bugs, add peer review.** That team had the highest average, 80 bugs per review. It cost 3.4 times as much as splitting the files alone.
- **A team is not the only way to get there.** One agent told to read everything four times found 77 bugs for about the same money as peer review, and beat it in two of three trials. It took 44% longer.

These results cover code review on one Python library. They do not tell you how a team does at building features.

## Bugs found

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/bugs-dark.svg">
  <img src="results/bugs-light.svg" width="760" alt="Bar chart of average verified bugs per review. Team with peer review 80, one agent with four passes 77, team with chat 72, one agent with two passes 72, team with split files 68, one agent with one pass 61.">
</picture>

| Setup | Bugs in trials 1, 2, 3 | Average bugs | Minutes | Cost |
|---|---:|---:|---:|---:|
| Team, peer review | 88, 76, 75 | 79.7 | 4.9 | $7.32 |
| One agent, 4 passes | 73, 79, 80 | 77.3 | 7.1 | $6.98 |
| Team, chat | 74, 71, 71 | 72.0 | 2.5 | $3.53 |
| One agent, 2 passes | 74, 70, 71 | 71.7 | 4.2 | $3.29 |
| Team, split files | 71, 65, 69 | 68.3 | 1.5 | $2.16 |
| One agent, 1 pass | 64, 62, 56 | 60.7 | 3.0 | $1.89 |

Cost is the price Claude Code reports for each run. A subscription may count usage differently.

## Speed

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/minutes-dark.svg">
  <img src="results/minutes-light.svg" width="760" alt="Bar chart of average minutes per review. Team with split files 1.5, team with chat 2.5, one agent with one pass 3.0, one agent with two passes 4.2, team with peer review 4.9, one agent with four passes 7.1.">
</picture>

Treat the times as approximate. Setups in the same trial ran at the same time.

## Cost

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/cost-dark.svg">
  <img src="results/cost-light.svg" width="760" alt="Scatter plot of verified bugs against cost per review. One agent with one pass is cheapest at $1.89 and 61 bugs. Team with split files is $2.16 and 68 bugs. Team with peer review is $7.32 and 80 bugs.">
</picture>

Going from one agent to a split team cost about $0.03 for each extra bug. Going from a split team to peer review cost about $0.46 for each extra bug.

## What peer review adds

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/review-dark.svg">
  <img src="results/review-light.svg" width="760" alt="Stacked bar chart of findings from the peer review team. Trial 1 went from 75 to 92, trial 2 from 70 to 82, trial 3 from 72 to 79.">
</picture>

Each agent sent its finished list to a teammate, who checked it and looked for missed bugs. This step added 17, 12 and 7 findings. The chart counts lines in the findings files, so its totals include a few duplicates that the bug counts leave out.

Peer review also wasted work. In 7 of 12 reviews, an extra round went to restoring a missing space in the findings file. Our brief demanded an exact format, which contributed.

## Which setup to use

| You want | Use |
|---|---|
| A quick everyday review | A team with split files and no required messages |
| The most bugs from one setup | A team with peer review |
| The most bugs at any price | Peer review and one agent with four passes, with the findings merged |

We did not run the merged setup as its own test. Combining the lists from runs we already had gives 90, 82 and 84 bugs, an average of 85.3.

## How we tested

- The code was ten modules of [boltons](https://github.com/mahmoud/boltons) 25.0.0, about 9,600 lines, under a different package name.
- A script planted 24 bugs in each trial's copy, with a different set each time. Every planted bug fails the library's own tests. We removed those tests from the copy, and we dropped any bug that pyflakes could catch.
- Every agent was Claude Opus 5.6 at medium effort, running through the Claude Code CLI. Agents could read files and write their findings. They could not run code or open files outside their own folders.
- "Team, peer review" is Swarm at commit `01902e8`, using the issue board. "Team, chat" is the version from December 21, 2026, before the issue board existed. "Team, split files" is `01902e8` with agents told not to message each other.

Planted bugs did not separate the setups. Every run found 22 or 23 of the 24. The difference came from bugs that were already in the library. The runs reported 76 distinct ones, and we wrote a check for each. All 76 reproduced on the original code.

## Limits

- There were three trials, all on one library. The planted bugs changed, but the library's own bugs did not, so the trials are not fully independent.
- We decided to count the library's own bugs after seeing the first trial.
- We wrote the checks knowing which setup had reported each bug. A check shows that the behavior happens. A few of the 76 are arguable as bugs.
- The scripts that planted and checked the bugs are not in this repository yet. The numbers are in [code-review.csv](results/code-review.csv).

## An earlier test on coding problems

On December 21, 2026 we ran six hard LeetCode problems from LiveCodeBench once, with Codex and the older chat version of Swarm. Every setup solved all six.

| Setup | Seconds | Tokens |
|---|---:|---:|
| One agent | 64.0 | 75,300 |
| Six agents, no messages | 62.4 | 349,252 |
| Six agents with chat | 57.4 | 507,631 |

Small, separate problems are a poor fit for a team. Most of the extra tokens were each agent loading its own context.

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
