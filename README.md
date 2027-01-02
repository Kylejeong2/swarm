<h1 align="center">Swarm</h1>

<p align="center">Run a team of coding agents from one chat. They share an issue board and review each other's patches. You decide what gets merged.</p>

<p align="center">
  <a href="https://github.com/Kylejeong2/swarm/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Kylejeong2/swarm/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-b93a0b"></a>
</p>

Swarm is an agent skill with a small Python runtime. Your current chat becomes the lead. It splits the work into issues, starts workers in separate Git worktrees and keeps you in charge of what gets merged.

Workers are the agent CLIs you already have: Claude Code, Codex or Antigravity. You can also plug in your own. There is no hosted service and no extra account. The runtime uses only the Python standard library. The optional MCP server also needs uv.

## Install

You need macOS or Linux, Git, and at least one agent CLI that is signed in. `python3 --version` must show 3.10 or later. The install command also needs Node.js.

```sh
npx skills add Kylejeong2/swarm --global
```

Then ask your agent for a team:

```text
/swarm fix the CSV importer. Quoted fields lose newlines and errors don't say which row failed.
```

In Codex, type `$swarm` instead of `/swarm`.

## What happens in a run

1. The lead opens one issue per outcome you can check, and gives each worker its own files to edit.
2. Workers pick up issues and post to a shared chat when they need an answer from a teammate.
3. Claude Code workers have no shell. When one needs to run a command, it asks. You or the lead allow it once, always allow it, or say no.
4. A finished issue goes to a reviewer with a frozen patch. The reviewer approves it or returns it with a specific problem. Nobody can approve their own work.
5. The lead tests the combined result before applying it to your checkout. Until then, edits stay in the worktrees.

Idle workers exit and use no tokens. A mention wakes a worker, and every run has a fixed number of automatic wakes. When they run out, idle workers stay idle until you act.

## Review independently, then compare

Give the same read-only assignment to multiple reviewers with `swarm "$R" add panel "Check the importer for data loss" --n 3`. Each reviewer writes a first report before seeing peer findings. Once the group finishes, reviewers get the original reports and can challenge claims on the board. The lead can compare the original and final reports in the run's `logs` folder.

**Budget one automatic wake per reviewer for verification.** Three reviewers can take six turns across both phases. With zero wakes the first reports stand until you resume reviewers individually. Use `--workflow open` for chat from the start. Writers, single workers, on-call reviewers, races and different assignments via `--tasks` already use open chat.

## Use the CLI directly

The skill drives a normal command line tool. Clone the repository and link the tool. `~/.local/bin` must be on your `PATH`.

```sh
git clone https://github.com/Kylejeong2/swarm.git
mkdir -p ~/.local/bin
ln -s "$PWD/swarm/skills/swarm/scripts/swarm.py" ~/.local/bin/swarm
```

Then go to the root of the project you want to change. It must be a Git repository with a commit. Workers start from the last commit, so they do not see uncommitted edits. `R` is the run folder. It must not exist yet and must be outside the project. Adjust the paths and briefs to your project:

```sh
R=~/.local/state/swarm/csv
swarm "$R" create "Fix the CSV importer" --provider claude --wakes 6
swarm "$R" add parser "Keep newlines in quoted fields. Add tests." --owns src/csv.py tests/test_csv.py
swarm "$R" add reviewer "Review issues when asked." --mode inherit --on-call
swarm "$R" issue open "Quoted fields keep newlines" @parser
swarm "$R" detach
swarm "$R" dashboard
```

`--on-call` holds the reviewer back until someone mentions it, such as in a review request. `--mode inherit` lets it read your project folder directly. If you commit there during the run, the reviewer is told that the files are newer than its patches. `detach` starts the team in the background. `dashboard` prints a private local link and runs until you press Ctrl-C, which does not stop the team.

You can answer requests in the dashboard. To use the commands below, open a second terminal in the project and set `R` again. When you are done, run `swarm "$R" shutdown`. The worker's edits stay in `$R/parser` until you take them.

