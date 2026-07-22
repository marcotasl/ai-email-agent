# AI Email Agent

[![CI](https://github.com/marcotasl/ai-email-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/marcotasl/ai-email-agent/actions/workflows/ci.yml)
[![GitHub release](https://img.shields.io/github/v/release/marcotasl/ai-email-agent)](https://github.com/marcotasl/ai-email-agent/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Platform: Linux](https://img.shields.io/badge/platform-Linux-lightgrey.svg)](#requirements)

Send a repository task from a trusted mailbox, let Codex work inside one
selected Git workspace, and receive the result in the same email thread.

AI Email Agent is a security-conscious, Codex-first reference implementation.
It deliberately keeps mail authentication, delivery, deduplication, and
credentials outside the model. The model receives only the authenticated task
and returns a response body; deterministic Python and shell code own the rest.

> [!WARNING]
> An email-triggered coding agent is a remote command-execution surface. Use a
> dedicated mailbox, a dedicated OS account or isolated VM/container, and the
> least privilege possible. Read [SECURITY.md](SECURITY.md) before deployment.

The project is an early-stage reference implementation seeking deployment
feedback and contributors. The current public release is
[v0.1.0](https://github.com/marcotasl/ai-email-agent/releases/tag/v0.1.0).

[Setup](SETUP.md) · [Security](SECURITY.md) ·
[Architecture](docs/ARCHITECTURE.md) · [Roadmap](ROADMAP.md) ·
[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

## Contents

- [Why this project](#why-this-project)
- [How it works](#how-it-works)
- [Security model](#security-model)
- [Features](#features)
- [Is this a good fit?](#is-this-a-good-fit)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Sending a task](#sending-a-task)
- [Configuration map](#configuration-map)
- [Message lifecycle and retries](#message-lifecycle-and-retries)
- [Operations](#operations)
- [Important limitations](#important-limitations)
- [Repository layout](#repository-layout)
- [Development and community](#development-and-community)

## Why this project

Email is a convenient way to reach an agent when a terminal is unavailable,
but it is also hostile input arriving from the network. A model should not be
asked to decide whether that input is authorized or whether a reply was safely
delivered.

This project separates those responsibilities:

| Deterministic control plane | Model execution |
| --- | --- |
| Reads the dedicated mailbox over IMAP | Receives the subject with its secret removed and the extracted body; both remain untrusted task content |
| Verifies sender, secret, Message-ID, DKIM, SPF, and DMARC | Runs from the selected Git workspace with write access limited to that workspace |
| Applies anti-loop and dedupe checks | Produces only the final response body |
| Revalidates the message before delivery | Has no mailbox credentials or SMTP authority |
| Sends the reply and records delivery state | Cannot decide that a message is trusted |

The design grew out of an operational private workflow. This public edition
was rebuilt through a clean-room publication process with generalized
configuration, synthetic fixtures, and no private deployment history,
credentials, messages, or infrastructure details.

The result is intentionally narrow: one trusted sender, one dedicated mailbox,
one standalone Git worktree, and one persisted Codex conversation identifier
per service instance, resumed when available.

## How it works

```mermaid
flowchart LR
    A[Allowed sender] --> B[Dedicated mailbox]
    B --> C[Read-only IMAP fetch]
    C --> D{Deterministic trust gates}
    D -->|Rejected| E[Ignore and log status]
    D -->|Accepted| F[Revalidate and run sandbox preflight]
    F --> G[Codex in one Git workspace]
    G --> H[Re-fetch and revalidate]
    H --> I[SMTP reply in the same thread]
    I --> J[Atomic Message-ID dedupe]
```

Nothing reaches Codex until the message passes deterministic checks. The
command secret is removed from the subject before the subject is sent to the
model. For multipart mail, attachment and named MIME parts are ignored. Quoted
or forwarded content is explicitly treated as untrusted data in the reference
prompt.

### Why these guarantees exist

- **Model-free triage:** the same message and configuration produce the same
  trust decision. A model cannot misclassify a message and silently authorize
  it.
- **Shell-owned delivery:** Codex cannot send email or mark work complete. The
  wrapper revalidates the original message and owns SMTP.
- **Reply before dedupe:** Message-IDs are persisted only after SMTP reports
  success. A failure is retried instead of silently losing the task.
- **Fail-closed preflight:** a model-free probe verifies that the workspace is
  writable, `.git` is not writable, and the dedicated Codex home is unreadable
  before pending mail is processed.
- **Bounded private data:** prompts travel over standard input, transient Codex
  events stay in a private temporary directory, and persistent logs omit
  subjects and message bodies.

See [the architecture document](docs/ARCHITECTURE.md) for the processing
sequence and explicit trust boundaries.

## Security model

### Mail trust gates

A message must pass every check below:

1. It is present in a dedicated IMAP mailbox.
2. It has exactly one `From` address matching `BRIDGE_ALLOWED_SENDER`.
3. It has one valid, non-empty `Message-ID`.
4. After any standard `Re:`, `Fw:`, or `Fwd:` prefixes, its subject begins with
   the high-entropy command secret.
5. The first `Authentication-Results` header matches the configured receiving
   server and contains aligned DKIM, SPF, and DMARC passes.
6. It does not contain the bridge's anti-loop header.

The handler repeats the trust check before invoking Codex, and
`mail_api.py reply` re-fetches and validates the message again before opening
SMTP.

### Codex execution boundary

| Control | Reference behavior |
| --- | --- |
| Workspace | Requires the configured path to be the root of a standalone Git worktree with a real `.git` directory; the operator must dedicate it to this service |
| Filesystem | Workspace files are writable; `.git` is read-only; project `.codex` and common environment files are denied |
| Network | Disabled in the Codex permission profile |
| Integrations | Web search, apps, MCP servers, hooks, remote plugins, goals, memories, and subagents are disabled; the dedicated home may not contain plugin configuration |
| Environment | Starts from a clean environment without mailbox settings or secret paths |
| Authentication | Uses a private, dedicated `CODEX_HOME` outside the workspace |
| Approval | Non-interactive approval policy is `never`; unrestricted bypass flags are never used |
| Verification | Checks sandbox boundaries, Codex login, and the absence of MCP servers before processing mail |

The reference prompt tells Codex not to perform destructive or irreversible
actions without interactive confirmation. Treat that as behavioral guidance,
not as a security boundary. OS-level isolation remains strongly recommended.

## Features

- Deterministic IMAP triage and SMTP delivery using the Python standard library.
- Aligned DKIM, SPF, and DMARC verification plus a high-entropy command secret.
- Configurable polling loop with a non-blocking single-instance lock.
- Persisted Codex thread ID per service instance, with bootstrap, resume, and
  missing-thread recovery.
- Custom least-privilege Codex permission profile and model-free sandbox probe.
- Text and HTML replies with normal email threading and an optional inline PNG
  signature icon.
- Atomic, post-delivery Message-ID dedupe with at-least-once semantics.
- Bounded message, body, reply, inbox, network, mail, and model execution limits.
- Optional hardened user-level systemd service template.
- Offline regression tests with no live mailbox or model calls.

The transport and loop are provider-oriented. Additional model handlers can be
added without moving authentication, delivery, or dedupe decisions into the
model.

## Is this a good fit?

Use this reference when you can dedicate:

- one mailbox to the agent;
- one allowlisted sender to issue tasks;
- one standalone Git worktree with a real `.git` directory as the complete
  model workspace;
- one private Codex home and one private state directory; and
- a Linux account or isolated environment with no unrelated secrets.

Do not use it as-is when you need:

- multiple untrusted users or tenant isolation;
- arbitrary attachments or rich document ingestion;
- network, web, apps, MCP servers, remote plugins, hooks, or subagents;
- access to unrelated repositories or production credentials;
- guaranteed exactly-once delivery; or
- unattended destructive or irreversible actions.

Those use cases need a reviewed architecture with stronger isolation and an
explicit authorization model.

## Requirements

- Linux with Python 3.10+
- Bash, Git, `jq`, `flock`, `timeout`, `realpath`, and `sync`
- OpenSSL for secret generation
- An IMAP/SMTP mailbox using implicit TLS
- Codex CLI 0.138.0 or newer, signed in under a dedicated `CODEX_HOME`
- A Linux host on which the Codex sandbox probe succeeds
- A user systemd session for the optional service

See the official [Codex CLI documentation](https://developers.openai.com/codex/cli/)
for installation and current command behavior.

## Quick start

Clone the public repository and run the complete offline verification:

```bash
git clone https://github.com/marcotasl/ai-email-agent.git
cd ai-email-agent
./scripts/check.sh
```

Then follow [SETUP.md](SETUP.md) to:

1. create private password, command-secret, state, and Codex-home paths;
2. authenticate Codex in its dedicated home;
3. copy and complete `config/codex.env.example`;
4. verify the receiving provider's raw `Authentication-Results` behavior;
5. run the live preflight; and
6. install and enable the systemd user service.

Do not skip the raw-header verification. A syntactically valid
`Authentication-Results` header is not proof that the receiving provider added
or trusts it.

## Sending a task

Send from the one configured sender to the dedicated agent mailbox. Use the
command secret at the start of the subject:

```text
To: agent@example.com
Subject: [YOUR_COMMAND_SECRET] Run the test suite and summarize failures

Do not change files. Report the first actionable failure and its location.
```

The agent strips `[YOUR_COMMAND_SECRET]` before Codex sees the subject, works in
the configured repository, and replies to the same email thread. To continue,
reply normally in that thread; the secret remains in the preserved subject.

The reference handler stores one Codex thread ID per service instance and
resumes it when available. A missing or invalid remote thread is replaced with
a new one. Run separate instances when tasks must not share conversation
context.

For multipart mail, only inline `text/plain` content is used, with `text/html`
as a fallback when no plain-text body exists; attachment and named MIME parts
are ignored. A non-multipart text payload is treated as the body regardless of
its content disposition, so do not send files to the agent. The reference
prompt requests an English response body.

## Configuration map

Copy `config/codex.env.example` to the private path documented in
[SETUP.md](SETUP.md). All path values parsed by systemd must be absolute; do
not use `~`, `$HOME`, command substitution, or shell expansion in them.

| Area | Key settings | Purpose |
| --- | --- | --- |
| Mailbox | `BRIDGE_ADDRESS`, `BRIDGE_ALLOWED_SENDER`, `BRIDGE_PASSWORD_FILE` | Dedicated identity, sole authorized sender, and private password file |
| Transport | `BRIDGE_IMAP_HOST`, `BRIDGE_IMAP_PORT`, `BRIDGE_SMTP_HOST`, `BRIDGE_SMTP_PORT` | Implicit-TLS mail endpoints |
| Trust | `BRIDGE_COMMAND_SECRET_FILE`, `BRIDGE_AUTH_SERVER_REGEX`, `BRIDGE_DKIM_DOMAIN`, `BRIDGE_SPF_MAILFROM`, `BRIDGE_DMARC_DOMAIN` | Deterministic authorization and alignment checks |
| Workspace | `BRIDGE_WORKSPACE`, `BRIDGE_CODEX_BIN`, `BRIDGE_CODEX_HOME` | Isolated repository and dedicated Codex installation context |
| Model | `CODEX_MODEL`, `CODEX_REASONING_EFFORT` | Optional overrides; omit them to use supported account defaults |
| Limits | `BRIDGE_NET_TIMEOUT`, `BRIDGE_MAIL_TIMEOUT_SECS`, `BRIDGE_CODEX_TIMEOUT_SECS`, `BRIDGE_MAX_*` | Bound network work, model work, inbox size, and content size |
| Reply | `BRIDGE_HEADER`, `BRIDGE_SIGNATURE_NAME`, `BRIDGE_SIGNATURE_ORGANIZATION`, `BRIDGE_ICON_PATH` | Anti-loop marker and optional branded signature |

Secrets and runtime state must remain outside the application directory and the
Codex workspace. Service preflight and the mail and handler checks reject
unsafe ownership, permissions, symlinks, relative paths, and overlapping
directories.

## Message lifecycle and retries

Each polling tick follows the same sequence:

1. Acquire a non-blocking lock. If another polling tick still holds it, skip the
   current tick instead of starting overlapping work.
2. Read mailbox Message-IDs over IMAP without marking messages read.
3. Skip already delivered IDs and evaluate every unknown message with the
   deterministic trust gates.
4. Run the Codex login and sandbox preflight before processing pending work.
5. Re-fetch and revalidate each pending message, then invoke Codex through
   standard input.
6. Re-fetch and revalidate again, send the reply over SMTP, and obtain its new
   Message-ID.
7. Atomically persist the inbound and outbound Message-IDs only after delivery
   succeeds.

| Event | Result |
| --- | --- |
| No pending mail | No model call; the loop waits for the next tick |
| Untrusted message | Ignored and logged without exposing its body |
| Existing polling tick holds the lock | Current tick is skipped |
| Codex timeout or failure | No reply and no dedupe update; task remains retryable |
| SMTP failure | No dedupe update; task remains retryable |
| Crash after SMTP accepts the reply | A later retry can send a duplicate reply |

SMTP and local storage cannot form one transaction. The design therefore
chooses at-least-once delivery over silently losing a request.

## Operations

For the default instance:

```bash
systemctl --user status ai-email-agent@default
journalctl --user -u ai-email-agent@default -f
systemctl --user restart ai-email-agent@default
systemctl --user stop ai-email-agent@default
systemctl --user start ai-email-agent@default
```

If systemd rate-limits repeated failures, inspect the cause before resetting it:

```bash
systemctl --user reset-failed ai-email-agent@default
systemctl --user start ai-email-agent@default
```

Runtime state lives under `$XDG_STATE_HOME/ai-email-agent/default`, or
`$HOME/.local/state/ai-email-agent/default` when `XDG_STATE_HOME` is unset.

| State file | Contents |
| --- | --- |
| `agent.log` | Operational statuses and UIDs; no subjects or bodies |
| `processed-ids` | Inbound and outbound Message-IDs recorded after delivery |
| `triage.out` | Current pending UID and Message-ID pairs, or `NO_MAIL` |
| `codex-thread-id` | Persistent Codex conversation identifier |
| `codex-last-error.log` | Bounded last diagnostic; may contain sensitive paths or provider errors |

Protect the entire state directory. Useful log states include `NO_MAIL`,
`PENDING`, `PROCESSED`, `IGNORED`, `SKIP`, and `ERROR`.

To disable the service:

```bash
systemctl --user disable --now ai-email-agent@default
```

See [SETUP.md](SETUP.md#operations) for the full operational notes.

## Important limitations

- `Authentication-Results` is trustworthy only when the receiving provider
  removes or places untrusted upstream copies behind its own result. You must
  verify this behavior from raw messages.
- The command secret appears in the email subject and may be visible in mail
  storage and notifications. Treat it like a password and rotate it after any
  suspected disclosure.
- Delivery is intentionally **at least once**. An ambiguous failure after SMTP
  acceptance can produce a duplicate reply.
- Multipart attachment and named MIME parts are ignored, but a non-multipart
  text payload is treated as the message body regardless of content
  disposition. Do not send files to the agent.
- The reference transport uses implicit TLS for IMAP and SMTP. Providers that
  require SMTP STARTTLS need a transport change.
- Codex permission profiles are beta. A successful preflight is defense in
  depth, not a substitute for a dedicated OS account or isolated VM/container.
- The model can read and change non-denied files in the selected workspace and
  can include workspace content in its reply to the allowed sender.
- The reference disables network, web search, apps, MCP, hooks, remote plugins,
  goals, memories, and subagents. It also rejects plugin configuration in the
  dedicated Codex home. Use an interactive, reviewed workflow when a task needs
  those capabilities.
- One service instance has one allowed sender, one workspace, and one persisted
  Codex thread ID, which is resumed when available. It is not a multi-user
  service.

## Repository layout

| Path | Purpose |
| --- | --- |
| `mail_api.py` | IMAP/SMTP, authentication checks, MIME reply, and signature |
| `triage.sh` | Deterministic allowlist, trust, and dedupe filtering |
| `agent_loop.sh` | Polling loop and single-instance lock |
| `handlers/codex.sh` | Safe Codex invocation and shell-owned delivery/dedupe |
| `config/codex.env.example` | Placeholder-only systemd environment template |
| `systemd/ai-email-agent@.service` | User-service template for isolated instances |
| `docs/ARCHITECTURE.md` | Processing sequence and explicit trust boundaries |
| `SECURITY.md` | Threat assumptions, deployment warnings, and vulnerability reporting |
| `SETUP.md` | Complete installation, trust verification, and operations guide |
| `ROADMAP.md` | Prioritized improvements and contribution principles |
| `scripts/check.sh` | Complete offline verification used locally and in CI |
| `tests/` | Offline regression tests; no live mail or model calls |

## Development and community

Run the same verification used by CI:

```bash
./scripts/check.sh
```

Security-sensitive changes should include both accepted and rejected regression
cases. Examples must use reserved domains, synthetic messages, and fictitious
data.

- Read [CONTRIBUTING.md](CONTRIBUTING.md) before proposing a change.
- Check [ROADMAP.md](ROADMAP.md) for focused contribution opportunities.
- Review [CHANGELOG.md](CHANGELOG.md) for release history.
- Use the repository's private vulnerability reporting flow for security bugs;
  never put credentials, real messages, raw headers, or operational data in a
  public issue.
- Maintainers preparing a clean-room public fork should follow
  [PUBLICATION_CHECKLIST.md](PUBLICATION_CHECKLIST.md).

## License

AI Email Agent is available under the [MIT License](LICENSE).
