# AI Email Agent

[![CI](https://github.com/marcotasl/ai-email-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/marcotasl/ai-email-agent/actions/workflows/ci.yml)
[![GitHub release](https://img.shields.io/github/v/release/marcotasl/ai-email-agent)](https://github.com/marcotasl/ai-email-agent/releases)

A security-conscious, Codex-first reference implementation for receiving a
task by email, running it in one Git workspace, and replying in the same
thread.

> **Security-sensitive software:** an email-triggered coding agent is a remote
> command-execution surface. Use a dedicated mailbox, an isolated OS account
> and workspace, and the least privilege possible. Read
> [SECURITY.md](SECURITY.md) before enabling the service.

## What it does

```text
dedicated mailbox
       |
       v
IMAP -> deterministic triage -> Codex in one Git workspace
                                  |
                                  v
                          final response body
                                  |
                                  v
SMTP reply -> atomic Message-ID dedupe state
```

The model never decides whether a message is trusted, never sends mail, and
never writes dedupe state. Those operations remain in deterministic Python and
shell code.

This edition includes one provider handler, Codex CLI. The transport and loop
are provider-oriented so additional handlers can be added without moving mail
authentication or delivery into the model.

The project is an early-stage reference implementation seeking deployment
feedback and contributors. See the [roadmap](ROADMAP.md) before proposing a
new capability.

## Defense in depth

A message must pass every check below:

1. It is in a dedicated IMAP mailbox.
2. It has exactly one `From` address matching `BRIDGE_ALLOWED_SENDER`.
3. It has a valid, non-empty `Message-ID`.
4. Its subject contains the high-entropy command secret.
5. The first `Authentication-Results` header matches the configured receiving
   server and aligned DKIM, SPF, and DMARC identities.
6. It does not contain the bridge's anti-loop header.

The handler repeats the check immediately before running Codex, and
`mail_api.py reply` repeats it again before opening SMTP.

The Codex handler:

- requires an explicit standalone Git clone and passes it with `--cd`;
- applies a custom least-privilege permission profile: runtime files are
  readable, the selected workspace is writable, `.git` is read-only, and
  network access is disabled;
- sets the non-interactive approval policy to `never`;
- starts Codex with a clean environment that does not contain mailbox settings
  or bridge secret paths;
- marks project configuration untrusted, ignores user config and command rules,
  disables web search, apps, MCP servers, hooks, plugins, and subagents;
- keeps Codex authentication in a private directory outside the workspace;
- never enables the unrestricted approval/sandbox bypass;
- applies configurable timeouts;
- keeps JSONL events in a private temporary directory; and
- pipes prompts over standard input instead of exposing message text in the
  process argument list.

Before every handler run, a model-free sandbox probe confirms that the
workspace is writable, `.git` is not writable, and a canary inside the Codex
authentication directory cannot be read. The systemd unit also performs mail
credential and handler preflights before starting the polling loop.

See the official [Codex CLI documentation](https://developers.openai.com/codex/cli/)
for installation and current command behavior.

## Important limitations

- `Authentication-Results` is trustworthy only when the receiving mail
  provider removes or places untrusted upstream copies behind its own result.
  You must verify this behavior from raw messages. The command secret is a
  required second control because the generic bridge cannot prove who inserted
  an email header.
- The command secret appears in the email subject and may be visible in mail
  storage and notifications. Treat it like a password, never paste it into an
  issue, and rotate it if exposed.
- Delivery is intentionally **at least once**. The state update is atomic after
  SMTP succeeds, but a process crash or ambiguous network failure after SMTP
  acceptance can produce a duplicate reply. The bridge prefers a duplicate to
  silently losing a request.
- Only inline `text/plain`, with `text/html` as a fallback, is sent to Codex.
  Attachments are ignored.
- The reference transport uses implicit TLS for IMAP and SMTP. Providers that
  require SMTP STARTTLS need a transport change.
- Codex permission profiles are currently beta. The bridge fails closed when
  its sandbox probe does not work, but this is still not a substitute for a
  dedicated OS account or isolated VM/container.
- The model can read and change non-denied files in the selected workspace and
  can include workspace content in its reply to the allowed sender. Never use a
  home directory, deployment directory, linked worktree, or collection of
  unrelated repositories as the workspace.
- The reference intentionally disables network, web search, apps, MCP, hooks,
  plugins, and subagents. Use an interactive, reviewed workflow for tasks that
  require those capabilities.

## Requirements

- Linux with Python 3.10+
- Bash, Git, `jq`, `flock`, `timeout`, `realpath`, and `sync`
- An IMAP/SMTP mailbox using implicit TLS
- Codex CLI 0.138.0 or newer, signed in under a dedicated `CODEX_HOME`
- A Linux host on which the Codex sandbox probe succeeds
- A user systemd session for the optional always-on service

## Repository layout

| Path | Purpose |
| --- | --- |
| `mail_api.py` | IMAP/SMTP, authentication checks, MIME reply, and signature |
| `triage.sh` | Deterministic allowlist, trust, and dedupe filtering |
| `agent_loop.sh` | Polling and single-instance lock |
| `handlers/codex.sh` | Safe Codex invocation and shell-owned send/dedupe |
| `config/codex.env.example` | Placeholder-only systemd environment template |
| `systemd/ai-email-agent@.service` | User-service template for isolated instances |
| `docs/ARCHITECTURE.md` | Processing sequence and explicit trust boundaries |
| `scripts/check.sh` | Complete offline verification used locally and in CI |
| `tests/` | Offline tests; no live mail or model calls |

## Getting started

Follow [SETUP.md](SETUP.md). In normal use, send a subject in this form:

```text
[YOUR_COMMAND_SECRET] Describe the task
```

Replies keep the token in the thread subject so follow-up messages continue to
authenticate. The token is removed before the subject is sent to Codex and is
never written to the agent log.

## Local verification

```bash
./scripts/check.sh
```

Read [CONTRIBUTING.md](CONTRIBUTING.md) before proposing changes. Maintainers
preparing a clean-room public fork should complete
[PUBLICATION_CHECKLIST.md](PUBLICATION_CHECKLIST.md) before publishing it.

Project history is recorded in [CHANGELOG.md](CHANGELOG.md). Focused feature
requests and safe bug reports are welcome through the repository's issue forms.

## License

This project is available under the [MIT License](LICENSE).
