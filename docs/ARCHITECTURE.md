# Architecture and trust boundaries

AI Email Agent separates deterministic mail controls from model-driven work.
The model receives only the authenticated subject and new message body; it does
not receive mailbox credentials, the command secret, raw authentication
headers, SMTP authority, or dedupe state.

## Processing sequence

```mermaid
sequenceDiagram
    participant Sender as Allowed sender
    participant Mailbox as Dedicated mailbox
    participant Bridge as Deterministic bridge
    participant Codex as Sandboxed Codex CLI
    participant State as Private state

    Sender->>Mailbox: Signed message + command secret
    Bridge->>Mailbox: Fetch over implicit TLS
    Bridge->>Bridge: Validate From, Message-ID, secret, DKIM/SPF/DMARC
    Bridge->>Codex: Subject without secret + new body via stdin
    Codex-->>Bridge: Final response body
    Bridge->>Mailbox: SMTP reply with anti-loop header
    Bridge->>State: Atomically record inbound and outbound Message-IDs
```

## Boundaries

### Mail boundary

`mail_api.py` owns IMAP and SMTP. It accepts a message only when the sender,
command secret, first trusted `Authentication-Results` header, aligned
identities, Message-ID, and anti-loop checks all pass. The reply path re-fetches
and revalidates the message before opening SMTP.

### Model boundary

`handlers/codex.sh` starts Codex with a clean environment and a custom
permission profile. Model commands can write the selected standalone Git clone
but cannot write `.git`, read the dedicated Codex home, or use network, web,
apps, MCP servers, hooks, plugins, or subagents. A model-free canary probe tests
the critical filesystem boundary before mail is processed.

### State boundary

The bridge writes state only after SMTP reports success. The state replacement
is atomic and synced, which prevents a partially written dedupe file. SMTP and
local storage cannot form a transaction, so an ambiguous failure after remote
acceptance can still produce a duplicate reply. The design deliberately
prefers at-least-once delivery over silent loss.

## Deployment boundary

The installed bridge, credentials, runtime state, Codex home, Codex executable,
and target workspace must be disjoint. Permission profiles are defense in depth,
not a replacement for a dedicated OS account or isolated VM/container. See
[SECURITY.md](../SECURITY.md) for the complete threat assumptions.
