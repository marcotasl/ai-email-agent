#!/usr/bin/env bash
# Deterministic, fail-closed mailbox triage. No model is involved here.
set -u
umask 077

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
STATE_ROOT="${XDG_STATE_HOME:-$HOME/.local/state}/ai-email-agent/${BRIDGE_INSTANCE:-default}"
MAIL_API="${BRIDGE_MAIL_API:-$SCRIPT_DIR/mail_api.py}"
STATEFILE="${BRIDGE_STATEFILE:-$STATE_ROOT/processed-ids}"
TRIAGE_OUT="${BRIDGE_TRIAGE_OUT:-$STATE_ROOT/triage.out}"
LOGFILE="${BRIDGE_LOGFILE:-$STATE_ROOT/agent.log}"
MAIL_TIMEOUT_SECS="${BRIDGE_MAIL_TIMEOUT_SECS:-30}"

mkdir -p "$STATE_ROOT"
touch "$STATEFILE"
chmod 700 "$STATE_ROOT"
chmod 600 "$STATEFILE"
log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*" >> "$LOGFILE"; }
[[ "$MAIL_TIMEOUT_SECS" =~ ^[1-9][0-9]*$ ]] || { log "ERROR: invalid BRIDGE_MAIL_TIMEOUT_SECS"; exit 1; }

inbox=$(timeout "$MAIL_TIMEOUT_SECS" python3 "$MAIL_API" inbox 2>> "$LOGFILE") || { log "ERROR: inbox failed"; exit 1; }
inbox_rows=$(jq -r 'if type == "array" then .[] | "\(.uid) \(.message_id)" else error("inbox is not an array") end' <<< "$inbox") \
  || { log "ERROR: invalid inbox JSON"; exit 1; }
pending=""
while read -r uid message_id; do
  [ -n "$uid" ] || continue
  [[ "$uid" =~ ^[0-9]+$ ]] || { log "IGNORED: invalid uid"; continue; }
  [ -n "$message_id" ] || { log "IGNORED: empty message id uid=$uid"; continue; }
  grep -qxF -- "$message_id" "$STATEFILE" && continue
  message=$(timeout "$MAIL_TIMEOUT_SECS" python3 "$MAIL_API" message "$uid" 2>> "$LOGFILE") || { log "ERROR: message uid=$uid failed"; continue; }
  fields=$(jq -r 'if type == "object" then "\(.trusted // false) \(.message_id // "")" else error("message is not an object") end' <<< "$message") \
    || { log "ERROR: invalid message JSON uid=$uid"; continue; }
  read -r trusted actual_id <<< "$fields"
  if [ "$trusted" != "true" ] || [ "$actual_id" != "$message_id" ]; then
    log "IGNORED: uid=$uid failed sender/authentication guard"
    continue
  fi
  pending="${pending:+$pending$'\n'}$uid $message_id"
done <<< "$inbox_rows"

if [ -z "$pending" ]; then
  printf 'NO_MAIL\n' > "$TRIAGE_OUT"
  log "NO_MAIL"
else
  printf '%s\n' "$pending" > "$TRIAGE_OUT"
  log "PENDING"
fi
