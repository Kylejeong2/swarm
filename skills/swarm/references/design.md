# Design sources

Each entry names a source, what it describes and what Swarm does with it.

- [Google Antigravity Swarm](https://antigravity.google/docs/swarm/) uses shared posts, named roles, verification and waking on mentions. Swarm keeps one board per team. Idle workers exit here, so each new turn rebuilds its context from the brief, checkpoint, checkout and recent messages. Automatic turns have a fixed budget.
- [Applied Compute AC2 Swarms](https://x.com/appliedcompute/status/2135446526218367357) is a launch video that shows team leads, a shared issue board and a chat where pickups, review requests and approvals link to issues. Only the video was available, so the issue rules here are our own. Issue changes write the chat posts, one dispatcher accepts claims from members and reviewers receive a saved patch because each writer has a private checkout.
- [Cursor's experiments with long-running agents](https://cursor.com/blog/scaling-agents) describe stalled work and gaps in ownership when no agent leads. Swarm has one lead who owns integration, and members own separate paths. Locks are held only for short coordination steps.
- [Anthropic's research system](https://www.anthropic.com/research/multi-agent-research-system) stresses detailed briefs, parallel independent exploration and higher token costs. Add workers for independent questions, ask for short evidence and keep the raw output for review.
- [Claude Code teams](https://code.claude.com/docs/en/agent-teams) show how to steer teammates and report idle status. Swarm treats a finished process as a report to review, not as accepted work. A reviewer needs the actual changes and a check they can repeat.
- [Codex noninteractive mode](https://developers.openai.com/codex/noninteractive/) and [Claude headless mode](https://code.claude.com/docs/en/headless) support scripted runs. Swarm sets provider flags only when it starts the process. Sign-in, sandbox rules, hooks and billing stay with each provider.
