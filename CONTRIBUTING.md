# Contributing

Contributions are welcome. By contributing, you agree that your contribution
is licensed under the repository's MIT License.

## Ground rules

- Keep source, documentation, comments, fixtures, and commit messages in
  English.
- Use only reserved example domains and fictitious identities in tests and
  documentation.
- Never add real addresses, domains, credentials, customer data, operational
  transcripts, absolute deployment paths, personal Codex configuration, or
  branded assets without explicit provenance and review.
- Keep mailbox authentication, SMTP delivery, and dedupe outside the model.
- Preserve fail-closed behavior. A message that cannot be authenticated must
  remain unprocessed.
- Do not enable unrestricted Codex sandbox/approval bypasses, skip the Git
  workspace check, or inherit a user's global Codex configuration by default.
- Tests must be offline and must not contact IMAP, SMTP, DNS, or a live model.

## Checks

Run the same offline verification as CI:

```bash
./scripts/check.sh
```

Security-sensitive changes should also include regression tests that
demonstrate both the accepted case and the rejected case.

Before publishing a branch, scan the complete new history with a secret
scanner and manually search for real identities, private paths, and non-example
domains. Do not rely on a secret scanner to catch privacy or infrastructure
metadata.

Report vulnerabilities through the private process in
[SECURITY.md](SECURITY.md), not a public issue.
