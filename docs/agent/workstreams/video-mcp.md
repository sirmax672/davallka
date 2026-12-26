# Video uploads over MCP

## Scope and resume reference

- Add MP4, MOV and WebM uploads up to 50 MiB decoded, with public URLs and recoverable management.
- Branch/worktree: `master`, primary checkout. Base `711b506`; implementation `5fb812ef7bcc01c147cb1686eef9771ffb045eb8`, dependency fix and release source `ad4ad88e5964c17cd7e3ea953c79e61d9ad8ae06`.
- PR/issue: none. Deployment details belong in private operational memory.

## Current state

- Follow-up `883cd6d52f35e55ccab094813a998e3ea9b24751` detects containers from file content rather than the supplied name. It also accepts MKV, AVI, MPEG, MPEG-TS, 3GP, Ogg, ASF/WMV and FLV. Windows passed all 51 tests, including uploads without extensions, range reads and recovery for representative containers.

- `upload_video` and `list_videos` use authenticated `/api/v1/videos`. Existing metadata, rename, path, delete and restore tools accept video IDs. Image listing and cleanup remain image-only.
- Videos use the existing catalog and immutable blobs. No schema change. Validation requires an actual video stream using ffprobe, a local format/protocol allowlist, bounded probing and timeout. The Docker image installs FFmpeg.
- Public video responses use their verified MIME type, inline disposition and conditional Range requests. Unsupported files remain attachments. Content is stored without transcoding, so browser codec support determines playback.
- HTTP MCP accepts 70 MiB requests to accommodate base64. MCP POST bodies are processed sequentially to bound large allocations. The configured file limit still applies if it is below 50 MiB.
- [MCP admission](mcp-admission.md) bounds slot waiting to one second and provides separate connection/task headroom for browser and internal API traffic.
- The release pins OpenTelemetry API 1.45.2, addressing the trace-context parser advisory found by dependency audit.

## Verified results

- Windows suite passed 47 tests. Video coverage includes three formats, exact 50 MiB MCP upload, retry, limit-plus-one rejection, invalid-content rejection, scopes, staging cleanup, listing, ranges, aliases and delete/restore.
- Linux passed 46 tests with the Chromium test skipped. Dependency audit found no known Python vulnerabilities after the OpenTelemetry patch.
- The final production-image candidate passed OAuth/PKCE, actual HTTP MCP upload of exactly 50 MiB, idempotent retry, video listing, byte-range retrieval, decoding over HTTP and the rename/path/delete/restore lifecycle. Peak sampled cgroup memory was 619,745,280 bytes within a 768 MiB limit.

## Next action

Implementation and release validation are complete. Clients need to refresh tool discovery to see `upload_video` and `list_videos`. Keep all operational release and preservation evidence in private memory.
