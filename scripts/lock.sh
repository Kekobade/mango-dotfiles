#!/usr/bin/env bash
# lock.sh — Launch minimal theme-matched lock screen (gtklock when installed, else swaylock).
set -euo pipefail

if pgrep -x gtklock >/dev/null 2>&1 || pgrep -x swaylock >/dev/null 2>&1; then
  exit 0
fi

if command -v gtklock >/dev/null 2>&1 && [ -f "$HOME/.config/gtklock/config.ini" ]; then
  exec gtklock -c "$HOME/.config/gtklock/config.ini"
else
  exec swaylock -C "$HOME/.config/swaylock/config"
fi
