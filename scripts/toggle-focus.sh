#!/usr/bin/env bash
# toggle-focus.sh — One-key calm writing/focus mode toggle for MangoWM.
# Hides/shows waybar and switches MangoWM layout via mmsg (finalized once mmsg is installed).
# Usage: ./toggle-focus.sh [toggle|on|off|status] [--dry-run]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE_FILE="$ROOT/.focus-mode"
ACTION="${1:-toggle}"
DRY_RUN=0
if [ "${2:-}" = "--dry-run" ] || [ "${1:-}" = "--dry-run" ]; then
  DRY_RUN=1
  [ "${1:-}" = "--dry-run" ] && ACTION="toggle"
fi

current_state() {
  if [ -f "$STATE_FILE" ]; then
    cat "$STATE_FILE"
  else
    echo "off"
  fi
}

apply_state() {
  local target="$1"
  local cur
  cur="$(current_state)"
  if [ "$cur" = "$target" ] && [ "$DRY_RUN" -eq 0 ]; then
    echo "Focus mode: $(printf '%s' "$target" | tr '[:lower:]' '[:upper:]')"
    return 0
  fi
  echo "$target" > "$STATE_FILE"

  if [ "$DRY_RUN" -eq 1 ]; then
    echo "Focus mode (dry-run): $target"
    return 0
  fi

  if [ "$target" = "on" ]; then
    # Hide bar and switch to calm centered/monocle reading layout when running inside MangoWM
    pkill -SIGUSR1 waybar 2>/dev/null || true
    if command -v mmsg >/dev/null 2>&1; then
      mmsg dispatch setlayout,monocle >/dev/null 2>&1 || true
    fi
    echo "Focus mode: ON"
  else
    pkill -SIGUSR1 waybar 2>/dev/null || true
    if command -v mmsg >/dev/null 2>&1; then
      mmsg dispatch setlayout,tile >/dev/null 2>&1 || true
    fi
    echo "Focus mode: OFF"
  fi
}

case "$ACTION" in
  status)
    echo "Focus mode: $(current_state)"
    ;;
  on)
    apply_state "on"
    ;;
  off)
    apply_state "off"
    ;;
  toggle)
    if [ "$(current_state)" = "on" ]; then
      apply_state "off"
    else
      apply_state "on"
    fi
    ;;
  *)
    echo "Usage: $0 {toggle|on|off|status} [--dry-run]" >&2
    exit 1
    ;;
esac
