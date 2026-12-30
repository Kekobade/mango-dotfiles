#!/usr/bin/env bash
# fuzzel-open.sh — Close any already-open fuzzel cleanly before opening a new one.
# Fixes "failed to acquire lock: fuzzel already running?" errors seen in Mango logs.
set -euo pipefail

if pgrep -x fuzzel >/dev/null 2>&1; then
  pkill -x fuzzel 2>/dev/null || true
  for _ in 1 2 3 4 5 6; do
    pgrep -x fuzzel >/dev/null 2>&1 || break
    sleep 0.04
  done
fi

exec fuzzel "$@"
