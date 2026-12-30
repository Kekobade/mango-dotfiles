#!/usr/bin/env bash
# menu-theme.sh — Opens the native themed Settings panel (theme switcher + home/lock wallpapers).
set -euo pipefail

ROOT="$HOME/dotfiles-mango"

if [ "${1:-}" = "--status" ]; then
  echo "Current theme: $(python3 "$ROOT/scripts/theme.py" current)"
  python3 "$ROOT/scripts/theme.py" list
  exit 0
fi

if [ "${1:-}" != "--dmenu" ] && [ -n "${WAYLAND_DISPLAY:-}" ]; then
  exec python3 "$ROOT/scripts/panels/settings.py"
fi

cur="$(python3 "$ROOT/scripts/theme.py" current)"
entries=()
while read -r name; do
  if [ "$name" = "$cur" ]; then
    entries+=("* $name (current)")
  else
    entries+=("  $name")
  fi
done < <(python3 "$ROOT/scripts/theme.py" list)

choice="$(printf '%s\n' "${entries[@]}" | "$ROOT/scripts/fuzzel-open.sh" --dmenu --prompt="theme > " --lines=10 --width=44 || true)"
[ -n "$choice" ] || exit 0
name="$(printf '%s' "$choice" | sed -E 's/^[* ]+([^ ]+).*/\1/')"
python3 "$ROOT/scripts/theme.py" "$name" --reload
"$ROOT/scripts/notify.sh" "Theme" "Switched to $name"
