import asyncio
import importlib.util
from pathlib import Path

from test_service import app, TOKEN


def test_busy_mcp_does_not_hold_browser_requests_or_leak_its_slot(app, monkeypatch):
    # Import the real dispatcher with isolated browser state and credentials.
    monkeypatch.setattr("app.create_app", lambda: app)
    monkeypatch.setenv("DAVALLKA_MCP_API_TOKEN", TOKEN)
    spec = importlib.util.spec_from_file_location(
        "isolated_asgi", Path(__file__).resolve().parents[1] / "asgi_server.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    async def scenario():
        entered, release = asyncio.Event(), asyncio.Event()

        async def protocol(scope, receive, send):
            if not scope.get("headers"):
                entered.set()
                await release.wait()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        async def browser(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"healthy"})

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        dispatcher = module.CombinedApplication(protocol, browser)

        async def request(path, method="GET", headers=()):
            messages = []

            async def send(message):
                messages.append(message)

            await dispatcher({"type": "http", "path": path, "method": method, "headers": headers}, receive, send)
            return messages

        first = asyncio.create_task(request("/mcp", "POST"))
        await entered.wait()
        try:
            waiting = [asyncio.create_task(request("/mcp", "POST")) for _ in range(10)]
            assert (await asyncio.wait_for(request("/healthz"), timeout=.5))[0]["status"] == 200
            small = await asyncio.wait_for(request("/mcp", "POST", [(b"content-length", b"100")]), timeout=.5)
            assert small[0]["status"] == 200
            rejected = await asyncio.wait_for(asyncio.gather(*waiting), timeout=3)
            assert all(messages[0]["status"] == 503 for messages in rejected)
            assert all((b"retry-after", b"1") in messages[0]["headers"] for messages in rejected)
        finally:
            release.set()
            await first
        assert (await request("/mcp", "POST"))[0]["status"] == 200
        release.clear()
        dispatcher.mcp_post_timeout = .05
        assert (await request("/mcp", "POST"))[0]["status"] == 504
        release.set()
        assert (await request("/mcp", "POST"))[0]["status"] == 200

    asyncio.run(scenario())
