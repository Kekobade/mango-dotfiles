#!/usr/bin/env bash
# menu-audio.sh — Minimal fuzzel audio & mic menu (plus opens pavucontrol for per-app sliders).
set -euo pipefail

if [ "${1:-}" = "--status" ]; then
  wpctl get-volume @DEFAULT_AUDIO_SINK@
  wpctl get-volume @DEFAULT_AUDIO_SOURCE@
  exit 0
fi

sink_info="$(wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>/dev/null || echo 'unknown')"
src_info="$(wpctl get-volume @DEFAULT_AUDIO_SOURCE@ 2>/dev/null || echo 'unknown')"

choice="$(printf '%s\n' \
  "Open per-app volume mixer (pavucontrol)" \
  "Toggle speaker mute   [$sink_info]" \
  "Toggle mic mute       [$src_info]" \
  "Volume +10%" \
  "Volume -10%" \
  "Set volume 50%" \
  "Set volume 100%" \
  | "$HOME/dotfiles-mango/scripts/fuzzel-open.sh" --dmenu --prompt="audio > " --lines=7 --width=54 || true)"
[ -n "$choice" ] || exit 0

case "$choice" in
  "Open per-app"*)   exec pavucontrol ;;
  "Toggle speaker"*) wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle ;;
  "Toggle mic"*)     wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle ;;
  "Volume +10%")     wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 10%+ ;;
  "Volume -10%")     wpctl set-volume @DEFAULT_AUDIO_SINK@ 10%- ;;
  "Set volume 50%")  wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.50 ;;
  "Set volume 100%") wpctl set-volume @DEFAULT_AUDIO_SINK@ 1.00 ;;
esac
