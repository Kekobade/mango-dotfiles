#!/usr/bin/env bash
# notify.sh — Reliable desktop notification helper using gdbus (works even if notify-send has a libnotify mismatch).
# Usage: ./notify.sh "Title" "Body" [icon-or-image-path] [timeout-ms]
set -euo pipefail

TITLE="${1:-MangoCapture}"
BODY="${2:-}"
ICON="${3:-}"
TIMEOUT="${4:-4000}"

if command -v gdbus >/dev/null 2>&1; then
  gdbus call --session \
    --dest org.freedesktop.Notifications \
    --object-path /org/freedesktop/Notifications \
    --method org.freedesktop.Notifications.Notify \
    "MangoCapture" 0 "$ICON" "$TITLE" "$BODY" '[]' '{}' "$TIMEOUT" >/dev/null 2>&1 && exit 0
fi

# Fallback if gdbus unavailable
if command -v notify-send >/dev/null 2>&1; then
  if [ -n "$ICON" ]; then
    notify-send -i "$ICON" "$TITLE" "$BODY" 2>/dev/null || true
  else
    notify-send "$TITLE" "$BODY" 2>/dev/null || true
  fi
fi
