# d'Avallka

A small public file-sharing service with an authenticated browser UI, image management API and MCP servers over stdio and OAuth-protected Streamable HTTP. Uploaded assets are public to anyone with their URL. Do not upload confidential data.

## Storage and compatibility

- `uploads/` is an immutable legacy tree. On first start, the app catalogs it without changing file bytes, ownership or paths. Mount it read-only.
- `state/` contains SQLite metadata, managed blobs and staging. It must be persistent, writable by UID/GID 10001 in Docker, and separate from `uploads/`.
- Existing `/view/<path>` and `/download/<path>` URLs continue working after catalog import. Do not replace an existing deployment's bind mapping with the example Compose mapping without checking its real data location.
- Both legacy assets and new assets are managed through the catalog. Deletion disables all URLs with HTTP 410 and retains bytes for restoration. There is no automatic purge.
- API/MCP rename changes display/download name without changing URL. Changing the canonical path is separate; `keep_old_alias` defaults to true. Browser filename rename changes its path while retaining the old URL.
- General browser uploads remain supported. Verified raster images and videos uploaded through the video API render inline. Other content, including HTML/SVG/PDF, downloads as an attachment. The image API requires valid raster content.

## Setup

Requires Python 3.12+. Copy `env.example` to `.env`, fill in required settings and generate random secrets (for example `python -c "import secrets; print(secrets.token_urlsafe(48))"`). Never commit `.env` or production configuration.

```sh
python -m venv .venv
# Activate your virtual environment, then:
python -m pip install -r requirements.txt
uvicorn asgi_server:app --host 127.0.0.1 --port 8080
```

The ASGI entry point serves the browser UI, API, OAuth endpoints and MCP endpoint together. For a browser/API-only development run, `python app.py` still uses Waitress. For Docker, prepare `state/` so UID 10001 can write it, then use `docker compose up --build -d`. The example binds to loopback port 8080 and expects TLS termination separately. Set `COOKIE_SECURE=false` only for local HTTP development.

Required settings:

| Setting | Meaning |
| --- | --- |
| `FLASK_SECRET_KEY` | Random session key, at least 32 characters; example/missing key fails startup. |
| `AUTH_MODE` | Deployment choice: `local` (default), `hybrid` (local and OIDC), or `oidc` (OIDC only). |
| `ADMIN_USERNAME` | Local administrator login; default `admin`, required when `AUTH_MODE=local` or `hybrid`. |
| `ADMIN_PASSWORD_HASH` or `ADMIN_PASSWORD` | Prefer a Werkzeug password hash. Local credentials are required for `local` and `hybrid`; the legacy password is hashed in memory and remains unchanged in protected runtime configuration. |
| `PUBLIC_BASE_URL` | Trusted public origin for returned URLs, such as `https://files.example.com`. |
| `DAVALLKA_API_TOKENS` | JSON mapping of random tokens (at least 32 characters) to explicit `read`, `write`, `delete` scope lists. Empty map disables API access. |
| `UPLOAD_FOLDER`, `STATE_FOLDER` | Default `uploads` and `state`. |
| `ASSET_BASE_URL` | Optional public media base with a path prefix, for example `https://media.example.com/content`. The service base still controls login, OAuth and MCP. |
| `ASSET_PUBLIC_FOLDER` | Dedicated directory for publishing files directly through a static server. With Compose, use the static override and set `DAVALLKA_PUBLIC_DIR`. |
| `ASSET_CACHE_MODE`, `ASSET_CACHE_TTL` | App delivery cache mode (`off`, `revalidate`, `on`) and seconds (default 300). Default mode is `revalidate`. |
| `DAVALLKA_STATE_DIR` | Host path mounted at `/app/state` by Compose, default `./state`. |
| `OIDC_SESSION_SECONDS` | Server-side OIDC lifetime for newly created sessions, 12 hours to 30 days, default 30 days. Provider refresh and group membership still govern access. |

