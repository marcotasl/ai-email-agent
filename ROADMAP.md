# Roadmap

AI Email Agent is an early-stage, security-focused reference implementation.
The roadmap favors verifiable trust boundaries and portability over adding
model autonomy.

## Current foundation

- Deterministic sender, command-secret, DKIM, SPF, and DMARC checks.
- Shell-owned SMTP delivery and atomic Message-ID dedupe.
- A least-privilege Codex permission profile with a fail-closed sandbox probe.
- Offline tests for accepted and rejected authentication and handler paths.
- A hardened user-level systemd service template.

## Near-term priorities

1. Document verified `Authentication-Results` behavior for multiple mail
   providers using synthetic or fully redacted examples.
2. Add SMTP STARTTLS as an explicit transport option without weakening TLS
   defaults.
3. Add mock IMAP/SMTP integration tests that exercise the complete transport
   boundary without contacting a live provider.
4. Publish a containerized deployment example with an equivalent
   least-privilege boundary.
5. Build a sandbox compatibility matrix across supported Linux environments.
6. Improve redacted operational diagnostics and recovery guidance.

## Contribution principles

- Security controls must remain testable and fail closed.
- New providers must not move authentication or delivery decisions into the
  model.
- Examples must use reserved domains, synthetic headers, and fictitious data.
- Network, MCP, app, hook, and plugin access remain out of scope for the
  unattended reference handler.

Open a feature request when you want to take ownership of a roadmap item. See
[CONTRIBUTING.md](CONTRIBUTING.md) for the review and privacy requirements.
