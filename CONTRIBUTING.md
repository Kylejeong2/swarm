# Contributing

You need Git and Python 3.10 or later. The runtime has no other dependencies. Clone the repository and run the tests from its root:

```sh
python3 -m unittest discover -s tests -t .
```

The lint and MCP checks need [uv](https://docs.astral.sh/uv/). These are the versions CI uses:

```sh
uvx ruff@0.17.8 check .
uvx ruff@0.17.8 format --check .
uv run --no-project --with 'mcp>=1.12,<2' python tests/mcp_smoke.py
```

The tests use small scripts in place of real agents. They never call a model.

## Report a bug

Include your OS, Python version and agent CLI. Add the output of `swarm "$R" status` and `swarm "$R" events`, and the worker's `.err` file from `$R/logs`, where `R` is the run folder. These files can contain your prompts and code, so check them before you post.

Report a security problem [privately](https://github.com/Kylejeong2/swarm/security/advisories/new), not in a public issue.

## Send a change

- Fix one thing per pull request.
- Add a test that fails without your change.
- Use only the standard library in `skills/swarm/scripts`, and support Python 3.10. The one exception is `bridge.py`, which uses the MCP SDK.
- Update `SKILL.md` or the file in `references` when behaviour changes. Agents follow them literally.
- Write commit subjects as [Conventional Commits](https://www.conventionalcommits.org), such as `fix(runtime): keep reports after a failed launch`.
