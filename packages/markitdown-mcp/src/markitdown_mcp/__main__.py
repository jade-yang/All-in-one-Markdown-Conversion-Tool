import asyncio
import contextlib
import hmac
import io
import os
import re
import sys
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

from mcp.server.mcpserver import MCPServer
from mcp.server.sse import SseServerTransport
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from markitdown import MarkItDown, StreamInfo
from markitdown._safe_http import DownloadedResource, SafeHttpDownloader
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.types import Receive, Scope, Send
from mcp.server import Server
import uvicorn


AUTH_TOKEN_ENV = "MARKITDOWN_MCP_AUTH_TOKEN"


def check_plugins_enabled() -> bool:
    return os.getenv("MARKITDOWN_ENABLE_PLUGINS", "false").strip().lower() in (
        "true",
        "1",
        "yes",
    )


def _stream_info_for_resource(resource: DownloadedResource) -> StreamInfo:
    content_type = resource.headers.get("content-type", "")
    parts = [part.strip() for part in content_type.split(";")]
    mimetype = parts[0] if parts and parts[0] else None
    charset = None
    for part in parts[1:]:
        if part.lower().startswith("charset="):
            charset = part.split("=", 1)[1].strip().strip('"') or None
            break

    filename = None
    disposition = resource.headers.get("content-disposition", "")
    match = re.search(r"filename\*?=([^;]+)", disposition, re.IGNORECASE)
    if match:
        filename = match.group(1).strip().strip('"')
    if not filename:
        filename = os.path.basename(urlsplit(resource.final_url).path) or None
    extension = os.path.splitext(filename or "")[1] or None
    return StreamInfo(
        mimetype=mimetype,
        charset=charset,
        filename=filename,
        extension=extension,
        url=resource.final_url,
    )


def _convert_uri(uri: str, *, remote_mode: bool) -> str:
    uri = uri.strip()
    if remote_mode:
        scheme = urlsplit(uri).scheme.lower()
        if scheme == "file":
            raise ValueError("file: URIs are disabled in remote MCP mode")
        if scheme not in ("http", "https", "data"):
            raise ValueError(
                "Remote MCP mode only accepts http:, https:, or data: URIs"
            )
        if scheme in ("http", "https"):
            resource = SafeHttpDownloader().download(uri)
            return (
                MarkItDown(enable_plugins=check_plugins_enabled())
                .convert_stream(
                    io.BytesIO(resource.content),
                    stream_info=_stream_info_for_resource(resource),
                )
                .markdown
            )

    return MarkItDown(enable_plugins=check_plugins_enabled()).convert_uri(uri).markdown


def create_mcp_server(*, remote_mode: bool = False) -> MCPServer:
    server = MCPServer("markitdown")

    @server.tool()
    async def convert_to_markdown(uri: str):
        """Convert an http:, https:, or data: URI to markdown.

        Remote HTTP/SSE mode never accepts file: URIs.
        """
        return await asyncio.to_thread(_convert_uri, uri, remote_mode=remote_mode)

    return server


class BearerAuthMiddleware:
    def __init__(self, app, token: str):
        self.app = app
        self.token = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            authorization = Headers(scope=scope).get("authorization", "")
            scheme, _, credentials = authorization.partition(" ")
            valid = (
                scheme.lower() == "bearer"
                and bool(credentials)
                and hmac.compare_digest(
                    credentials.encode("utf-8"), self.token.encode("utf-8")
                )
            )
            if not valid:
                response = JSONResponse(
                    {"detail": "Unauthorized"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_starlette_app(mcp_server: Server, *, auth_token: str) -> Starlette:
    if not auth_token:
        raise ValueError("Remote MCP mode requires MARKITDOWN_MCP_AUTH_TOKEN")

    sse = SseServerTransport("/messages/")
    session_manager = StreamableHTTPSessionManager(
        app=mcp_server,
        event_store=None,
        json_response=True,
        stateless=True,
    )

    async def handle_sse(request: Request) -> None:
        async with sse.connect_sse(
            request.scope,
            request.receive,
            request._send,
        ) as (read_stream, write_stream):
            await mcp_server.run(
                read_stream,
                write_stream,
                mcp_server.create_initialization_options(),
            )

    async def handle_streamable_http(
        scope: Scope, receive: Receive, send: Send
    ) -> None:
        await session_manager.handle_request(scope, receive, send)

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with session_manager.run():
            print("Application started with StreamableHTTP session manager!")
            try:
                yield
            finally:
                print("Application shutting down...")

    app = Starlette(
        debug=False,
        routes=[
            Route("/sse", endpoint=handle_sse),
            Mount("/mcp", app=handle_streamable_http),
            Mount("/messages/", app=sse.handle_post_message),
        ],
        lifespan=lifespan,
    )
    app.add_middleware(BearerAuthMiddleware, token=auth_token)
    return app


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run a MarkItDown MCP server")
    parser.add_argument(
        "--http",
        action="store_true",
        help="Run with Streamable HTTP and SSE; requires MARKITDOWN_MCP_AUTH_TOKEN",
    )
    parser.add_argument(
        "--sse",
        action="store_true",
        help="(Deprecated) Alias for --http; requires MARKITDOWN_MCP_AUTH_TOKEN",
    )
    parser.add_argument(
        "--host", default=None, help="Host to bind (default: 127.0.0.1)"
    )
    parser.add_argument("--port", type=int, default=None, help="Port (default: 3001)")
    args = parser.parse_args()

    use_http = args.http or args.sse
    if not use_http and (args.host or args.port):
        parser.error(
            "Host and port arguments are only valid with --http (Streamable HTTP/SSE)."
        )

    if use_http:
        auth_token = os.getenv(AUTH_TOKEN_ENV, "").strip()
        if len(auth_token) < 16:
            parser.error(
                f"Remote MCP mode requires {AUTH_TOKEN_ENV} with at least 16 characters."
            )
        host = args.host or "127.0.0.1"
        if host not in ("127.0.0.1", "localhost", "::1"):
            print(
                f"WARNING: binding to non-localhost interface {host}. "
                "Use a TLS reverse proxy; file: URIs are disabled in remote mode.",
                file=sys.stderr,
            )
        server = create_mcp_server(remote_mode=True)
        starlette_app = create_starlette_app(
            server._lowlevel_server, auth_token=auth_token
        )
        uvicorn.run(starlette_app, host=host, port=args.port or 3001)
    else:
        create_mcp_server(remote_mode=False).run()


if __name__ == "__main__":
    main()
