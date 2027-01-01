#!/usr/bin/env bash
# launcher.sh — Launch minimal Rofi app launcher (falls back cleanly to fuzzel if Rofi isn't installed yet).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

pkill -x rofi 2>/dev/null || true
pkill -x fuzzel 2>/dev/null || true

if command -v rofi >/dev/null 2>&1; then
  exec rofi -show drun -config "$HOME/.config/rofi/config.rasi"
else
  exec "$ROOT/scripts/fuzzel-open.sh"
fi
