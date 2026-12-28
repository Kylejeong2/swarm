# Does coordination improve a review?

Compare a single reviewer, six independent reviewers, six with immediate chat, and six with independent discovery followed by verification. Use the same provider, pinned model, checkout, time limit and scope in all arms. Each reviewer sees the entire fixture. Compare the independent and immediate-chat teams to hold the turn count constant.

The default fixture contains 20 functions, with 10 known bugs and 10 correct controls. It covers boundary conditions, rounding, circular arithmetic, ordering and tiered pricing. To reproduce the original 12-function trial, pass `--classic` to both `prepare` and `score`. Use the same version for every arm. Scoring an older run without that flag counts four extra misses.

## Run one paired trial

First link the `swarm` command as shown in the [main README](../README.md#use-the-cli-directly). Start at the root of this repository. Set P to the provider you use (codex, claude or agy) and M to a model it can run. Preparation and scoring are offline. The four runs use up to 25 scheduled model turns when all finish normally. The two-phase arm alone uses 12. To repeat the earlier 13-turn comparison, remove `phased` from the loop. For each repeat, go back to the repository root and run the whole block again. It creates a new directory each time.

```sh
E="$PWD/evals/review.py"
D="$(mktemp -d)"
python3 "$E" prepare "$D/project"
cd "$D/project"
P=codex
M=your-model-id
for arm in solo independent team phased; do
  count=6
  wakes=0
  workflow=open
  instruction="Do not post messages or consult peers."
  if [ "$arm" = solo ]; then count=1; fi
  if [ "$arm" = team ]; then instruction="Use the board for concrete questions and handoffs. Check your inbox before finishing."; fi
  if [ "$arm" = independent ]; then workflow=two-phase; fi
  if [ "$arm" = phased ]; then
    workflow=two-phase
    wakes=6
    instruction="Review independently, then challenge peer claims during verification. Return the full supported list."
  fi
  swarm "$D/$arm" create "$(cat brief.txt)" --provider "$P" --model "$M" --limit 6 --helpers 0 --wakes "$wakes"
  swarm "$D/$arm" add reviewer "$instruction Follow brief.txt exactly. Limit project inspection to checks.py and brief.txt." --n "$count" --workflow "$workflow" --seconds 300
  time swarm "$D/$arm" run
  python3 "$E" score "$D/$arm"
done
```

Keep the evaluator and answer key outside the fixture. Reviewers are trusted to respect scope. Check the independent arm has zero messages. Reject contaminated trials and record any failures. The score uses the union of final reports, so duplicate claims never increase coverage. It detects function labels only. Blindly validate each witness against the specification before counting a finding. Never execute model-generated code to grade it.

For two-phase groups the scorer reports the initial findings under `discovery` and the latest reports at the top level. Check that `verification_turns` is six in the phased arm and zero in the independent arm. A partial verification mixes first and second reports. Exclude it from full comparisons. Compare hits and false alarms before and after verification. The second pass adds compute, so its effect includes both extra reasoning time and access to peer findings.

## Decide

Repeat three times, rotating the order. Compare median verified recall, precision, wall time and total worker seconds. Report missing cost as unknown. A parallel run can finish earlier while consuming more compute. Record failed turns and duplicate claims separately. Check which handoffs actually changed a verdict.

Prefer solo when it matches coverage with fewer false alarms or less compute. Prefer communication only if it helps the team find more verified bugs, reduce false alarms or reduce redundant work at comparable quality. This small fixture is a smoke test. Before changing team size defaults, repeat on real held-out regressions and a cross-file implementation task with hidden acceptance tests.
