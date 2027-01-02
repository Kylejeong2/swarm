# Relays

A relay improves one number. Workers change the same files, one at a time or a few in parallel. Each starts from the best version so far, without the notes, chat, reports or scripts of other workers.

```sh
python3 "$S" "$R" relay "Make parsing faster" --keep src/parser.py --score "python3 bench.py" --min --legs 4 --seconds 900
```

Run it from inside a Git repository. R must not exist yet and must be outside the repository. The command stays in the foreground until the relay ends.

| Option | Meaning |
|---|---|
| --keep | Files workers improve. Each must be committed and unchanged since HEAD. Directories and new files are not supported. |
| --score | Command that measures the result |
| --min or --max | Whether lower or higher scores are better |
| --parallel | Workers that run at once. Default 1. |
| --legs | Workers in total. Default 4 for each parallel one. |
| --budget-usd | Cost limit for the whole relay. Claude Code only. No limit by default. |
| --check-seconds | Time between stuck checks. Default 300. Use 0 to turn them off. |
| --no-targets | Do not give workers a target score |
| --seconds | Time limit per worker, including its scoring. Default 900. |
| --score-seconds | Time limit per scoring. Default 120. |
| --repo, --provider, --model | As with create |

## When to use one

Use a relay when a command gives a trustworthy score, small improvements show up in it, and a new worker can start quickly. Use a team or one agent for features, for work without a score and when setup is slow or costly.

## Scoring

The score command runs without a shell in a new copy of the HEAD commit with only the --keep files added. Changes a worker makes to the scorer, tests or any other file have no effect. The copy has no .git directory, uncommitted files or installed dependencies.

- The last line of standard output must be the score, as a plain number. Earlier lines and standard error are shown to the worker.
- A nonzero exit, a time limit or a missing number means no score. Make the command fail when the result is wrong, not only slow.
- For noisy measurements such as run time, repeat them and print the median. Otherwise a lucky run becomes the best score.

The current commit is scored first. If that fails, no worker starts.

The command runs worker code as the user, without a sandbox and without asking each time. The clean copy stops accidental and simple cheating. It does not stop hostile code, which could print a false score or change files outside the copy. Read the patch before you trust the number.

## Stuck checks

With Claude Code and Codex, the relay follows what a worker does. Every --check-seconds it shows recent steps and scores to the same model in a separate call without tools, and asks whether the worker is stuck. The worker is replaced only when the answer is at least 80% certain that it has built real work and now only tunes it. Any other answer, or none, lets it continue. A worker with fewer than 8 steps is not checked. After workers that gained nothing, the next ones get up to five times longer before their first check.

A Claude Code worker that ends its turn early is checked too, and told to go on in the same session if it is not stuck. It ends when a turn uses no tools or 90% of its time is gone. So expect Claude Code workers to use most of --seconds. With checks off, the first finished turn ends the worker.

With checks on, give workers more time than the default, such as --seconds 3600, and set a budget. Antigravity and custom providers are not checked.

## Target scores

Once a worker has finished, later ones get a number to aim for. The same model chooses it from the goal and earlier best scores and gives no advice. If it gives no usable number, the target is 2%, 5% or 10% past the best score. Parallel workers get different step sizes. After workers that gained nothing, the steps get smaller.

## Parallel workers

Parallel workers do not see each other's work or scores. A new best from any of them becomes the start for workers that launch later. Running workers keep their own files.

Scoring runs one at a time, and waiting for it uses a worker's time. Other workers may still keep the machine busy, so use --parallel 1 when the score is a run time.

## Cost

Claude Code reports its cost when a worker ends, including workers that were stopped. It is an estimate at API prices, also on a subscription. Custom providers can report cost in the file named by SWARM_USAGE. Codex and Antigravity do not report any.

--budget-usd is split between the workers that can run at once. Claude Code stops a worker that reaches its share, and a tenth of each share is kept for target and stuck checks. A worker can pass its share by about one model call. What it leaves unspent goes to later workers. If a worker ends without reporting a cost, its whole share counts as spent. The relay ends when too little is left for another worker.

## Results

- best.patch holds the best version as a patch against HEAD. It exists only after an improvement. Apply it from the project root with `git apply`.
- best holds the same files in full.
- `python3 "$S" "$R" status` shows each worker's start and end score, target and cost, and why a stuck one was replaced. `json` prints every score. No other actions work on a relay.
- logs has leg-N.in, .out and .err for each worker, with JSON lines in .out for Claude Code and Codex, and score-N.out and .err for each scoring. Workers are not told about them or about each other's checkouts, but one that can read outside its own checkout could open them.

A worker's files are scored once more when it ends, also after a time limit. The rest of its checkout is deleted.

Ctrl-C or SIGTERM stops all workers and keeps the best result. Two failed workers in a row end the relay. To continue later, apply and commit the patch, then start a new relay with a new R.

--legs times --seconds limits total worker time, except for target choice and the final scoring of each worker. Providers with a compute hook are not supported.
