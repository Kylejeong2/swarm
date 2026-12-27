# Connecting agents

Any agent with a shell on the same macOS or Linux machine can run scripts/swarm.py from this skill. It needs Git and Python 3.10+. Check `python3 --version` first, because the system Python on macOS can be older.

To install the short `swarm` command, set S to the absolute path of scripts/swarm.py and link it:

```sh
S="/absolute/path/to/this/skill/scripts/swarm.py"
chmod +x "$S"
mkdir -p "$HOME/.local/bin"
ln -s "$S" "$HOME/.local/bin/swarm"
swarm models
```

~/.local/bin must be on PATH.

## Default provider

A new team uses the provider of the agent that creates it. The first match wins:

1. --provider on the command line, or provider in swarm_create
2. SWARM_PROVIDER in the environment
3. The MCP client name, for Codex, Claude Code and Antigravity
4. Session variables that these agents set in their shells

If the session variables are missing or point to more than one agent, create fails and asks for a choice. There is no fallback. If an agent does not pass on its session variables, set SWARM_PROVIDER in its environment, for example SWARM_PROVIDER=agy for Antigravity.

The team saves its provider. Workers inherit it, helpers inherit their parent's provider and resumed workers keep theirs. Use a per-worker --provider only when the user asks for it. Switching provider clears the model unless you pass a new one.

## MCP clients

Use a trusted local stdio client. Install uv, which provides the MCP Python SDK. The first start downloads the SDK and needs network access. Set the command to the absolute path of swarm and pass arguments as separate strings. Example client configuration:

```json
{
  "mcpServers": {
    "swarm": {
      "command": "/absolute/path/to/swarm",
      "args": ["mcp", "--workspace", "/absolute/path/to/project"]
    }
  }
}
```

The server is tied to one Git project at startup. Omit --workspace only when the client starts in that project. Python, Git, uv and the providers must be on the client's PATH.

A team name follows the same rules as a member name and becomes a directory under ~/.local/state/swarm. Set SWARM_HOME for the server to use another directory. The command line tool ignores SWARM_HOME and takes the run path instead. The path returned by swarm_create works there.

The tools are swarm_models, swarm_create, swarm_add, swarm_issue, swarm_command, swarm_post, swarm_message, swarm_search and swarm_control. Add members, then call swarm_control with action detach to start. Use action json or board for updates and shutdown when finished. For replicated read-only reviews, swarm_add defaults to two-phase discovery and verification. Set workflow to open for immediate communication. Use swarm_message with tell or ask and a member name, or ack or reply and the request ID. Use swarm_control with action pending for unanswered questions. The dashboard and the waiting form of commands need the command line tool.

Configure MCP only for trusted coordinators. Members use the separate member client.

## Providers

The built-in codex, claude and agy providers run local CLIs. Install and sign in to each before use. `swarm models` shows whether the program is on PATH and which model IDs you configured. It does not check your account or list the provider's models.

| Provider | How it runs |
|---|---|
| codex | `codex exec --ephemeral`, with a workspace-write sandbox, or read-only in inherit mode |
| claude | `claude -p` with file tools only. Edits are accepted automatically. Inherit mode has read tools only. |
| agy | `agy --sandbox --print`, in plan mode for inherit |

Swarm does not pass flags that bypass permissions. Your own hooks and CLI settings may still apply, so check them. Claude workers have no shell and ask the lead to run commands. See Commands in [operator controls](controls.md).

## Custom providers

To use another CLI, a local model server or remote compute, write an adapter. Pass its absolute path to --provider, or name it in ~/.config/swarm/providers.json. MCP accepts only built-in and named providers. Example:

```json
{
  "local": {"executable": "/absolute/path/to/adapter", "models": ["my-model"]},
  "remote": {"executable": "/absolute/path/to/runner", "provisioner": "/absolute/path/to/lease-manager"},
  "codex": {"models": ["my-codex-model"]}
}
```

Provider names follow the same rules as member names. The models list only appears in `swarm models` and does not restrict choices. Built-in providers accept models and provisioner here, but always run their own program.

The adapter must be executable. It starts in the worker's checkout with a UTF-8 brief on stdin. Write the final report to stdout and diagnostics to stderr. A nonzero exit code or an empty report counts as failure. Start the report with BLOCKED if the work cannot continue.

The adapter inherits the full environment of the dispatcher, plus:

| Variable | Value |
|---|---|
| SWARM_RUN | Run directory |
| SWARM_NAME, SWARM_PARENT | This member and who gets its report |
| SWARM_ATTEMPT | Turn number, starting at 1 |
| SWARM_MODEL | Model ID, empty if none was chosen |
| SWARM_SLOTS | Reserved slots |
| SWARM_TIMEOUT | Turn limit in seconds |
| SWARM_MAIL | Mail directory for this turn |
| SWARM_USAGE | File for the optional cost of this turn |
| SWARM_LEASE | Lease file path for this turn. See Compute. |

Example for a CLI that accepts a prompt on stdin:

```sh
#!/bin/sh
exec my-agent run ${SWARM_MODEL:+--model "$SWARM_MODEL"} -
```

Inside the adapter, `swarm post '@lead Need the integration commit'` sends a post. Without the short command, write a JSON argument array such as `["post","@lead Need the integration commit"]` to a new file in the SWARM_MAIL directory, then rename it to a unique name ending in .request. The outcome appears beside it with the extension .result.

To report cost, write JSON such as `{"usd":0.025}` to the SWARM_USAGE file. The dashboard shows the total and how many turns reported a cost. It does not estimate missing costs.

## Compute

Slots are scheduling weights, not CPU or spending limits. A worker with --slots 3 uses three of the team's slots while it runs.

A provisioner is an optional executable that manages external compute. Set it in providers.json. It is called with one argument:

- acquire before each turn starts
- release after the turn ends for any reason, or after acquire fails

Each call must finish within 20 seconds. It gets the same environment as the adapter. SWARM_LEASE is a path that is unique to the turn. Swarm does not create the file. Use it to pass lease details from the provisioner to the adapter. Release may run more than once, so make it safe to repeat. Set an expiry and hard billing limits with the compute provider too.

If release fails, the member gets lease_error in `json` and cannot start again. Check the compute provider, then use retry-release as described in [operator controls](controls.md). Swarm does not set up cloud credentials or choose accounts.

The adapter handles remote file sync, network policy, credentials and fetching results. Export only approved files and board data. Keep credentials out of prompts, logs and lease files. Do not change a member's provider while it holds a lease.
