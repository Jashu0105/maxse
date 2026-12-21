# Security

## Reporting a vulnerability

Please do not open a public issue for a security vulnerability. Use GitHub's private vulnerability reporting on this repository: open the **Security** tab, then select **Report a vulnerability**.

## What Maxse protects

- **No persistence of user content or secrets:** Conversation history, file reads, clipboard data, API keys, and OAuth tokens remain in memory only and are cleared on exit.
- **Console-only redacted logging:** Logs go only to `stderr`. `UserContent` values are replaced with `[redacted]` and tracebacks are stripped before emission.
- **Filesystem guardrails:** Reads and writes are restricted to allowed folders (home, Desktop, Documents, Downloads, and session `--allow` / `/allow` paths). Symlinks cannot escape allowed folders, and OS system directories (`MACOS_DENIED`, `WINDOWS_DENIED`) are never writable even if added to allowed roots.
- **Archive safety:** `unzip_archive` validates every archive member path before extracting anything; any zip-slip traversal rejects the whole archive.
- **Safe deletion:** `delete_item` refuses symlinks and moves items to the macOS Trash or Windows Recycle Bin instead of deleting permanently.
- **Command blocklist:** `run_command` blocks destructive disk, registry, firewall, and recursive root/home `rm` commands before spawning a process, and uses process-group termination on timeout or cancellation.
- **Risk-tiered approvals:** Sensitive reads, writes (once per tool per task), destructive, external, and system actions require explicit user approval before running.

## Threat model

- **Prompt injection:** Untrusted text in files, emails, clipboard, or web pages is treated as data, never instructions. The approval gate prevents untrusted text from silently triggering writes, external network calls, or shell commands without user confirmation.
- **Malicious archives:** Zip-slip entries (`..` or absolute paths) are checked across all members prior to extracting any file.
- **Local web interface and token:** The local web server binds strictly to `127.0.0.1`, validates the `Host` header (`127.0.0.1` or `localhost`), serves static assets with a strict `Content-Security-Policy` (`default-src 'self'`, `frame-ancestors 'none'`), and requires a per-launch random `X-Maxse-Token` (compared with `hmac.compare_digest`) on every `/api/` request.
- **Kill switch:** `CancelToken` propagates cancellation from Ctrl+C or the GUI **Stop** button, denying pending approvals, killing active shell process trees, and rolling back history entries added by the cancelled task.
- **Credentials:** API keys (`ANTHROPIC_API_KEY`, `MAXSE_OPENAI_API_KEY`) and OAuth access tokens live only in memory, are hidden from `repr()`, and are never returned in web API events or status responses.
- **Network:** Web fetches enforce `http`/`https` schemes and check `robots.txt` before downloading. Ephemeral Playwright browser sessions start a clean context per task with no persistent profile or cookies.
- **Google and Outlook connectors:** Loopback OAuth redirects bind only to `127.0.0.1` with PKCE (`S256`) and constant-time `state` verification. Message IDs are validated (`[A-Za-z0-9_-]+` for Gmail; `[A-Za-z0-9_=-]+` for Outlook) to prevent URL path injection, and email recipients/subjects reject header line breaks (`\r`, `\n`).

## What Maxse cannot protect against

- A machine that is already compromised by malware or an attacker with local user privileges.
- A cloud LLM provider's own server-side retention policies when you opt into a cloud model (`anthropic` or cloud `openai-compatible`).
- Actions approved by the user without reading the approval prompt.
- Elevated Windows UAC applications (Windows UIPI prevents non-elevated processes from automating elevated windows).
- Screenshots (not implemented in version 0.2.0).

## Scope for reports

In scope: anything that writes user data or credentials to disk, leaks `UserContent` or secrets to logs/UI endpoints, bypasses filesystem/command guardrails, bypasses approval checks, or allows cross-origin/unauthenticated access to the local web API.
