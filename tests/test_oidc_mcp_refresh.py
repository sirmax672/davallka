import asyncio
import importlib.util
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from authlib.integrations.flask_client import FlaskOAuth2App

from app import OIDCUnavailable, create_app
from test_oauth_consent import consent_app, pending_request, sign_in


def test_mcp_refresh_survives_provider_outages_and_denies_revoked_access(consent_app, monkeypatch):
    issuer = "https://sso.example.test/"
    hybrid = create_app(dict(consent_app.config, AUTH_MODE="hybrid", OIDC_ISSUER=issuer,
                             OIDC_CLIENT_ID="test-client", OIDC_CLIENT_SECRET="test-secret",
                             OIDC_ADMIN_GROUP="File admins"))
    browser = hybrid.test_client()
    sign_in(browser)
    assert browser.get("/").status_code == 200

    metadata = {name: issuer + name for name in ("authorization_endpoint", "token_endpoint",
                                                "userinfo_endpoint", "jwks_uri")}
    monkeypatch.setattr(FlaskOAuth2App, "load_server_metadata", lambda self: {**metadata, "issuer": issuer})
    sessions = hybrid.extensions["oidc_sessions"]
    session = sessions.create("employee", {"access_token": "old", "refresh_token": "old-refresh", "expires_at": 1})
    client, path = pending_request(hybrid)
    provider = hybrid.extensions["oauth_state"]
    callback = provider.finish_consent(path.rsplit("/", 1)[-1], "oidc:" + session, True)
    raw_code = parse_qs(urlsplit(callback).query)["code"][0]
    monkeypatch.setattr("app.create_app", lambda: hybrid)
    monkeypatch.setenv("DAVALLKA_MCP_API_TOKEN", "t" * 48)
    spec = importlib.util.spec_from_file_location("isolated_oidc_asgi", Path(__file__).resolve().parents[1] / "asgi_server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    async def scenario():
        code = await provider.load_authorization_code(client, raw_code)
        monkeypatch.setattr("app.httpx.post", lambda *args, **kwargs: httpx.Response(200, json={
            "access_token": "rotated", "refresh_token": "rotated-refresh", "expires_in": 600,
        }))
        monkeypatch.setattr("app.httpx.get", lambda *args, **kwargs: httpx.Response(503))
        with pytest.raises(OIDCUnavailable):
            await provider.exchange_authorization_code(client, code)
        assert await provider.load_authorization_code(client, raw_code)
        assert sessions.get(session)["token"]["refresh_token"] == "rotated-refresh"

        monkeypatch.setattr("app.httpx.get", lambda *args, **kwargs: httpx.Response(200, json={
            "sub": "employee", "groups": ["File admins"], "name": "Employee",
        }))
        tokens = await provider.exchange_authorization_code(client, code)
        sessions.update(session, {"access_token": "rotated", "refresh_token": "rotated-refresh", "expires_at": 1})
        monkeypatch.setattr("app.httpx.post", lambda *args, **kwargs: httpx.Response(502))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),
                                     base_url="https://files.example.test") as http:
            payload = {"grant_type": "refresh_token", "client_id": client.client_id,
                       "refresh_token": tokens.refresh_token}
            temporarily_unavailable = await http.post("/token", data=payload)
            assert temporarily_unavailable.status_code == 503
            assert temporarily_unavailable.json()["error"] == "temporarily_unavailable"
            assert temporarily_unavailable.headers["Retry-After"] == "5"
            monkeypatch.setattr("app.httpx.post", lambda *args, **kwargs: httpx.Response(200, json={
                "access_token": "new", "expires_in": 600,
            }))
            recovered = await http.post("/token", data=payload)
            assert recovered.status_code == 200, recovered.text
            assert recovered.json()["refresh_token"] != tokens.refresh_token
            sessions.update(session, {"access_token": "new", "refresh_token": "rotated-refresh", "expires_at": 1})
            monkeypatch.setattr("app.httpx.post", lambda *args, **kwargs: httpx.Response(400, json={"error": "invalid_grant"}))
            denied = await http.post("/token", data={**payload, "refresh_token": recovered.json()["refresh_token"]})
            assert denied.status_code == 400 and denied.json()["error"] == "invalid_grant"
            assert sessions.get(session) is None

    asyncio.run(scenario())
