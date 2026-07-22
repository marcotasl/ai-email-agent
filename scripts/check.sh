#!/usr/bin/env bash
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

python3 -m py_compile mail_api.py tests/test_mail_api.py tests/test_codex_handler.py
python3 -m unittest discover -s tests -v
bash -n agent_loop.sh triage.sh handlers/codex.sh scripts/check.sh
systemd-analyze verify systemd/ai-email-agent@.service
