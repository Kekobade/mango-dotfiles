#!/usr/bin/env bash
# uninstall.sh — Restore previous ~/.config/waybar files backed up by install.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DST="$HOME/.config/waybar"
BACKUP="$ROOT/.backup-waybar"

for f in config.jsonc style.css colors.css; do
  rm -f "$DST/$f"
  if [ -e "$BACKUP/$f" ] || [ -L "$BACKUP/$f" ]; then
    cp -a "$BACKUP/$f" "$DST/$f"
    echo "Restored: $DST/$f"
  fi
done
echo "Done."
