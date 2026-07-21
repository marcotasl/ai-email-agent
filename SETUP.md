# Setup

These instructions install one instance named `default` as a user service.
Use a dedicated Linux account when possible.

## 1. Install prerequisites

Install Python 3.10+, Bash, Git, `jq`, `flock`, `timeout`, `realpath`, `sync`,
OpenSSL, and Codex CLI 0.138.0 or newer. Confirm the CLI version:

```bash
codex --version
```

Do not copy another repository's `.git` directory, environment files, state,
or credentials into this project.

## 2. Install the code

The systemd template expects this exact location:

```bash
git clone <repository-url> "$HOME/.local/share/ai-email-agent"
cd "$HOME/.local/share/ai-email-agent"
chmod 700 agent_loop.sh triage.sh handlers/codex.sh
```

The repository that Codex will modify must be a different directory. Use a
standalone clone whose `.git` is a real directory; linked worktrees are rejected
because their Git metadata lives outside the sandbox boundary.

## 3. Create private configuration

```bash
install -d -m 700 "$HOME/.config/ai-email-agent"
install -d -m 700 "$HOME/.local/state/ai-email-agent/codex-home"
install -m 600 config/codex.env.example \
  "$HOME/.config/ai-email-agent/default.env"
install -m 600 /dev/null \
  "$HOME/.config/ai-email-agent/mail-password"

read -rsp 'Mailbox password: ' MAIL_PASSWORD
printf '%s' "$MAIL_PASSWORD" \
  > "$HOME/.config/ai-email-agent/mail-password"
unset MAIL_PASSWORD
printf '\n'

openssl rand -hex 32 \
  > "$HOME/.config/ai-email-agent/command-secret"
chmod 600 "$HOME/.config/ai-email-agent/command-secret"
```

Authenticate the CLI in the dedicated Codex home. This keeps its credentials
and saved threads separate from personal Codex configuration:

```bash
CODEX_AGENT_HOME="$HOME/.local/state/ai-email-agent/codex-home"
CODEX_HOME="$CODEX_AGENT_HOME" codex login
CODEX_HOME="$CODEX_AGENT_HOME" codex login status
unset CODEX_AGENT_HOME
```

Keep this Codex home dedicated to the service. The preflight rejects
`AGENTS.md`, `config.toml`, hooks, rules, skills, plugins, and prompt bundles in
that directory, and it rejects any configured MCP server.

The command secret must remain private. It is intentionally stored outside the
repository and must be 32-128 URL-safe characters.

## 4. Configure the instance

Edit `~/.config/ai-email-agent/default.env` and replace every placeholder.
All file, executable, and workspace paths must be absolute.

Important fields:

- `BRIDGE_ADDRESS`: the dedicated mailbox used by the agent.
- `BRIDGE_ALLOWED_SENDER`: the one bare sender address allowed to issue tasks.
- `BRIDGE_PASSWORD_FILE`: the private mailbox password file created above.
- `BRIDGE_COMMAND_SECRET_FILE`: the private command-secret file created above.
- `BRIDGE_WORKSPACE`: the root of one dedicated Git worktree, never a home
  directory or a subdirectory of a broader repository. It must be a standalone
  clone and must not overlap the application, state, credentials, or Codex home.
- `BRIDGE_CODEX_BIN`: the absolute path printed by `command -v codex`.
- `BRIDGE_CODEX_HOME`: the private mode-`0700` directory used for the dedicated
  Codex login. It must be outside and disjoint from `BRIDGE_WORKSPACE`.
- `BRIDGE_AUTH_SERVER_REGEX`: a Python regular expression that must fully match
  the receiving server's `authserv-id` in the first `Authentication-Results`
  header.
- `BRIDGE_DKIM_DOMAIN`, `BRIDGE_SPF_MAILFROM`, and `BRIDGE_DMARC_DOMAIN`: the
  aligned values produced for the allowed sender.
- `CODEX_MODEL` and `CODEX_REASONING_EFFORT`: optional. Leave them commented to
  use the signed-in Codex account's supported defaults.

`EnvironmentFile` is parsed by systemd, not by a shell. Do not use `~`,
`$HOME`, command substitution, or shell-style variable expansion in it.

The password loader rejects symlinks, non-regular files, files owned by another
user, and files readable by group or others. The handler also rejects secrets,
state, the Codex home, its own installed code, or the Codex executable when they
overlap the selected workspace.

## 5. Verify the mail trust boundary

Before enabling any model execution, send a harmless message from the allowed
sender and inspect its raw source in the dedicated mailbox.

Confirm all of the following:

1. Your receiving provider adds its own `Authentication-Results` header before
   any copy supplied by the sender.
2. The first header's `authserv-id` matches `BRIDGE_AUTH_SERVER_REGEX`.
3. DKIM, SPF, and DMARC are `pass` and contain the exact configured identities.
4. A spoofed or forwarded message does not produce the same aligned result.

If you cannot establish those properties for your provider, do not run this
bridge. The command secret is defense in depth, not a replacement for a
trustworthy receiving path.

## 6. Run offline checks

```bash
python3 -m py_compile mail_api.py
python3 -m unittest discover -s tests -v
bash -n agent_loop.sh triage.sh handlers/codex.sh
systemd-analyze verify systemd/ai-email-agent@.service

git -C /absolute/path/to/your/workspace rev-parse --is-inside-work-tree
test -d /absolute/path/to/your/workspace/.git
```

The handler performs the full model-free Codex sandbox and login preflight when
systemd starts it. It will not poll the mailbox if that preflight fails.

## 7. Enable the service

```bash
install -d -m 700 "$HOME/.config/systemd/user"
install -m 644 systemd/ai-email-agent@.service \
  "$HOME/.config/systemd/user/ai-email-agent@.service"
systemctl --user daemon-reload
systemctl --user enable --now ai-email-agent@default
systemctl --user status ai-email-agent@default
```

The service will not enter its polling loop unless the secret-file checks and
the Codex/workspace preflight both pass.

Follow logs without printing message bodies or the command secret:

```bash
journalctl --user -u ai-email-agent@default -f
```

Send a task with this subject format:

```text
[YOUR_COMMAND_SECRET] Describe the task
```

## Operations

```bash
systemctl --user restart ai-email-agent@default
systemctl --user disable --now ai-email-agent@default
systemctl --user reset-failed ai-email-agent@default
```

Runtime state is stored under
`$XDG_STATE_HOME/ai-email-agent/default`, or
`$HOME/.local/state/ai-email-agent/default` when `XDG_STATE_HOME` is unset.
It can contain Message-IDs and diagnostics and must remain private.
