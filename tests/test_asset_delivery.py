from pathlib import Path
from urllib.parse import urlsplit

from app import create_app
from test_service import app, auth, png, upload


def test_static_publish_lifecycle_and_base_prefix(app, tmp_path):
    published = tmp_path / "public"
    config = dict(app.config, ASSET_BASE_URL="https://media.example.test/content/",
                  ASSET_PUBLIC_FOLDER=str(published))
    instance = create_app(config)
    client = instance.test_client()
    item = upload(client).json
    url = urlsplit(item["url"])
    assert url.netloc == "media.example.test" and url.path.startswith("/content/")
    target = published / Path(url.path).name
    assert target.suffix == ".png" and target.read_bytes() == png()
    assert upload(client).json["url"] == item["url"]
    assert client.get("/.well-known/oauth-protected-resource").json["resource"] == "https://files.example.test/mcp"
    endpoint = "/api/v1/images/" + item["id"]
    gone = client.delete(endpoint, headers=auth(), json={"expected_version": item["version"]})
    assert gone.status_code == 200 and not target.exists()
    assert client.get("/view/new.png").status_code == 410
    restored = client.post(endpoint + "/restore", headers=auth(), json={"expected_version": gone.json["version"]})
    assert restored.status_code == 200 and target.read_bytes() == png()
    target.unlink()
    create_app(config)
    assert target.read_bytes() == png()
    assert all(path.suffix in {".bin", ".png"} for path in published.iterdir())


def test_app_cache_override_and_global_off(app):
    client = app.test_client()
    item = upload(client).json
    url = "/view/new.png"
    assert client.get(url).headers["Cache-Control"] == "no-cache"
    change = client.post("/api/v1/images/" + item["id"] + "/cache", headers=auth(),
                         json={"expected_version": item["version"], "policy": 432000})
    assert change.status_code == 200
    response = client.get(url, headers={"Range": "bytes=0-3"})
    assert response.status_code == 206 and response.headers["Cache-Control"] == "public, max-age=432000"
    response.close()
    app.config["ASSET_CACHE_MODE"] = "off"
    assert client.get(url).headers["Cache-Control"] == "no-store"
