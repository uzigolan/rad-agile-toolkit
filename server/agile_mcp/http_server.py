import hmac
import os
import re

import uvicorn
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .server import build_server, load_config

# Remote clients must not make this host write files, so the HTTP server has no download tool.
mcp = build_server(allow_downloads=False)


def make_http_app(token: str) -> ASGIApp:
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,}", token):
        raise ValueError("Set AGILE_MCP_HTTP_TOKEN to a random URL-safe token of at least 32 characters.")
    expected = token.encode("ascii")
    app = mcp.http_app(path="/mcp", transport="streamable-http", stateless_http=True, json_response=True)

    async def authenticated(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = [value for key, value in scope["headers"] if key.lower() == b"authorization"]
            scheme, _, supplied = headers[0].partition(b" ") if len(headers) == 1 else (b"", b"", b"")
            if scheme.lower() != b"bearer" or not hmac.compare_digest(supplied, expected):
                response = JSONResponse(
                    {"error": "Unauthorized"}, status_code=401, headers={"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
        await app(scope, receive, send)

    return authenticated


def main() -> None:
    load_config()
    try:
        app = make_http_app(os.environ.get("AGILE_MCP_HTTP_TOKEN", ""))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    uvicorn.run(app, host="127.0.0.1", port=8000, proxy_headers=False)


if __name__ == "__main__":
    main()
