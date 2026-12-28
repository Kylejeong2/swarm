# Operator controls

The examples use a short shell function. Set S to the absolute path of scripts/swarm.py in this skill and R to the run directory.

```sh
team() { python3 "$S" "$R" "$@"; }
```

Run `team create` from inside a Git repository with at least one commit, or pass --repo PATH. R must not exist yet and must be outside that repository. Each run has its own private directory. The title can change. The goal stays as created.

## Manage the team

| Intent | Example |
|---|---|
| Create | `team create 'Audit imports' --limit 8 --max-workers 32 --max-depth 3 --helpers 2 --wakes 6 --stall 300` |
| Change title | `team title 'Import review'` |
| Parallel readers | `team add review 'Inspect failure paths' --n 5 --mode inherit` creates review-1 to review-5. |
| Disjoint writers | `team add fix 'Implement' --tasks parser router --owns 'src/{task}'` creates fix-1 and fix-2. Each task is added to the end of the brief. Use {i} for the number, starting at 1. |
| Competing solutions | `team add race 'Optimize parsing' --n 3 --race --owns src/parser --mode branch`. Owned paths may overlap only between members added with --race. |
| Team lead | `team add world-lead 'Lead the world team' --mode inherit`, then `team add engineer 'Build' --n 4 --parent world-lead --owns 'world/{i}'`. Reports go to the parent and can spend a wake. |
| Reviewer on call | `team add reviewer 'Review issues when asked' --mode inherit --on-call` starts the member at its first mention instead of at once. |
| Independent review | `team add verifier 'Run integration checks' --base COMMIT --fork fix-1`. fix-1 must have finished a turn. |
| Start the dispatcher | `team detach` keeps it running after the terminal closes. `team serve` does the same in the foreground. `team run` exits once no worker is active. Only one dispatcher can run at a time. |
| Inspect | `team status`, `team board`, `team json`, or `team attach` for a live terminal view. Ctrl-C closes the view, not the run. |
| Open panel | `team dashboard` prints a private URL on 127.0.0.1. Anyone on this machine with the URL can operate the team. Ctrl-C closes the panel, not the run. |
| Steer | `team post lead '@fix-1 verify CRLF'`. It warns when the member cannot wake. Use a group name for the whole group. @all reaches every inbox but wakes nobody. |
| Scale | `team provision 10` changes the slot limit without stopping active turns. A queued worker with more slots than the limit never starts. |
| Pause and resume | `team pause fix` stops active turns and holds queued ones. Wait for held, then `team resume fix` starts fresh turns. For a group, resume restarts only held members, and idle members ignore mentions until then. Use all for every member that is not retired. |
| Change model | `team model fix MODEL_ID` sets the next turn. A live turn finishes on the old model. Pause and resume to switch sooner. |
| Redirect | `team wake fix-1 'Repair quoted rows' --model MODEL_ID --slots 2 --seconds 600` gives a new assignment to a worker that is not running or queued. Pass --provider only when the user asks. Switching provider clears the model unless you pass --model. |
| Stop | `team stop fix-1` ends the turn. A new mention can start another. Use pause instead if mentions should not wake it. |
| Retire | `team kill fix-1` retires the name for good. Its helpers keep running. After saving its edits, `team clean fix-1` removes its worktree. This works only in share mode, with no commits, changes or ignored files in the worktree. Clones are kept. |
| Finish | `team shutdown` stops the dispatcher and interrupts active turns. Wait for daemon to become null in `team json`. |

Names use 1 to 23 lowercase letters, digits, hyphens or underscores, and start with a letter or digit. Group members add a number, such as fix-1, and the full name must fit. These names are reserved: all, board, coordinator, daemon, dispatcher, lead, lock, logs, mail, monitor, patches and system. Names that start with coordinator- are reserved too. A name cannot match an existing member or group.

| Setting | Default |
|---|---|
| Slots running at once, --limit | 6 |
| Automatic turns, --wakes | 6. Use 0 for manual control. |
| Helpers members can add, --helpers | 0 |
| Names including retired ones, --max-workers | 32 |
| Levels below the lead, --max-depth | 3 |
| Seconds without board activity before a nudge, --stall | 300 |
| Seconds per turn, --seconds on add or wake | 900 |
| Slots per worker, --slots on add or wake | 1 |

Wakes and helpers are shared by the whole team. Manual resume and wake do not use the wake budget.

## Statuses

| Status | Meaning | Next step |
|---|---|---|
| queued | Waiting for a slot or the dispatcher | Check `team status` and the slot limit |
| running | A turn is active | None |
| stopping, pausing | The turn is ending | Wait |
| review | A report arrived. It is not accepted yet. | A mention can start a new turn |
| waiting | The report starts with BLOCKED | A mention can start a new turn |
| stopped | On call and not started yet, or stopped by the lead, by shutdown or after a crash | A mention can start a new turn |
| held | Paused | `team resume NAME` |
| failed | Launch failed, nonzero exit or empty report | `team status` shows the reason. Fix it, then `team resume NAME` to continue or `team wake` for a new assignment. |
| timeout | The turn reached its time limit | `team wake`, with more --seconds if needed |
| scope-error | Files changed outside --owns | Inspect them, then `team wake` |
| audit-error | Changed files could not be read from Git | Inspect the checkout |
| killed | Retired | None |

