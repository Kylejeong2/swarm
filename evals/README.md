# Does coordination improve a review?

Compare a single reviewer with six independent reviewers and six communicating reviewers. Use the same provider, pinned model, checkout, time limit and scope in all arms. Each reviewer sees the entire fixture. Comparing the two teams isolates the value of communication better than comparing a team with one worker alone.

The default fixture contains 20 functions, with 10 known bugs and 10 correct controls. It covers boundary conditions, rounding, circular arithmetic, ordering and tiered pricing. To reproduce the original 12-function trial, pass `--classic` to both `prepare` and `score`. Use the same version for every arm. Scoring an older run without that flag counts four extra misses.

## Run one paired trial

First link the `swarm` command as shown in the [main README](../README.md#use-the-cli-directly). Start at the root of this repository. Set P to the provider you use (codex, claude or agy) and M to a model it can run. Preparation and scoring are offline. The three run commands together spend 13 model turns. For each repeat, go back to the repository root and run the whole block again. It creates a new directory each time.

```sh
E="$PWD/evals/review.py"
D="$(mktemp -d)"
python3 "$E" prepare "$D/project"
cd "$D/project"
P=codex
M=your-model-id
for arm in solo independent team; do
  count=6
  instruction="Do not post messages or consult peers."
  if [ "$arm" = solo ]; then count=1; fi
  if [ "$arm" = team ]; then instruction="Use the board for concrete questions and handoffs. Check your inbox before finishing."; fi
  swarm "$D/$arm" create "$(cat brief.txt)" --provider "$P" --model "$M" --limit 6 --helpers 0 --wakes 0
  swarm "$D/$arm" add reviewer "$instruction Follow brief.txt exactly. Only inspect checks.py and brief.txt." --n "$count" --seconds 300
  time swarm "$D/$arm" run
  python3 "$E" score "$D/$arm"
done
```

Keep the evaluator and answer key outside the fixture. Reviewers are trusted to respect scope. Check the independent arm has zero messages. Reject contaminated trials and record any failures. The score uses the union of final reports, so duplicate claims never increase coverage. It detects function labels only. Blindly validate each witness against the specification before counting a finding. Never execute model-generated code to grade it.

## Decide

Repeat three times, rotating the order. Compare median verified recall, precision, wall time and total worker seconds. Report missing cost as unknown. A parallel run can finish earlier while consuming more compute. Record failed turns and duplicate claims separately. Check which handoffs actually changed a verdict.

Prefer solo when it matches coverage with fewer false alarms or less compute. Prefer communication only if it helps the team find more verified bugs, reduce false alarms or reduce redundant work at comparable quality. This small fixture is a smoke test. Before changing team size defaults, repeat on real held-out regressions and a cross-file implementation task with hidden acceptance tests.
