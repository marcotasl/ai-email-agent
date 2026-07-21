# Public release checklist

Complete every item before the first public push.

- [ ] Select and add an explicit open-source license.
- [ ] Create a new empty repository; do not fork, mirror, or reuse the private
      repository's `.git` directory.
- [ ] Use a privacy-safe Git author address, such as a verified GitHub
      `users.noreply.github.com` address.
- [ ] Confirm that the tree contains no runtime state, environment files,
      credentials, icons, private integrations, personal editor settings, or
      project-specific agent instructions.
- [ ] Search manually for real people, email addresses, domains, absolute home
      paths, customer names, infrastructure providers, and internal model IDs.
- [ ] Run the offline checks from [SETUP.md](SETUP.md).
- [ ] Review the least-privilege Codex profile and its regression tests,
      including rejection of an ineffective sandbox.
- [ ] Run a current secret scanner over both the working tree and the complete
      new Git history with redaction enabled.
- [ ] Review the staged diff and the root commit before pushing.
- [ ] Create the public remote without generated README, license, or `.gitignore`
      files that could conflict with this audited tree.
- [ ] Push only the new root history.
- [ ] Clone the public repository into a fresh temporary directory, repeat the
      secret/privacy scan, and compare the file list with the approved tree.
- [ ] Enable private vulnerability reporting and appropriate branch protection
      before announcing the project.

Do not make the private deployment repository public, even if its current tree
looks sanitized. Historical commits and Git metadata remain reachable.