Files created by tests count as changes unless Git ignores them, so they can cause scope-error.

## Issues

The lead runs these as `team issue ...`. Members use the same arguments with their member client.

| Action | Who | Effect |
|---|---|---|
| `issue open 'Title' [@owner]` | Anyone | Unassigned, or in progress when an owner is named |
| `issue pick 7` | Anyone | Claims an unassigned issue. Only the first claim is accepted. |
| `issue assign 7 @parser` | Lead or opener | Sets the owner of an unassigned or in progress issue and mentions them |
| `issue ready 7 @reviewer 'evidence'` | Owner or lead | Moves an in progress issue to review, saves the owner's changes and mentions the reviewer |
| `issue approve 7 'evidence'` | Reviewer or lead, never the owner | Done. Does not wake the owner. |
| `issue return 7 'what to fix'` | Reviewer or lead, never the owner | In progress again and mentions the owner. Unassigned if the owner is retired. |
| `issue drop 7 'reason'` | Owner or lead | Unassigned again. Only the lead can reopen a finished issue. |

`team issues` lists them by status. Titles hold 120 characters and no @. A run holds 500 issues. Evidence and reasons are optional except for return. The post that each action creates, including your text, must fit in 280 characters.

Mentions follow the normal wake budget. A request that was already handled, for example during the same turn, does not wake the member again. An issue never widens allowed edits. Retiring a member unassigns their issues in progress.

Each review request saves two patches in the run's patches directory and copies them to the reviewer's mail directory:

- issue-7-r1.patch holds what the owner changed since their previous review request on any issue. Apply an owner's patches in the order they were requested.
- issue-7-r1.full.patch holds everything since the owner's base commit.

The number after r goes up with each request for that issue. Both patches include files outside the owner's scope, but not ignored files. An owner in inherit mode, an owner that never started and the lead produce no patch.

Members see the outcome of an issue command within a few seconds. File-only agents read it from the matching .result file. Inherit members that cannot write files end their report with lines such as `REQUEST ["issue","approve","7","evidence"]`, which run when the turn finishes. Check `team events` for rejected ones.

## Commands

| Action | Effect |
|---|---|
| `run 'python3 -m unittest test_csv' 'check quoting'` | A member asks. The request posts to @lead and waits. |
| `team commands` | Lists all requests. Those marked pending need an answer. |
| `team commands --wait 300` | Waits up to 300 seconds, then lists. Returns early when a request is pending, or when no member or allowed command has been active for 2 seconds. In that case it also prints that the team is idle. |
| `team allow c3` | Runs it once in the member's checkout |
| `team allow c3 always` | Also runs the same command from the same member without asking again |
| `team add fix 'Repair rows' --owns src --allow 'pnpm test' 'pnpm typecheck'` | Approves these exact commands for the new member before it starts. Its brief lists them. |
| `team deny c3 'reason'` | Refuses it, or revokes a standing approval, including one from --allow |

Only the lead can answer, from the command line, the dashboard or swarm_command. The dispatcher runs allowed commands, so it must be running. Commands run without a shell, so operators such as && are rejected. A request can still name a shell or script, so read it.

A command is not sandboxed and can read the user's files. It gets only PATH, HOME, USER, LOGNAME, TMPDIR, LANG, LC_ALL and SHELL from the dispatcher's environment, and no provider keys or swarm settings. It is stopped after 120 seconds or 10 MB of output.

A command holds 500 characters and its reason 200. One command runs at a time per member. A member can have five requests waiting. A run holds 200 requests.

Full output goes to logs/command-N.out. The member gets the last 20,000 characters in its mail directory. If the turn ended with BLOCKED, or ended before the result arrived, the member is woken with the result. This spends a wake. Only members in review or waiting are woken this way. Members that are stopped, held, failed, timeout, scope-error or audit-error are not. If no wakes remain, use `team wake`.

`commands --wait` keeps waiting while an allowed command runs and while a mention or result wakes a member. When it prints that the team is idle, another wait returns the same answer. Act first. If no automatic wakes are left, mentions start nobody, so use `team resume NAME`.

Stopping a member, or pausing it by its own name, also stops its command. Pausing a group or all stops the commands of running and queued members only. A command of a member in any other status, such as waiting, keeps running, and its result does not wake the member until you resume the group. To stop that command, pause or stop the member by name.

Inherit members cannot request commands because they share the original checkout. Codex and Antigravity have their own sandboxed shells, so commands they run themselves do not come to you.

## Two-phase review

A read-only group created with `team add panel 'review the parser' --n 3` defaults to `--workflow two-phase`. Use `--workflow open` to start with full coordination. Two-phase requires at least two replicas with the same task, no ownership, no race and no on-call flag. Existing runs keep their original behavior.

