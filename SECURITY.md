# Security

## Reporting a vulnerability

Please don't open a public issue for a security problem. Use GitHub's private vulnerability reporting on this repository: open the **Security** tab, then **Report a vulnerability**.

## Scope

In scope: anything that makes Maxse store user data, send user data to an unintended destination, bypass the approval or safety policy, or run an action without the approval the policy requires. Phase 1 has no agent yet, so the current risks are logging and file writes.

Out of scope: a cloud model provider's own data retention, which Maxse can't control, and bugs in third-party tools Maxse invokes.

A full threat model (prompt injection, the kill switch, and the limits of what Maxse can protect against) arrives in phase 4.
