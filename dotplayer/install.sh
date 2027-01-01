#!/usr/bin/env bash
# install.sh — Safely install mango-bars into ~/.config/waybar (backs up existing files first).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DST="$HOME/.config/waybar"
BACKUP="$ROOT/.backup-waybar"
PRESET="${1:-rect}"

mkdir -p "$DST"
for f in config.jsonc style.css colors.css; do
  if [ -e "$DST/$f" ] || [ -L "$DST/$f" ]; then
    mkdir -p "$BACKUP"
    [ -e "$BACKUP/$f" ] || cp -a "$DST/$f" "$BACKUP/$f"
    rm -f "$DST/$f"
    echo "Backed up: $DST/$f -> $BACKUP/$f"
  fi
done

cp "$ROOT/colors.css" "$DST/colors.css"
"$ROOT/switch-bar.sh" "$PRESET"
echo "Installed preset '$PRESET'. Switch anytime with: $ROOT/switch-bar.sh [rect|pills|floating|ultra-minimal|next]"
