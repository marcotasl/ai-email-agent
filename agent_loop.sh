#!/usr/bin/env bash
# Minimal supervisor: one lock, deterministic state, no generic process killing.
set -u
umask 077

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
STATE_ROOT="${XDG_STATE_HOME:-$HOME/.local/state}/ai-email-agent/${BRIDGE_INSTANCE:-default}"
LOGFILE="${BRIDGE_LOGFILE:-$STATE_ROOT/agent.log}"
LOCKFILE="${BRIDGE_LOCKFILE:-$STATE_ROOT/agent.lock}"
TRIAGE_OUT="${BRIDGE_TRIAGE_OUT:-$STATE_ROOT/triage.out}"
HANDLER="${BRIDGE_HANDLER:-$SCRIPT_DIR/handlers/codex.sh}"
POLL_INTERVAL_SECS="${BRIDGE_POLL_INTERVAL_SECS:-90}"
mkdir -p "$STATE_ROOT"
chmod 700 "$STATE_ROOT"
export BRIDGE_STATE_DIR="$STATE_ROOT" BRIDGE_LOGFILE="$LOGFILE" BRIDGE_TRIAGE_OUT="$TRIAGE_OUT"

log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*" >> "$LOGFILE"; }
[[ "$POLL_INTERVAL_SECS" =~ ^[1-9][0-9]*$ ]] || { log "ERROR: invalid BRIDGE_POLL_INTERVAL_SECS"; exit 1; }
running=1
trap 'running=0' INT TERM
while [ "$running" -eq 1 ]; do
  (
    exec 9> "$LOCKFILE"
    flock -n 9 || { log "SKIP: handler is still running"; exit 0; }
    "$SCRIPT_DIR/triage.sh" || { log "ERROR: triage failed"; exit 0; }
    [ "$(cat "$TRIAGE_OUT")" = "NO_MAIL" ] || "$HANDLER"
  )
  [ "${AGENT_LOOP_ONCE:-0}" = "1" ] && break
  [ "$running" -eq 1 ] && sleep "$POLL_INTERVAL_SECS"
done
