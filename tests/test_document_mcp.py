"""Native assets use the actual MCP callbacks and accurate delivery classifications."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp_types import CallToolRequestParams
from starlette.requests import Request
from test_document_assets import environment as environment
from test_document_assets import import_pdf

from brain.interfaces import mcp_server


def test_mcp_native_retrieval_annotations_and_remote_delivery(environment, monkeypatch):
    session, _ = environment
    created, original = import_pdf(environment)
    callbacks = {}
    real_server = mcp_server.Server

    def capture_server(*args, **kwargs):
        callbacks.update(kwargs)
        return real_server(*args, **kwargs)

    async def inline(function, *args):
        return function(*args)

    monkeypatch.setattr(mcp_server, "Server", capture_server)
    monkeypatch.setattr(mcp_server.anyio.to_thread, "run_sync", inline)
    mcp_server.make_server(session.root, "test")
    context = SimpleNamespace(request=None)

    async def check():
        listed = await callbacks["on_list_tools"](context, None)
        commands = {tool.name: tool for tool in listed.tools}
        assert commands["document_find"].annotations.read_only_hint is True
        assert commands["document_get"].annotations.read_only_hint is False
        assert commands["document_import"].annotations.read_only_hint is False
        await callbacks["on_call_tool"](context, CallToolRequestParams(name="session_start"))
        get = CallToolRequestParams(name="document_get", arguments={"ref": created["data"]["id"]})
        delivered = await callbacks["on_call_tool"](context, get)
        assert not delivered.is_error, delivered
        path = delivered.structured_content["data"]["delivery"]["path"]
        assert Path(path).read_bytes() == original.read_bytes()
        remote = SimpleNamespace(request=Request({"type": "http", "headers": []}))
        refused = await callbacks["on_call_tool"](remote, get)
        assert refused.is_error
        assert refused.structured_content["errors"][0]["code"] == "unsupported-delivery"

    coroutine = check()
    with pytest.raises(StopIteration):
        coroutine.send(None)
