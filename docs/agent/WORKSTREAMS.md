# Development workstreams

| Task | Branch / worktree | Status | Owner | PR / issue | Card |
| --- | --- | --- | --- | --- | --- |
| Hardening and image MCP design | `master`, primary checkout; implementation `ec2ffd18630740b186981c37e456d28752b42897` | Complete; stdio and remote OAuth MCP validated | Codex | None | [hardening-and-mcp](workstreams/hardening-and-mcp.md) |
| Optional OIDC admin authentication | `master`, primary checkout; implementation `c92e533` | Code and release build complete; provider activation requires an authorized provider and protected configuration | Codex | None | [authentication-modes](workstreams/authentication-modes.md) |
| Account, settings and file manager UI | `master`, primary checkout; latest UI change `34d4c88f4360ba4431337c52e48405ac082cb6df` | Complete; Settings appears only in the account menu | Codex | None | [account-file-ui](workstreams/account-file-ui.md) |
| MCP consent callback | `master`, primary checkout; implementation `d137cfcb67ee95a46409aa551f630a322e51ccd8` | Complete; cross-origin callback and OAuth regression checks passed | Codex | None | [mcp-consent-callback](workstreams/mcp-consent-callback.md) |
| Video MCP uploads | `master`, primary checkout; release source `ad4ad88e5964c17cd7e3ea953c79e61d9ad8ae06` | Complete; 50 MiB HTTP/OAuth and recovery lifecycle verified | Codex | None | [video-mcp](workstreams/video-mcp.md) |
| MCP admission and UI capacity | `master`, primary checkout; implementation `239bf674658a4220d086d18c038345b20b720649` | Complete; browser capacity, bounded waiting and video upload verified | Codex | None | [mcp-admission](workstreams/mcp-admission.md) |
| Static asset delivery and MCP continuity | `master`, primary checkout; implementation `fb4a3e6` | Complete; both delivery modes verified in isolated containers | Codex | None | [static-asset-delivery](workstreams/static-asset-delivery.md) |