For `AUTH_MODE=hybrid` or `oidc`, configure `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, and the exact case-sensitive `OIDC_ADMIN_GROUP`. Register `<PUBLIC_BASE_URL>/auth/oidc/callback` as the provider's exact redirect URI. The client uses the authorization-code flow with S256 PKCE and requests `openid profile email entitlements offline_access` by default; `OIDC_SCOPES` can customize the requested scopes but must retain `openid`, `entitlements`, and `offline_access`. Configure the provider's entitlements mapping to return the configured `OIDC_GROUP_CLAIM` (default `groups`). Each sign-in is verified against the configured issuer and immutable subject; the application never links accounts by email or username. Only members of the configured admin group receive access. Keep the client secret in protected runtime configuration.

OIDC access and refresh tokens stay in an encrypted server-side SQLite table, not in the browser cookie. Browser cookies keep the existing 12-hour lifetime; the encrypted authorization record is bounded by the existing 30-day MCP refresh-token lifetime. Protected requests revalidate administrator-group membership after the configured interval. If the identity provider is temporarily unavailable, the app denies access with HTTP 503 and MCP clients can retry without replacing their credentials. A revoked provider grant or loss of group access still invalidates linked MCP credentials. Application sign-out clears the d'Avallka session and its linked MCP authorization, but does not end the global identity-provider session. The MCP consent page uses the same administrator login in every mode.

Optional limits: `MAX_FILE_BYTES` (100 MiB), `MAX_REQUEST_BYTES` (101 MiB, including multipart overhead), `MAX_STORAGE_BYTES` (10 GiB catalogued bytes, including soft-deleted assets). Image validation allows at most 40 million pixels per frame, 80 million across frames and 200 frames. The request limit at your reverse proxy must also accommodate multipart overhead. Apply independent disk-capacity monitoring: orphan/staging files and SQLite overhead are outside the logical quota.

Video uploads detect the container from file bytes and accept MP4, MOV, 3GP, WebM, MKV, AVI, MPEG, MPEG-TS, Ogg, ASF/WMV and FLV, up to 50 MiB (52,428,800 bytes) per file, subject to a lower configured file limit. Install `ffprobe` (from FFmpeg) for content validation; the Docker image includes it. Validation uses local-only container probing with a 15-second timeout and requires a video stream. Files are stored without transcoding; playback depends on the browser's codec support. Public video URLs support HTTP Range requests for seeking. Existing unclassified files retain their attachment behavior.

Browser actions require a session and CSRF token. Logout is POST. API credentials are separate from browser sessions. The old `/api/files` endpoint now requires browser authentication; public direct links remain public. `/healthz` checks database availability. Invalid/missing asset paths return HTTP 400/404; revoked/deleted URLs return 410.

An operator-controlled `state/maintenance` marker temporarily returns 503 for file mutations while keeping public reads and login available. This allows read verification before enabling writes during a release.

## Static delivery

For direct Nginx delivery, set `ASSET_BASE_URL=https://media.example.com/content` and run `docker compose -f docker-compose.yml -f docker-compose.static.yml up --build -d` with `DAVALLKA_PUBLIC_DIR` set. Provision that directory for writes by UID 10001 and reads by Nginx. Use [the Nginx location example](deploy/nginx-content.conf.example). Its five-day TTL applies to successful static responses. Put only the publication directory behind this location. Back up the private state and legacy directories to rebuild it.

MCP and API return versioned filenames based on asset ID and content digest. Rename and move leave those links valid. Deletion removes the published copy, and restoration regenerates it. A browser can serve an already cached copy until its TTL expires. Publishing uses extra disk space for the copies. Use the application's download route when an attachment with its display name is needed.

For app delivery, `POST /api/v1/images/{id}/cache` and MCP `set_asset_cache` accept `inherit`, `off` or a TTL in seconds, with the expected asset version. Global `off` takes priority. The Nginx example applies one TTL to static files.

## Image API

Use `Authorization: Bearer <token>` and HTTPS. Keep tokens in a private credential store. Upload is multipart; mutations require the latest integer `expected_version`. Conflicting writes return 409. Reuse an upload's `Idempotency-Key` only with identical input.

| Method / route | Scope | Request |
| --- | --- | --- |
| `POST /api/v1/images` | write | Multipart `file`, optional `name`, `path`; optional `Idempotency-Key` header. |
| `GET /api/v1/images` | read | `limit` (1–200), `offset`, optional `folder`, `deleted=true`, `older_than` Unix timestamp. |
| `GET /api/v1/images/{id}` | read | Current metadata and version. |
| `POST /api/v1/images/{id}/rename` | write | JSON `name`, `expected_version`. |
| `POST /api/v1/images/{id}/path` | write | JSON `path`, `keep_old_alias`, `expected_version`. |
| `DELETE /api/v1/images/{id}` | delete | JSON `expected_version`; recoverable deletion. |
| `POST /api/v1/images/{id}/restore` | write | JSON `expected_version`. |

`POST /api/v1/videos` accepts multipart video with the same fields and idempotency contract as image upload. `GET /api/v1/videos` lists verified videos with the same pagination, folder and deletion filters. The existing `/api/v1/images/{id}` metadata and mutation routes accept video IDs as well. The image list and cleanup preview remain restricted to images. No schema migration is required.

