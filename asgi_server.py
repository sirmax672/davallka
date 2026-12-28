"""Run the browser app and authenticated Streamable HTTP MCP on one origin."""

import asyncio
import math
import os
from urllib.parse import urlsplit

from a2wsgi import WSGIMiddleware
from starlette.responses import JSONResponse
from starlette.types import Message
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from app import OIDCUnavailable, create_app
from mcp_server import create_mcp


web_app = create_app()
oauth = web_app.extensions["oauth_state"]
base_url = web_app.config["PUBLIC_BASE_URL"]
resource_url = base_url + "/mcp"
host = urlsplit(base_url).netloc
hostname = urlsplit(base_url).hostname

auth_settings = AuthSettings(
    issuer_url=base_url,
    resource_server_url=resource_url,
    validate_token_resource=True,
    required_scopes=["images:manage"],
    client_registration_options=ClientRegistrationOptions(
        enabled=True,
        valid_scopes=["images:manage", "offline_access"],
        default_scopes=["images:manage", "offline_access"],
    ),
    revocation_options=RevocationOptions(enabled=True),
)

mcp_core = MCPServer(
    "davallka-images",
    auth_server_provider=oauth,
    auth=auth_settings,
)
mcp = create_mcp(server=mcp_core)
mcp_http = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    # A 50 MiB file occupies about 67 MiB when base64 encoded in JSON.
    max_request_body_size=70 * 1024**2,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[host, hostname, f"{hostname}:443"],
        allowed_origins=[base_url],
    ),
)

MCP_ROUTES = {
    "/mcp",
    "/authorize",
    "/token",
    "/register",
    "/revoke",
    "/.well-known/oauth-authorization-server",
    "/.well-known/oauth-protected-resource/mcp",
}


class OIDCUnavailableMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        try:
            await self.app(scope, receive, send)
        except OIDCUnavailable:
            response = JSONResponse(
                {"error": "temporarily_unavailable", "error_description": "The identity provider is temporarily unavailable"},
                status_code=503,
                headers={"Retry-After": "5", "Cache-Control": "no-store", "Pragma": "no-cache"},
            )
            await response(scope, receive, send)


mcp_http.add_middleware(OIDCUnavailableMiddleware)


class CombinedApplication:
    """Dispatch SDK protocol routes to ASGI and the existing UI to WSGI."""

    mcp_post_timeout = 120

    def __init__(self, protocol_app, browser_app, queue_wait=1):
        self.protocol_app = protocol_app
        self.browser_app = browser_app
        self.mcp_request_slot = asyncio.Semaphore(1)
        self.mcp_small_slots = asyncio.Semaphore(4)
        if not math.isfinite(queue_wait) or not 0 < queue_wait <= 10:
            raise ValueError("MCP_QUEUE_WAIT_SECONDS must be above 0 and at most 10")
        self.mcp_queue_wait = queue_wait

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await self.protocol_app(scope, receive, send)
        elif scope["type"] == "http" and scope["path"] in MCP_ROUTES:
            if scope["path"] == "/mcp" and scope["method"] == "POST":
                # Uvicorn enforces HTTP framing. Unbounded/chunked bodies use the large slot.
                headers = dict(scope.get("headers", ()))
                size = headers.get(b"content-length", b"")
                small = b"transfer-encoding" not in headers and len(size) <= 7 and size.isdigit() and int(size) <= 256 * 1024
                slot = self.mcp_small_slots if small else self.mcp_request_slot
                try:
                    await asyncio.wait_for(slot.acquire(), timeout=self.mcp_queue_wait)
                except TimeoutError:
                    response = JSONResponse(
                        {"jsonrpc": "2.0", "id": None, "error": {
                            "code": -32000, "message": "MCP is busy. Retry this request shortly.",
                        }}, status_code=503, headers={"Retry-After": "1"},
                    )
                    await response(scope, receive, send)
                    return
                response_started = False

                async def send_response(message: Message):
                    nonlocal response_started
                    if message["type"] == "http.response.start":
                        response_started = True
                    await send(message)

                deadline = asyncio.timeout(self.mcp_post_timeout)
                try:
                    async with deadline:
                        await self.protocol_app(scope, receive, send_response)
                except TimeoutError:
                    if not deadline.expired() or response_started:
                        raise
                    response = JSONResponse(
                        {"jsonrpc": "2.0", "id": None, "error": {
                            "code": -32000, "message": "MCP request timed out.",
                        }}, status_code=504,
                    )
                    await response(scope, receive, send)
                finally:
                    slot.release()
            else:
                await self.protocol_app(scope, receive, send)
        else:
            await self.browser_app(scope, receive, send)


app = CombinedApplication(
    mcp_http, WSGIMiddleware(web_app, workers=8),
    queue_wait=float(os.getenv("MCP_QUEUE_WAIT_SECONDS", "1")),
)
