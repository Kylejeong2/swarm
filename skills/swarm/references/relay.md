# Relays

A relay improves one number. Workers run one at a time on the same files. Each starts from the best version so far, without the notes, chat, reports or scripts of earlier workers.

```sh
python3 "$S" "$R" relay "Make parsing faster" --keep src/parser.py --score "python3 bench.py" --min --legs 4 --seconds 900
```

Run it from inside a Git repository. R must not exist yet and must be outside the repository. The command stays in the foreground until the relay ends.

| Option | Meaning |
|---|---|
| --keep | Files workers improve. Each must be committed and unchanged since HEAD. Directories and new files are not supported. |
| --score | Command that measures the result |
| --min or --max | Whether lower or higher scores are better |
| --legs | Workers to run, one after another. Default 4. |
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

## Results

- best.patch holds the best version as a patch against HEAD. It exists only after an improvement. Apply it from the project root with `git apply`.
- best holds the same files in full.
- `python3 "$S" "$R" status` shows each worker's start and end score. `json` prints every score. No other actions work on a relay.
- logs has leg-N.in, .out and .err for each worker and score-N.out and .err for each scoring. Later workers are not told about them, but a worker that can read outside its checkout could open them.

A worker's files are scored once more when it ends, also after a time limit. The rest of its checkout is deleted.

Ctrl-C or SIGTERM stops the worker and keeps the best result. Two failed workers in a row end the relay. To continue later, apply and commit the patch, then start a new relay with a new R.

Relays do not track cost. --legs times --seconds limits worker time, except for the final scoring of each worker. Providers with a compute hook are not supported.
