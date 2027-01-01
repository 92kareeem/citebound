"""The Docker image, over stdio and over HTTP.

Run by hand: ``python compat/check_docker.py [image]``. The stdio container has
no network, a read-only disk and no privileges, which the README says is enough.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys

from _common import ARGUMENTS, check
from mcp import Client, StdioServerParameters

IMAGE = sys.argv[1] if len(sys.argv) > 1 else "citebound-mcp"
LOCKED_DOWN = ["--network", "none", "--read-only", "--cap-drop", "ALL"]


async def call(name: str, server: StdioServerParameters | str) -> None:
    async with Client(server) as client:
        tools = await client.list_tools()
        result = await client.call_tool("verify_answer", ARGUMENTS)
    assert result.structured_content is not None, result
    check(name, [t.name for t in tools.tools], result.structured_content["summary"])


def docker(*args: str) -> str:
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True
    ).stdout.strip()


async def over_http() -> None:
    http = ["--transport", "streamable-http", "--host", "0.0.0.0"]
    container = docker("run", "-d", "--rm", "-p", "127.0.0.1::8765", IMAGE, *http)
    try:
        url = f"http://{docker('port', container, '8765/tcp')}/mcp"
        for attempt in range(30):
            try:
                return await call("docker over http", url)
            except Exception:  # not listening yet
                if attempt == 29:
                    print(docker("logs", container))
                    raise
                await asyncio.sleep(0.5)
    finally:
        docker("stop", "-t", "1", container)


async def main() -> None:
    stdio = StdioServerParameters(command="docker", args=["run", "-i", "--rm", *LOCKED_DOWN, IMAGE])
    await asyncio.wait_for(call("docker over stdio", stdio), 60)
    user = docker("run", "--rm", "--entrypoint", "id", IMAGE, "-u")
    assert user == "1000", f"runs as uid {user}"
    await asyncio.wait_for(over_http(), 60)


asyncio.run(main())
