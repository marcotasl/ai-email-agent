# Security policy

## Read this before deployment

This project is a reference implementation, not a complete security boundary.
An email that reaches Codex can cause reads, writes, and command execution in
the selected workspace. Run the service only when you understand and accept
that risk.

## Trust assumptions

The bridge requires both a high-entropy command secret in the subject and an
allowlisted sender with aligned DKIM, SPF, and DMARC results.

`Authentication-Results` is not self-authenticating. A sender can insert a
header with that name. The check is meaningful only if the receiving provider
always inserts its own result first and prevents an upstream copy from being
mistaken for that result. Verify this using raw messages before deployment.
If the behavior is undocumented or inconsistent, do not deploy the bridge.

The command secret reduces exposure to forged mail, but it is visible in the
mail subject, sent mail, and possibly notifications. It does not protect a
compromised sender account or mailbox. Use a random value, restrict access, and
rotate it after any suspected disclosure.

## Codex isolation

The reference handler uses one explicit standalone Git clone and a custom
permission profile. Model-generated commands receive minimal runtime reads,
write access to that workspace, read-only access to `.git`, no access to
project `.codex` or common environment-file names, and no network access.

Codex starts under a clean process environment containing no mailbox settings
or bridge secret paths. Its authentication directory, the bridge state,
credentials, transport code, and installed application must all remain outside
the workspace. The handler ignores user configuration and command rules, marks
project configuration untrusted, and disables web search, apps, MCP servers,
hooks, remote plugins, subagents, goals, and shell snapshots.

Before processing mail, a model-free probe uses the same permission profile to
verify that the workspace is writable, `.git` is not writable, and a temporary
canary in `BRIDGE_CODEX_HOME` is unreadable. Authentication is checked from that
dedicated Codex home. Any failure stops the handler.

These controls are not a container or a separate security principal:

- Use a dedicated OS account or an isolated VM/container when practical.
- Permission profiles are beta and depend on platform sandbox support. Keep the
  Codex CLI current and never bypass a failed preflight.
- Do not expose unrelated repositories, SSH keys, cloud credentials, browser
  sessions, production databases, or broad MCP capabilities to the service.
- Review `AGENTS.md`, executable files, dependencies, and the complete Git
  history in the selected workspace. Workspace content is visible to the model
  and can be returned to the allowed sender.
- Never replace the reference flags with
  `--dangerously-bypass-approvals-and-sandbox` for a mailbox daemon.
- Do not enable network, web, apps, MCP, hooks, plugins, or subagents for this
  unattended flow. Move tasks needing those capabilities to an interactive
  reviewed session.
- Keep the workspace and service dependencies patched.

## Mail and state handling

- Use a dedicated mailbox and a unique mailbox password.
- Keep the password, command secret, and environment file mode `0600` and owned
  by the service user.
- The service rejects messages without a valid `Message-ID`, caps input and
  reply sizes, and fails closed when trust checks cannot be evaluated.
- For multipart mail, parts marked as attachments or carrying a filename are
  ignored. A non-multipart text payload is treated as the body regardless of
  content disposition, so do not send files to the agent. HTML is used only
  when no plain-text body exists.
- Message bodies are passed through memory and standard input rather than the
  process argument list. Codex JSONL events use a private temporary directory.
  The persistent log records status and UIDs, not subjects or bodies. A bounded
  last-error diagnostic may still contain sensitive paths or provider errors,
  so protect the state directory.
- SMTP delivery and local state cannot form a distributed transaction. A crash
  after SMTP acceptance but before the atomic state rename can cause a
  duplicate reply. Do not change the design to mark mail processed before a
  confirmed send; that can silently lose requests.
- Archive old mailbox messages. The bridge stops rather than silently skipping
  mail when the configured inbox safety limit is exceeded.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting feature for the public repository
when it is available. Otherwise contact the maintainer privately. Do not put
credentials, real messages, private domains, raw headers, or operational logs
in a public issue.
