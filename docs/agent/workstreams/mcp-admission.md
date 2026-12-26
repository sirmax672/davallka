# MCP admission and browser capacity

## Scope and resume reference

- Keep browser and health requests responsive during concurrent MCP traffic.
- Branch/worktree: `master`, primary checkout; base `14cc552`.
- Implementation/resume commit: `239bf674658a4220d086d18c038345b20b720649`. PR/issue: none.
- Follow-up `65664070a1f77588983942714382556f0bca83ed` adds a 120-second deadline for the active POST and returns HTTP 504 if the response has not started. Regression coverage verifies that the next POST can acquire the slot after a timeout.

## Current state

- The container's Uvicorn connection/task limit is 64. It covers browser, MCP and internal API traffic, so it needs headroom beyond the eight WSGI worker threads.
- Only one MCP POST body is processed at a time, preserving the validated memory bound for 50 MiB video uploads. A request waiting over one second for that slot receives HTTP 503 with `Retry-After: 1` and a JSON-RPC error. Cancelled or timed-out waiters do not retain the slot.
- Existing storage, authentication and media contracts are retained. Operational incident and recovery facts belong in private memory.

## Verification

- Windows passed 48 tests; Linux passed 47 with Chromium skipped.
- The new regression holds an MCP request, starts ten waiting requests and checks health responsiveness, bounded rejection, retry headers and subsequent slot reuse.
- The production-image candidate held eight live MCP SSE streams while all 30 parallel browser/health/static requests returned 200. Ten waiting MCP requests received bounded 503 responses with retry headers, and the slot was reusable after disconnecting the active request.
- The same candidate completed OAuth/PKCE and a real 50 MiB video upload, idempotent retry, ranges, decoding and the asset mutation/recovery lifecycle. Sampled peak memory was 624,230,400 bytes within a 768 MiB limit.

## Next action

Implementation and candidate verification are complete. Keep host-specific rollout details in private memory.
