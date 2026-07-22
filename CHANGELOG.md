# Changelog

All notable changes to this project are documented in this file. The project
uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- Expanded the public README with architecture, onboarding, configuration,
  retry semantics, operational commands, and explicit execution boundaries.
- Clarified how multipart attachments and non-multipart text payloads are
  handled.

## [0.1.0] - 2026-07-22

### Added

- A deterministic IMAP/SMTP bridge with aligned DKIM, SPF, and DMARC checks.
- A high-entropy command-secret requirement and anti-loop handling.
- A least-privilege Codex handler with a model-free sandbox preflight.
- Atomic post-delivery Message-ID dedupe and bounded private diagnostics.
- Offline regression tests, systemd service templates, and security-focused
  deployment documentation.
- Community CI, issue forms, contribution guidance, and a public roadmap.

[Unreleased]: https://github.com/marcotasl/ai-email-agent/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/marcotasl/ai-email-agent/releases/tag/v0.1.0
