#!/usr/bin/env bash
# dnd.sh — Minimal Do Not Disturb toggle using makoctl (do-not-disturb mode).
# Usage: ./dnd.sh [status|toggle]
set -euo pipefail

ACTION="${1:-status}"

is_dnd() {
  if ! command -v makoctl >/dev/null 2>&1; then
    return 1
  fi
  makoctl mode 2>/dev/null | grep -qx 'do-not-disturb'
}

case "$ACTION" in
  toggle)
    if command -v makoctl >/dev/null 2>&1; then
      makoctl mode -t do-not-disturb >/dev/null 2>&1 || true
    fi
    ;;
  status)
    if is_dnd; then
      printf '{"text":"󰂛","tooltip":"Notifications muted (DND on) · click: unmute","class":"active"}\n'
    else
      printf '{"text":"󰂚","tooltip":"Notifications on · click: mute (DND)","class":"idle"}\n'
    fi
    ;;
  *)
    echo "Usage: $0 {status|toggle}" >&2
    exit 1
    ;;
esac