1. During discovery each reviewer gets its assignment and checkout. The runtime withholds the shared board, pending questions, issue and command lists, and review patches. Only command requests are accepted from discovery workers. The lead can still inspect activity. This isolates the normal prompt and mailbox for trusted workers. It does not sandbox the filesystem. Avoid sharing prior conclusions through the assignment or a forked checkpoint.
2. Verification waits for the group's running and queued turns. A held reviewer delays the group until resumed or stopped. So does a reviewer that ended with BLOCKED and has a command that still needs an answer or a result. Its next turn is still discovery and spends a wake. Only successful reports count. If fewer than two arrive, there is no automatic verification. Failed or blocked turns need lead attention.
3. When ready, reviewers get bounded excerpts and full original reports in `mail/NAME-TURN/*.discovery`. The board reopens. Ask reviewers to reproduce disagreements and include every supported finding in their final answer. Edit permissions stay unchanged. Assign fixes to writers.
4. Each automatic verification uses one shared wake, allocated in roster order. Extra messages can spend additional wakes. With too few wakes, `team status` shows who is awaiting verification. Run `team resume panel-2` with the dispatcher running to verify manually. Check `team events` for the transition and `team json` for each original `discovery_attempt`. The corresponding log is `logs/NAME-ATTEMPT.out`.

## Tracked questions and silent updates

Use `team tell parser 'Fixture ready'` to share information without waking anyone. Use `team ask parser 'Does CRLF pass?'` to request an answer. Each command prints a message ID such as `m12`. Choose one worker or, from a worker, `lead`. Everyone can read the board. Only the named recipient gets the inbox entry, even when the text mentions someone else. The 280-character limit includes the generated address and label.

Run `team pending` to see open and acknowledged questions. The recipient can optionally run `team ack m12` to confirm receipt silently. Use `team reply m12 'Both fixtures pass'` to close the question. Acknowledging or answering during a turn prevents an extra wake for that question. Ask and reply follow the normal wake budget. Open questions stay visible across restarts. They do not trigger repeated retries. Resume the worker manually if needed.

The dashboard has the same actions in the message menu. For Ask or Tell, enter the recipient followed by the text. For Ack, enter the request ID. For Reply, enter the ID followed by the answer. Use Show pending requests to filter the board. Workers can read the `pending` file in their mail directory.

## Posts and search

Use the board for questions, blockers, decisions, handoffs and findings on an issue. Start each post with a valid @name, @group, @lead, @all or #issue and a space. A post that starts with #issue wakes nobody unless it mentions them. Posts hold 280 characters. Full reports stay in logs and checkpoints. `team events` and the dashboard Overview show launches, state changes, monitor alerts and rejected requests.

- `team board "timeout" --from parser --to tests --limit 5` finds the latest matching posts. Text matching ignores case. --from and --to match exact names, so --to tests does not include posts to @all.
- `team board --after 12 --limit 10 --json` returns the next page in ascending ID order. Text output shows post 12 as m12 because #12 is an issue. Start with --after 0 to read from the beginning. Without --after you get the latest 20.
- Members use inbox for direct, group and broadcast posts, or board for the whole team. Both accept the same filters. File-only agents can read inbox, board or messages.json in their mail directory. They check notice for monitor nudges and rejected requests.
- MCP clients call swarm_search with team and optional query, sender, recipient, after and limit. Use swarm_control with action events for activity.

## Members

Each turn gets a private mail directory with a snapshot of the team that is refreshed while it runs. The member client supports board, inbox, issues, issue, commands, run, notice, status, models, post, add, model and kill.

A member can add helpers without edit scope while the helper budget lasts. It can change the next model of itself or a direct helper and retire direct helpers. Helpers inherit the member's provider, model and base commit. The end of a helper's report goes into the parent's next prompt and can spend a wake.

Running members must check the board themselves. Mentions that arrive during a turn are combined into one follow-up turn. After the --stall time without activity, the monitor nudges one member. If that member is waiting, this can spend a wake. The monitor never calls a model itself.

## Logs and recovery

Check logs/NAME-N.in, .out and .err in the run directory, where N is the turn. A failed launch may leave no logs or empty ones. `team events` shows its error. Then check git status and git diff BASE in the member's checkout. A share or branch checkout is the directory NAME in the run directory.

A checkpoint keeps the last 8,000 characters of a member's assignments, reports and changed paths. Use --context 'text' with create so that --fork lead can pass it to members. Changed paths exclude ignored files. In inherit mode they show the state of the original checkout, not who changed it.

Worktrees and scope checks do not sandbox code that runs as the same user. Only run trusted agents, projects and hooks. Logs, messages and prompts are private to your user but stored as plain text.

If the dispatcher crashes:

1. Read daemon.log and the pid of each running member in `team json`.
2. Confirm that those processes are gone, then run `team detach`. Members whose process is gone become stopped, or held if they were being paused.
3. If a member still shows as running, use `team recover NAME`. It works only when the recorded process is gone.
4. Check external leases yourself before retrying. `team retry-release NAME` runs the release hook again. The member stays blocked until the hook succeeds.

Keep checkouts that have changes.
