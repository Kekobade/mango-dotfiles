#!/usr/bin/env bash
# osd-ctl.sh — Adjust volume, mic, or brightness and show the KDE-style centered OSD bar.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OSD_PY="$SCRIPT_DIR/osd.py"

show_osd() {
  local kind="$1" pct="$2" muted="${3:-0}"
  setsid python3 "$OSD_PY" "$kind" "$pct" "$muted" >/dev/null 2>&1 </dev/null &
}

read_wpctl() {
  local target="$1"
  local out pct muted=0
  out="$(wpctl get-volume "$target" 2>/dev/null || echo 'Volume: 0.00')"
  [[ "$out" == *MUTED* ]] && muted=1
  pct="$(awk '{printf "%.0f", $2 * 100}' <<<"$out")"
  printf '%s %s\n' "${pct:-0}" "$muted"
}

read_bri() {
  brightnessctl -m 2>/dev/null | awk -F, '{gsub(/%/,"",$4); print $4}'
}

cmd="${1:-}"
arg="${2:-5%+}"
case "$cmd" in
  vol)
    wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ "$arg"
    read -r pct muted <<<"$(read_wpctl @DEFAULT_AUDIO_SINK@)"
    show_osd vol "$pct" "$muted"
    ;;
  vol-mute)
    wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle
    read -r pct muted <<<"$(read_wpctl @DEFAULT_AUDIO_SINK@)"
    show_osd vol "$pct" "$muted"
    ;;
  mic-mute)
    wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle
    read -r pct muted <<<"$(read_wpctl @DEFAULT_AUDIO_SOURCE@)"
    show_osd mic "$pct" "$muted"
    ;;
  bri)
    brightnessctl set "$arg" >/dev/null
    pct="$(read_bri)"
    show_osd bri "${pct:-0}" 0
    ;;
  *)
    echo "Usage: $0 <vol|vol-mute|mic-mute|bri> [step]" >&2
    exit 1
    ;;
esac
