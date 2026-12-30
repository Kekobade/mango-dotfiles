#!/usr/bin/env bash
# menu-brightness.sh — Minimal fuzzel brightness & night warmth menu.
set -euo pipefail

cur="$(brightnessctl -m 2>/dev/null | cut -d, -f4 || echo '?')"
if [ "${1:-}" = "--status" ]; then
  echo "Brightness: $cur | wlsunset: $(pgrep -x wlsunset >/dev/null 2>&1 && echo on || echo off)"
  exit 0
fi

if pgrep -x wlsunset >/dev/null 2>&1; then
  night="Turn night warmth OFF (wlsunset)"
else
  night="Turn night warmth ON (3800K)"
fi

choice="$(printf '%s\n' \
  "Current: $cur" \
  "100%" \
  "75%" \
  "50%" \
  "25%" \
  "10%" \
  "$night" \
  | "$HOME/dotfiles-mango/scripts/fuzzel-open.sh" --dmenu --prompt="bright > " --lines=7 --width=40 || true)"
[ -n "$choice" ] || exit 0

case "$choice" in
  100%|75%|50%|25%|10%) brightnessctl set "$choice" >/dev/null ;;
  "Turn night warmth OFF"*) pkill -x wlsunset || true ;;
  "Turn night warmth ON"*)  setsid wlsunset -t 3800 -T 6500 >/dev/null 2>&1 </dev/null & ;;
esac