| To | Run |
|---|---|
| See the team, issues and recent chat | `swarm "$R" status` |
| Answer a command request | `swarm "$R" allow c1` or `swarm "$R" deny c1 "reason"` |
| Share an update without waking anyone | `swarm "$R" tell parser "The fixture is ready"` |
| Ask for an answer | `swarm "$R" ask parser "Does CRLF pass?"` |
| See who owes an answer | `swarm "$R" pending` |
| Acknowledge a question addressed to you, then answer it | `swarm "$R" ack m12`, then `swarm "$R" reply m12 "Yes, ship it"` |
| Say something to a worker | `swarm "$R" post lead "@parser check CRLF too"` |
| Pause everyone, then continue | `swarm "$R" pause all`, `swarm "$R" resume all` |
| Take a reviewed patch, from the project root | `git apply "$R/patches/issue-1-r1.full.patch"` |

`r1` is the first review request for that issue. The number goes up each time the worker asks again. A `.full.patch` holds all of that worker's changes up to that request, including work on other issues. So wait until all of a worker's issues are approved, then apply only its newest `.full.patch`, once. A second one repeats the first, and `git apply` fails.

[Operator controls](skills/swarm/references/controls.md) covers groups, races, team leads, budgets and recovery. [Connecting agents](skills/swarm/references/providers.md) covers the MCP server and custom providers.

## Improve a score with a relay

Use a relay when a command can measure the result, such as run time, bundle size or eval pass rate. When a worker finishes, gets stuck or runs out of time, everything it wrote is deleted except the best scored version of your files. The next worker starts from that version and sees no notes, chat or report from earlier workers.

```sh
R=~/.local/state/swarm/faster-parser
swarm "$R" relay "Make parsing faster" --keep src/parser.py \
  --score "python3 bench.py" --min --legs 8 --seconds 3600 \
  --budget-usd 40 --provider claude
git apply "$R/best.patch"
```

A separate model call checks whether a worker is stuck, and later workers get a target score. `--parallel 4` runs four workers that share only the best files. Budgets need Claude Code.

Workers can change only the `--keep` files. Your project stays as it is until you apply the patch. The last line your score command prints must be a number. The command runs without asking you, with the workers' code, as your user. [Relays](skills/swarm/references/relay.md) covers scoring, limits and when not to use one.

## Before you trust it

**Workers are not sandboxed by Swarm.** Worktrees keep edits apart. They do not contain a hostile process. An allowed command runs as you and can read your files. Codex and Antigravity workers have their own sandboxed shells, so commands they run there do not come to you for approval.

**A team uses more tokens than one agent.** It pays off when the work splits into parts with separate files. For one tangled change, use one agent. The repository includes [an eval](evals/README.md) that compares a solo reviewer with a team, so you can check on your own setup.

**Logs are plain text.** Prompts, messages and output stay in the run folder until you delete it. Keep secrets out of briefs.

It is early software. Real runs so far have used Claude Code workers on macOS, with teams of up to seven. Codex and Antigravity have only been tested with stand-ins.

## How it is built

One dispatcher process owns each run. Workers never write shared state. They drop a request file, and the dispatcher applies it, which is why only one of two workers can claim an issue. Everything lives in a folder you can read with `cat`. The code is in `skills/swarm/scripts`.

| File | Job |
|---|---|
| `swarm.py` | Command line tool |
| `phases.py` | Opens verification and shares the original reports |
| `runtime.py` | Starts workers, applies requests, wakes and recovers members |
| `team.py` | State, messages, roles and file ownership |
| `issues.py` | Issue rules and review patches |
| `commands.py` | Command approval and execution |
| `relay.py` | Relays and scoring |
| `agents.py` | Follows relay workers and their cost |
| `compute.py` | Optional hooks for remote compute |
| `dashboard.py`, `dashboard.html` | The local web page |
| `bridge.py` | MCP server |

[Design notes](skills/swarm/references/design.md) lists the projects it learned from, including Applied Compute's AC2 Swarms and Google's Antigravity.

## Contribute

Bug reports with a failing test are the most useful thing you can send. See [CONTRIBUTING.md](CONTRIBUTING.md).

[MIT](LICENSE)
