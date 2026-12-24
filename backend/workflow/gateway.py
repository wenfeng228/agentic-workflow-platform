import asyncio
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .agents import SCHEMA
from .errors import Denied
from .quota import consume

validator = Draft202012Validator(SCHEMA)


def authorize(task, tool, arguments):
    if tool != "verify":
        raise Denied("tool_denied")
    if not validator.is_valid(arguments):
        raise Denied("invalid_arguments")
    if arguments["path"] != task.path or arguments["command"] != "test":
        raise Denied("scope_denied")
    if "\x00" in arguments["source"] or arguments["source"] == task.before:
        raise Denied("invalid_candidate")


async def check(source, cases):
    with TemporaryDirectory() as directory:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", str(Path(__file__).with_name("sandbox.py"))],
            cwd=directory,
            env={"HOME": directory},
        )
        async with (
            asyncio.timeout(15),
            stdio_client(params) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            result = await session.call_tool("verify", {"source": source, "cases": cases})
            if result.isError or not result.structuredContent:
                return None
            return result.structuredContent.get("result")


def execute(task, tool, arguments):
    authorize(task, tool, arguments)
    consume(task.run.workspace.tenant_id)
    try:
        passed = asyncio.run(check(arguments["source"], task.cases))
    except Exception:
        raise Denied("sandbox_unavailable") from None
    if type(passed) is not int or not 0 <= passed <= len(task.cases):
        raise Denied("sandbox_unavailable")
    if passed < len(task.cases):
        raise Denied("tests_failed", passed=passed)
    return passed
