import asyncio
import json
import os
import subprocess
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import Implementation


async def test():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        repo = root / "project"
        await asyncio.to_thread(subprocess.run, ["git", "init", "-q", repo], check=True)
        await asyncio.to_thread(
            subprocess.run,
            [
                "git",
                "-C",
                repo,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=t@example.com",
                "commit",
                "--allow-empty",
                "-qm",
                "start",
            ],
            check=True,
        )
        script = Path(__file__).resolve().parents[1] / "skills/swarm/scripts/swarm.py"
        config = root / ".config/swarm"
        config.mkdir(parents=True)
        adapter = root / "adapter"
        adapter.write_text("#!/bin/sh\necho PASS\n")
        adapter.chmod(0o700)
        (config / "providers.json").write_text(
            json.dumps({"fixture": {"executable": str(adapter)}})
        )
        env = dict(os.environ)
        env.pop("SWARM_MAIL", None)
        env.pop("SWARM_PROVIDER", None)
        params = StdioServerParameters(
            command=str(script),
            args=["mcp", "--workspace", str(repo)],
            env={
                **env,
                "HOME": str(root),
                "UV_CACHE_DIR": str(Path.home() / ".cache/uv"),
                "SWARM_HOME": str(root / "runs"),
            },
        )
        async with (
            stdio_client(params) as (reader, writer),
            ClientSession(
                reader,
                writer,
                client_info=Implementation(name="claude-code", version="1"),
            ) as session,
        ):
            await session.initialize()
            print([tool.name for tool in (await session.list_tools()).tools])

            async def call(operation, **kwargs):
                response = await session.call_tool(
                    "swarm_" + operation, {"team": "sample", **kwargs}
                )
                assert not response.isError, response.content
                return response.content[0].text

            await call(
                "create",
                goal="MCP trial",
                provider="fixture",
                stall=123,
                model="test-model",
            )
            auto = await session.call_tool(
                "swarm_create", {"team": "auto", "goal": "Detect MCP client"}
            )
            assert not auto.isError, auto.content
            assert (
                json.loads((root / "runs/auto/state.json").read_text())["provider"]
                == "claude"
            )
            conflict = await session.call_tool(
                "swarm_add",
                {
                    "team": "sample",
                    "name": "bad",
                    "task": "inspect",
                    "n": 1,
                    "tasks": ["one"],
                },
            )
            assert conflict.isError
            await call(
                "add",
                name="demo",
                task="Inspect the repo",
                n=6,
                workflow="two-phase",
                allow=["true"],
            )
            await call("post", message="@demo Inspection only")
            await call("issue", action="open", title="Check the parser")
            await call("issue", action="assign", issue=1, member="lead")
            await call("issue", action="ready", issue=1, member="demo-1", note="-x")
            assert "#1 In review @lead" in await call("issue", action="list")
            assert "Inspection only" in await call("control", action="board")
            results = json.loads(
                await call(
                    "search", sender="lead", recipient="demo", query="inspection"
                )
            )
            assert results[0]["id"] == 1
            await call(
                "message", action="ask", target="demo-1", message="Verify parsing"
            )
            assert "Verify parsing" in await call("control", action="pending")
            await call("control", action="pause", target="demo-1")
            await call(
                "control",
                action="wake",
                target="demo-1",
                value="test",
                model="",
                slots=2,
                seconds=60,
            )
            state = json.loads(await call("control", action="json"))
            assert ["demo-6", "true"] in state["allowed_commands"]
            first = state["workers"]["demo-1"]
            assert (
                first["model"],
                first["slots"],
                first["seconds"],
                state["stall"],
            ) == ("", 2, 60, 123)
            await call("control", action="provision", target="9")
            await call("control", action="detach")
            try:
                state = json.loads(await call("control", action="json"))
                assert state["limit"] == 9 and state["daemon"]
                for _ in range(50):
                    state = json.loads(await call("control", action="json"))
                    if len(state["workers"]) == 6 and all(
                        w["status"] == "review" and w.get("phase") == "verification"
                        for w in state["workers"].values()
                    ):
                        break
                    await asyncio.sleep(0.25)
                else:
                    raise AssertionError(state)
            finally:
                await call("control", action="shutdown")
                for _ in range(40):
                    if not json.loads(await call("control", action="json"))["daemon"]:
                        break
                    await asyncio.sleep(0.1)
                else:
                    raise AssertionError("Daemon did not stop")
            print("MCP round trip passed")


if __name__ == "__main__":
    asyncio.run(test())
