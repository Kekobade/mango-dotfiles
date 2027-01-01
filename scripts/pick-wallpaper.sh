#!/usr/bin/env bash
# pick-wallpaper.sh — Opens the 3-column visual thumbnail wallpaper picker (Anomale-style).
# Supports: ./pick-wallpaper.sh [--random|--dmenu]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WP_DIR="$HOME/Pictures/Wallpapers"
mkdir -p "$WP_DIR"

if [ "${1:-}" = "--random" ]; then
  mapfile -t FILES < <(find "$WP_DIR" -maxdepth 2 -type f \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.webp' \) | sort)
  [ "${#FILES[@]}" -gt 0 ] || { "$ROOT/scripts/notify.sh" "Wallpaper" "No wallpapers in ~/Pictures/Wallpapers"; exit 0; }
  MODE="generated"
  if [ -f "$ROOT/.current-wallpaper" ]; then
    MODE="$(python3 -c 'import json; print(json.load(open("'"$ROOT/.current-wallpaper"'")).get("mode","generated"))' 2>/dev/null || echo generated)"
  fi
  PICK="${FILES[$((RANDOM % ${#FILES[@]}))]}"
  python3 "$ROOT/scripts/wallpaper.py" set "$PICK" --mode "$MODE" --reload
  "$ROOT/scripts/notify.sh" "Wallpaper" "$(basename "$PICK") ($MODE)"
  exit 0
fi

if [ "${1:-}" != "--dmenu" ] && [ -n "${WAYLAND_DISPLAY:-}" ]; then
  exec python3 "$ROOT/scripts/wallpaper-picker-gui.py" --target home
fi

mapfile -t FILES < <(find "$WP_DIR" -maxdepth 2 -type f \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.webp' \) | sort)
if [ "${#FILES[@]}" -eq 0 ]; then
  "$ROOT/scripts/notify.sh" "Wallpaper" "Drop any .png/.jpg/.webp images into ~/Pictures/Wallpapers first."
  exit 0
fi

CHOICE="$(printf '%s\n' "${FILES[@]#$WP_DIR/}" | "$ROOT/scripts/fuzzel-open.sh" --dmenu --prompt="wall > " --lines=10 --width=48 || true)"
[ -n "$CHOICE" ] || exit 0
MODE="$(printf 'generated (colors from image)\nfixed (calm preset theme)\n' | "$ROOT/scripts/fuzzel-open.sh" --dmenu --prompt="mode > " --lines=2 --width=36 || true)"
[ -n "$MODE" ] || exit 0
case "$MODE" in
  fixed*) M="fixed" ;;
  *)      M="generated" ;;
esac
python3 "$ROOT/scripts/wallpaper.py" set "$WP_DIR/$CHOICE" --mode "$M" --reload
