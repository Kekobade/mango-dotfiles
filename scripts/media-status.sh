#!/usr/bin/env bash
# media-status.sh — Shows active player ("Title - Artist") on Waybar, preferring Playing music apps.
# Guarantees valid JSON even when track titles contain quotes, backslashes, tabs, or newlines.
# Usage: media-status.sh [play-pause|next|previous|stop]
set -euo pipefail

command -v playerctl >/dev/null 2>&1 || { [ -z "${1:-}" ] && printf '{"text":"󰝚","tooltip":"No music playing · Click to open","class":"idle"}\n'; exit 0; }

pick_line() {
  local raw best_rank=99 best_line=""
  raw="$(playerctl -a metadata --format $'{{playerInstance}}\t{{playerName}}\t{{status}}\t{{xesam:title}}\t{{xesam:artist}}' 2>/dev/null | tr -d '\r' || true)"
  [ -z "$raw" ] && return 0

  local inst name status title artist meta rank is_browser
  while IFS=$'\t' read -r inst name status title artist; do
    [ -z "$inst" ] && continue
    case "$status" in
      Playing) rank=0 ;;
      Paused)  rank=2 ;;
      *)       continue ;;
    esac
    case "${name,,}" in
      brave|chromium|chrome|google-chrome|firefox|librewolf|zen|helium|opera|vivaldi|edge)
        is_browser=1 ;;
      *)
        is_browser=0 ;;
    esac
    rank=$((rank + is_browser))
    if [ "$rank" -lt "$best_rank" ]; then
      best_rank="$rank"
      if [ -n "$title" ] && [ -n "$artist" ]; then
        meta="${title} - ${artist}"
      else
        meta="${title:-$artist}"
      fi
      best_line="${inst}"$'\t'"${status}"$'\t'"${meta}"
    fi
  done <<< "$raw"
  printf '%s' "$best_line"
}

line="$(pick_line)"
if [ -z "$line" ]; then
  [ -z "${1:-}" ] && printf '{"text":"󰝚","tooltip":"No music playing · Click to open","class":"idle"}\n'
  exit 0
fi

IFS=$'\t' read -r inst status meta <<< "$line"

case "${1:-}" in
  play-pause|next|previous|stop)
    exec playerctl -p "$inst" "$1"
    ;;
  "")
    ;;
  *)
    echo "Usage: $0 [play-pause|next|previous|stop]" >&2
    exit 1
    ;;
esac

# Strip control characters so Waybar JSON is always valid.
meta="${meta//$'\t'/ }"
meta="$(printf '%s' "$meta" | LC_ALL=C tr -d '\000-\037\177')"
[ -z "$meta" ] && meta="Media"
full_meta="$meta"
if [ "${#meta}" -gt 24 ]; then
  meta="${meta:0:23}…"
fi

txt="$meta"
tip="$status · $full_meta"
cls="${status,,}"
txt="${txt//\\/\\\\}"; txt="${txt//\"/\\\"}"
tip="${tip//\\/\\\\}"; tip="${tip//\"/\\\"}"
printf '{"text":"%s","tooltip":"%s","class":"%s"}\n' "$txt" "$tip" "$cls"
