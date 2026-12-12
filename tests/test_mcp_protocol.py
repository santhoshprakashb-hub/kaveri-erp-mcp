"""End to end over MCP stdio: start the real server as a subprocess and call it."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import anyio
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from .conftest import APP_DSN

ROOT = Path(__file__).resolve().parents[1]


async def _session_run(api_key: str, fn):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "kaveri_mcp.server"], cwd=str(ROOT),
        env={**os.environ, "KAVERI_DSN": APP_DSN, "KAVERI_API_KEY": api_key},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await fn(session)


def test_server_lists_tools_and_schema():
    async def fn(s):
        names = sorted(t.name for t in (await s.list_tools()).tools)
        uris = [str(r.uri) for r in (await s.list_resources()).resources]
        return names, uris
    names, uris = anyio.run(_session_run, "kaveri-dev-kce", fn)
    assert names == ["attendance_below", "draft_fee_reminder", "exam_results",
                     "fee_dues", "search_students", "whoami"]
    assert uris == ["kaveri://schema"]


def test_tool_call_over_the_wire_stays_in_tenant():
    async def fn(s):
        who = await s.call_tool("whoami", {})
        other = await s.call_tool("search_students", {"query": "KCE", "limit": 5})
        return who, other
    who, other = anyio.run(_session_run, "kaveri-dev-kas", fn)
    assert json.loads(who.content[0].text)["college"]["code"] == "KAS"
    assert json.loads(other.content[0].text)["count"] == 0


def test_refusals_reach_the_model_with_their_reason():
    async def fn(s):
        return await s.call_tool("attendance_below", {"threshold_pct": 140})
    result = anyio.run(_session_run, "kaveri-dev-kce", fn)
    assert result.is_error and "between 0 and 100" in result.content[0].text
