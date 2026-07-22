## Summary

Describe the problem and the smallest change that solves it.

## Security and privacy

- [ ] Authentication, SMTP delivery, and dedupe remain outside the model.
- [ ] The change preserves fail-closed behavior.
- [ ] No real addresses, domains, credentials, message content, private paths, or branded assets are included.
- [ ] New permissions, network access, or trust assumptions are documented.

## Verification

- [ ] `./scripts/check.sh`
- [ ] Accepted and rejected security-sensitive paths have regression coverage.
- [ ] Documentation was updated when behavior or deployment requirements changed.
