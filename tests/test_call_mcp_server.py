import socket
import threading
import time

import anyio
from fastmcp import FastMCP

from workflow_server.call_mcp_server import Link


def sse_server_at_mcp() -> str:
    """An SSE server whose stream is at /mcp, as pyTEMlib serves it."""
    server = FastMCP("sse_only")

    @server.tool()
    def thickness(ratio: float) -> float:
        return ratio * 2

    with socket.create_server(("127.0.0.1", 0)) as plug:
        port = plug.getsockname()[1]
    threading.Thread(
        daemon=True,
        target=lambda: anyio.run(
            lambda: server.run_http_async(
                transport="sse", host="127.0.0.1", port=port, path="/mcp", show_banner=False
            )
        ),
    ).start()
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return f"http://127.0.0.1:{port}/mcp"
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("the test server did not start")


def test_an_sse_server_at_mcp_is_reached_over_sse():
    link = Link(sse_server_at_mcp(), timeout=20)
    try:
        assert "thickness" in link.offered
        assert link.call("thickness", {"ratio": 0.2}) == 0.4
    finally:
        link.close()


def test_a_closed_port_is_not_tried_again_over_sse():
    import pytest

    from workflow_server.roles import ScopeError

    with socket.create_server(("127.0.0.1", 0)) as plug:
        port = plug.getsockname()[1]
    started = time.monotonic()
    with pytest.raises(ScopeError):
        Link(f"http://127.0.0.1:{port}/mcp", timeout=20)
    one_try = time.monotonic() - started
    assert one_try < 4.0, one_try


def test_a_reply_that_holds_only_an_error_is_a_failure():
    import pytest

    from workflow_server.call_mcp_server import refused
    from workflow_server.roles import ScopeError

    with pytest.raises(ScopeError, match="eds_identify_elements said it failed: ValueError: no peaks"):
        refused(
            "eds_identify_elements", {"error": {"code": "analysis_failed", "message": "ValueError: no peaks"}}
        )
    with pytest.raises(ScopeError, match="said it failed: busy"):
        refused("tool", {"ok": False, "error": "busy"})
    assert refused("tool", {"error_ev": 3.0, "peaks": []}) == {"error_ev": 3.0, "peaks": []}
