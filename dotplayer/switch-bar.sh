#!/usr/bin/env bash
# switch-bar.sh — Switch standalone Waybar presets (rect | pills | floating | ultra-minimal).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WAYBAR_CFG="$HOME/.config/waybar"
STATE="$ROOT/.current-bar"
ORDER=("rect" "pills" "floating" "ultra-minimal")

cmd="${1:-current}"
cur="rect"
[ -f "$STATE" ] && cur="$(cat "$STATE")"

case "$cmd" in
  list)
    printf '%s\n' "${ORDER[@]}"
    ;;
  current)
    printf '%s\n' "$cur"
    ;;
  next)
    idx=0
    for i in "${!ORDER[@]}"; do
      if [ "${ORDER[$i]}" = "$cur" ]; then
        idx=$(( (i + 1) % ${#ORDER[@]} ))
        break
      fi
    done
    exec "$0" "${ORDER[$idx]}"
    ;;
  rect|pills|floating|ultra-minimal)
    src="$ROOT/bars/$cmd"
    mkdir -p "$WAYBAR_CFG"
    sed "s|__ROOT__|$ROOT|g" "$src/config.jsonc" > "$WAYBAR_CFG/config.jsonc"
    cp "$src/style.css" "$WAYBAR_CFG/style.css"
    [ -f "$WAYBAR_CFG/colors.css" ] || cp "$ROOT/colors.css" "$WAYBAR_CFG/colors.css"
    printf '%s\n' "$cmd" > "$STATE"
    pkill -x waybar >/dev/null 2>&1 || true
    sleep 0.25
    setsid waybar >/dev/null 2>&1 </dev/null &
    echo "Switched bar to: $cmd"
    ;;
  *)
    echo "Usage: $0 [list|current|next|rect|pills|floating|ultra-minimal]" >&2
    exit 1
    ;;
esac