Asset results contain `id`, `name`, `path`, `url`, `download_url`, `media_type`, `size`, `sha256`, `version`, timestamps and `deleted_at`. List results include `items`, `total`, `limit`, `offset`. Errors use `{"error":{"code":"...","message":"..."}}`. Paths are relative; traversal, absolute paths, hidden components, drive/UNC paths and symlinks are rejected. Revoked paths stay reserved to prevent silent URL reassignment.

## MCP

The official Python MCP SDK serves Streamable HTTP at `<PUBLIC_BASE_URL>/mcp`. Configure that URL in a remote MCP client; OAuth discovery, dynamic client registration, PKCE, browser sign-in and an explicit consent page are provided. The OAuth resource is restricted to this MCP server and the `images:manage` scope. Access tokens expire after 15 minutes. Refresh tokens rotate, with each token expiring 30 days after issuance. Revocation removes all tokens for that client and signed-in administrator.

The consent page uses the existing d'Avallka administrator account. It displays the requesting client, callback address and granted operations before approval. DCR clients are limited to HTTPS callback URLs or HTTP loopback callbacks used by desktop clients. There is no machine-to-machine or anonymous access to the image tools.

Codex configuration example (replace with your own HTTPS origin):

```toml
[mcp_servers.davallka]
url = "https://files.example.com/mcp"
```

ChatGPT's custom MCP connector can use the same URL where the account or workspace supports custom MCP apps. Select OAuth when prompted; the browser consent page appears during connection or the first tool scan.

The official Python MCP SDK also runs a stdio bridge to the API. Set `DAVALLKA_API_URL` and `DAVALLKA_MCP_API_TOKEN`, then run `python mcp_server.py`. This keeps the API credential out of the client configuration. There are no secrets in tool arguments or results.

Example MCP client configuration (replace paths and use private environment injection):

```json
{
  "mcpServers": {
    "davallka": {
      "command": "/path/to/venv/bin/python",
      "args": ["/path/to/davallka/mcp_server.py"],
      "env": {
        "DAVALLKA_API_URL": "https://files.example.com",
        "DAVALLKA_MCP_API_TOKEN": "<private-scoped-token>"
      }
    }
  }
}
```

Alternatively run the stdio server through an authenticated SSH command and `docker exec -i <container> python mcp_server.py`; the API credential can stay inside the container. Do not allocate a TTY. The HTTP endpoint always requires OAuth authorization.

Tools: `upload_image`, `get_image`, `list_images`, `rename_image`, `set_image_path`, `delete_image`, `restore_image`, `list_cleanup_candidates`.

Video tools are `upload_video(video_base64, name, idempotency_key, path?)` and `list_videos(limit?, offset?, folder?, deleted?)`. Upload returns the ID and public view/download URLs. Use the existing `get_image`, `rename_image`, `set_image_path`, `delete_image` and `restore_image` tools with that ID to manage the video. Refresh the client's tool list after upgrading.

- Videos may contain up to 50 MiB of decoded bytes. Base64 expands that to about 67 MiB, so the HTTP MCP request limit is 70 MiB. Configure the reverse proxy to accept at least 70 MiB requests. One large MCP POST and up to four requests of at most 256 KiB can run concurrently. A request that exceeds the configured queue wait (`MCP_QUEUE_WAIT_SECONDS`, default 1 second, maximum 10) receives HTTP 503 with `Retry-After: 1`. The container allows 64 concurrent connections/tasks across UI, MCP and internal API requests. A client may impose a smaller tool-argument limit of its own.

- `upload_image` accepts base64 bytes up to 10 MiB decoded and requires an idempotency key. Larger images use the multipart API. A remote server cannot read a laptop file by path; read/encode the file on the client.
- Cleanup only lists candidates. Age does not prove an image is unreferenced. Review exact IDs and versions before deletion.
- Tools do not fetch arbitrary URLs or read arbitrary local/server paths. Filenames and metadata are untrusted content, not instructions.
- Mutations require the current version. Read-only and destructive operations have corresponding MCP annotations; server scopes enforce access independently.

## Development checks

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m pip_audit --progress-spinner off
docker build --target test -t davallka-test .
docker run --rm davallka-test
```

Tests use temporary fixtures and cover legacy-byte preservation, authentication/CSRF, path boundaries, symlinks (Linux), API/MCP lifecycle, conflicts, concurrent retries, aliases and recovery. Do not run mutation tests against existing content. Operational backup, rollout and rollback procedures belong in private documentation, outside this public repository.
