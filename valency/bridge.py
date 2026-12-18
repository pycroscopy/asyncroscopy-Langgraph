"""Local literature bridge for desktop clients limited to http://host:port/mcp."""

import asyncio
import sys

import httpx2
import uvicorn
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.server import create_proxy
from fastmcp.server.dependencies import get_http_headers
from starlette.responses import JSONResponse

from .__main__ import BOND, RESEARCH


class GuiAuth(httpx2.Auth):
    def auth_flow(self, request):
        if request.url.host != "mcp.valency.io" or request.url.scheme != "https":
            raise ValueError("Unexpected Valency endpoint")
        request.headers["Authorization"] = get_http_headers(include_all=True)["authorization"]
        yield request


def bridge(target):
    proxy = create_proxy(target, name="Valency Bond literature")
    proxy.enable(names=RESEARCH, components={"tool"}, only=True)
    return proxy


def gui_app():
    remote = StreamableHttpTransport(BOND, auth=GuiAuth())
    app = bridge(remote).http_app(path="/mcp", stateless_http=True)

    async def serve(scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            if headers.get(b"host") not in (b"127.0.0.1:18201", b"localhost:18201") or b"origin" in headers:
                return await JSONResponse({"error": "Local desktop connections only"}, 403)(
                    scope, receive, send
                )
            if not headers.get(b"authorization", b"").lower().startswith(b"bearer tok_"):
                return await JSONResponse({"error": "Enter the Valency token in the MCP dialog"}, 401)(
                    scope, receive, send
                )
        await app(scope, receive, send)

    return serve


async def verify(remote):
    async with Client(remote, timeout=20) as client:
        names = sorted({t.name for t in await client.list_tools()} & RESEARCH)
    if not names:
        raise RuntimeError("Bond returned no literature tools.")
    print("Valency verified.", len(names), "literature tools available.", flush=True)


if __name__ == "__main__":
    if "--gui" in sys.argv:
        uvicorn.run(gui_app(), host="127.0.0.1", port=18201)
    else:
        import os

        from .__main__ import Headers
        from .popup import popup_credentials

        if popup_credentials(check=True):
            remote = StreamableHttpTransport(BOND, auth=Headers(os.environ.pop("VALENCY_TOKEN")))
            port = 18202 if "--desktop" in sys.argv else 18201
            try:
                asyncio.run(verify(remote))
            except Exception as exc:
                print("Valency tool discovery failed.", type(exc).__name__, "Check token and network.")
                sys.exit(1)
            bridge(remote).run(transport="http", host="127.0.0.1", port=port, path="/mcp")
