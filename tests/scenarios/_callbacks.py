"""Call the MCP handlers synchronously in socketless, isolated test processes."""

from types import SimpleNamespace
from unittest.mock import patch

from mcp_types import CallToolRequestParams

from brain.interfaces import mcp_server


async def inline(function, *args):
    return function(*args)


def client(root):
    callbacks = {}
    server = mcp_server.Server

    def capture(*args, **kwargs):
        callbacks.update(kwargs)
        return server(*args, **kwargs)

    with patch.object(mcp_server, "Server", capture):
        mcp_server.make_server(root, "fixture")

    def call(tool, **args):
        pending = callbacks["on_call_tool"](
            SimpleNamespace(request=None), CallToolRequestParams(name=tool, arguments=args)
        )
        with patch.object(mcp_server.anyio.to_thread, "run_sync", inline):
            try:
                pending.send(None)
            except StopIteration as result:
                return result.value.structured_content
            finally:
                pending.close()
        raise AssertionError("MCP callback unexpectedly waited for external I/O")

    return call
