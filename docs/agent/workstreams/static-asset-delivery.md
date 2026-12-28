# Static asset delivery and MCP continuity

- `master`, primary checkout. Implementation and resume commit `fb4a3e61e5f7e2bc3ae7a257f665ac371fcbbeec`. No PR or issue.
- Application delivery remains the default. External static delivery has a separate publication directory and a path-aware base URL. Published URLs survive moves and renames. Existing cached copies can remain readable until expiration after deletion.
- In application mode, cache behavior is configurable globally and per asset. External static delivery delegates cache headers and range handling to the web server. The example uses a five-day TTL.
- MCP admission gives small requests four slots alongside one large request. Hybrid authentication retains local login. Transient OIDC failures return HTTP 503, preserve OAuth credentials and leave revocation enforcement active.
- Windows suite: 54 passed. Focused Linux container tests verified storage, caching, admission and OAuth refresh after a simulated provider outage. Separate containers verified both delivery modes, real Nginx cache headers and byte ranges, OAuth/PKCE, 50 MiB upload, idempotent retry, and delete/restore. Deployment details are maintained separately.
