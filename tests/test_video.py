import asyncio
import base64
import io
import shutil
import struct
import subprocess

import httpx
from mcp import Client
import pytest

from mcp_server import create_mcp
from storage import MAX_VIDEO_BYTES
from test_service import app, client, auth, TOKEN, READ_TOKEN, png


@pytest.fixture(params=[
    ("mp4", "mpeg4", "video/mp4"), ("webm", "libvpx", "video/webm"),
    ("mov", "mpeg4", "video/quicktime"), ("mkv", "libvpx", "video/x-matroska"),
    ("avi", "mpeg4", "video/x-msvideo"), ("ts", "mpeg2video", "video/mp2t"),
])
def video(request, tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.fail("ffmpeg is required for video validation tests")
    extension, codec, mime = request.param
    path = tmp_path / ("clip." + extension)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=blue:s=16x16:r=25", "-t", "1", "-c:v", codec,
                    "-threads", "1", str(path)], check=True, timeout=15)
    return path.name, path.read_bytes(), mime


def post_video(client, name, content, key="video-test", token=TOKEN):
    return client.post("/api/v1/videos", headers={**auth(token), "Idempotency-Key": key},
                       data={"file": (io.BytesIO(content), name)}, content_type="multipart/form-data")


def test_video_lifecycle_ranges_and_image_isolation(app, client, video):
    name, content, mime = video
    extension = name.rsplit(".", 1)[1]
    name = "clip"
    response = post_video(client, name, content)
    assert response.status_code == 201
    asset = response.json
    assert post_video(client, name, content).json["id"] == asset["id"]
    assert post_video(client, "different." + extension, content).status_code == 409
    assert client.get("/api/v1/images", headers=auth()).json["total"] == 1
    assert client.get("/api/v1/videos", headers=auth()).json["items"][0]["id"] == asset["id"]
    path = "/view/" + name
    response = client.get(path, headers={"Range": "bytes=0-31"})
    assert response.status_code == 206 and response.data == content[:32]
    assert response.mimetype == mime
    assert response.headers["Content-Disposition"].startswith("inline")
    response.close()
    response = client.get("/download/" + name)
    assert response.headers["Content-Disposition"].startswith("attachment")
    response.close()
    url = "/api/v1/images/" + asset["id"]
    asset = client.post(url + "/path", headers=auth(), json={"path": "clips/renamed." + extension, "expected_version": asset["version"]}).json
    assert client.get(path).status_code == 200
    asset = client.delete(url, headers=auth(), json={"expected_version": asset["version"]}).json
    assert client.get(path).status_code == 410
    assert client.get("/api/v1/videos?deleted=true", headers=auth()).json["total"] == 1
    assert client.post(url + "/restore", headers=auth(), json={"expected_version": asset["version"]}).status_code == 200
    assert client.get(path).status_code == 200


@pytest.mark.parametrize("content", [b"not a video", b"<script>alert(1)</script>", png(), b"\x00\x00\x00\x18ftypisom"])
def test_invalid_video_is_rejected_without_catalog_or_blob_changes(app, client, content):
    assert post_video(client, "fake.mp4", content).status_code == 400
    store = app.extensions["store"]
    assert store.list(videos_only=True)["total"] == 0
    assert not list(store.staging.iterdir()) and not list(store.blobs.iterdir())


def test_video_auth_scope_and_missing_validator(app, client, monkeypatch):
    assert client.get("/api/v1/videos").status_code == 401
    assert post_video(client, "video.mp4", b"test", token=READ_TOKEN).status_code == 403
    monkeypatch.setenv("PATH", "")
    assert post_video(client, "video.mp4", b"test").status_code == 503
    assert not list(app.extensions["store"].staging.iterdir())


def test_mcp_video_fifty_mib_boundary_and_retry(app, tmp_path):
    clip = tmp_path / "boundary.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=16x16:r=10",
                    "-t", "0.2", "-c:v", "mpeg4", "-threads", "1", str(clip)], check=True, timeout=15)
    content = clip.read_bytes()
    # A valid MP4 free box pads the file to exactly the decoded size limit.
    padding = MAX_VIDEO_BYTES - len(content)
    content += struct.pack(">I4s", padding, b"free") + b"\0" * (padding - 8)
    async def scenario():
        server = create_mcp("https://files.example.test", TOKEN, httpx.WSGITransport(app=app))
        async with Client(server) as c:
            args = {"name": "boundary.mp4", "video_base64": base64.b64encode(content).decode(), "idempotency_key": "boundary"}
            result = await c.call_tool("upload_video", args)
            assert not result.is_error, result
            asset = result.structured_content
            assert asset["size"] == MAX_VIDEO_BYTES
            retry = await c.call_tool("upload_video", args)
            assert not retry.is_error and retry.structured_content["id"] == asset["id"]
            listed = await c.call_tool("list_videos", {})
            assert listed.structured_content["total"] == 1
            args["video_base64"] = base64.b64encode(content + b"x").decode()
            assert (await c.call_tool("upload_video", args)).is_error
            args["video_base64"] = "invalid base64"
            assert (await c.call_tool("upload_video", args)).is_error
    asyncio.run(scenario())
    # The multipart API enforces the same limit and cleans up rejected staging.
    assert post_video(app.test_client(), "oversize.mp4", content + b"x", key="oversize").status_code == 413
    assert not list(app.extensions["store"].staging.iterdir())
