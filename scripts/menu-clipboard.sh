#!/usr/bin/env bash
# menu-clipboard.sh — Minimal fuzzel clipboard history menu (cliphist + wl-copy).
set -euo pipefail

if [ "${1:-}" = "--status" ]; then
  echo "Clipboard items stored: $(cliphist list 2>/dev/null | wc -l)"
  exit 0
fi

choice="$({ printf '[Clear clipboard history]\n'; cliphist list 2>/dev/null || true; } | "$HOME/dotfiles-mango/scripts/fuzzel-open.sh" --dmenu --prompt="clip > " --lines=12 --width=60 || true)"
[ -n "$choice" ] || exit 0

if [ "$choice" = "[Clear clipboard history]" ]; then
  cliphist wipe 2>/dev/null || true
  wl-copy --clear 2>/dev/null || true
  "$HOME/dotfiles-mango/scripts/notify.sh" "Clipboard" "Cleared"
else
  printf '%s' "$choice" | cliphist decode | wl-copy
fi
