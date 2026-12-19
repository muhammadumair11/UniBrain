"""Run a real MCP client and CLI server over pipes against the onboarded fixture."""

import json
import sys
from pathlib import Path

import anyio
from _onboarded import TMP
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def call(client, name, **arguments):
    response = await client.call_tool(name, arguments)
    assert not response.is_error, response.content
    packet = response.structured_content
    assert packet and packet["ok"], packet
    return packet["data"]


async def journey(client):
    await client.initialize()
    tools = {item.name for item in (await client.list_tools()).tools}
    assert {"onboarding", "session_start", "write", "read", "find", "review_confirm"} <= tools
    await call(client, "onboarding")
    await call(client, "session_start")
    title = "Harbor timetable"
    note = {"type": "note", "title": title, "body": "The ferry leaves at noon."}
    await call(client, "write", content=note)
    assert "ferry" in (await call(client, "read", ref=title, depth="full"))["text"]
    assert title in json.dumps(await call(client, "find", query="Harbor"))
    private = {"type": "note", "title": "Quiet record", "body": "Headache after lunch."}
    draft = await call(client, "write", content=private)
    args = {
        "proposal_id": draft["proposal_id"],
        "expected_digest": draft["review"]["approval"]["digest"],
        "confirmation": "yes",
    }
    assert (await call(client, "review_confirm", **args))["applied"]
    assert (await client.call_tool("review_confirm", args)).is_error
    hidden = await call(client, "read", ref=private["title"], depth="full")
    assert hidden["withheld"] and not hidden["text"]
    assert "Headache" not in json.dumps(hidden)


async def main():
    launcher = Path(__file__).with_name("_par_call.py")
    server = StdioServerParameters(command=sys.executable, args=[str(launcher), str(TMP), "mcp"])
    with anyio.fail_after(90):
        async with stdio_client(server) as streams, ClientSession(*streams) as client:
            await journey(client)


anyio.run(main)
