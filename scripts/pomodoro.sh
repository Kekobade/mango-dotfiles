#!/usr/bin/env bash
# pomodoro.sh — Ultra-minimal 25:00 focus timer (no daemon, state file only).
# Usage: ./pomodoro.sh [status|toggle|reset]
set -euo pipefail

DEFAULT_SECS=1500
STATE="$HOME/dotfiles-mango/.pomodoro.state"
ACTION="${1:-status}"

notify() {
  "$HOME/dotfiles-mango/scripts/notify.sh" "Focus Timer" "$1"
}

read_state() {
  RUNNING=0
  REM="$DEFAULT_SECS"
  END_TS=0
  if [ -f "$STATE" ]; then
    # shellcheck disable=SC1090
    source "$STATE"
  fi
}

write_state() {
  printf 'RUNNING=%s\nREM=%s\nEND_TS=%s\n' "$1" "$2" "$3" > "$STATE"
}

fmt_time() {
  local s="$1"
  [ "$s" -lt 0 ] && s=0
  printf '%02d:%02d' $((s / 60)) $((s % 60))
}

now="$(date +%s)"
read_state

case "$ACTION" in
  reset)
    write_state 0 "$DEFAULT_SECS" 0
    printf '󱦟 %s\n' "$(fmt_time "$DEFAULT_SECS")"
    ;;
  toggle)
    if [ "$RUNNING" -eq 1 ]; then
      left=$((END_TS - now))
      [ "$left" -lt 0 ] && left=0
      write_state 0 "$left" 0
      notify "Paused at $(fmt_time "$left")"
    else
      [ "$REM" -le 0 ] && REM="$DEFAULT_SECS"
      write_state 1 "$REM" $((now + REM))
      notify "Started ($(fmt_time "$REM"))"
    fi
    ;;
  status)
    if [ "$RUNNING" -eq 1 ]; then
      left=$((END_TS - now))
      if [ "$left" -le 0 ]; then
        write_state 0 "$DEFAULT_SECS" 0
        notify "25 minutes complete — take a short break."
        printf '󱦟 %s\n' "$(fmt_time "$DEFAULT_SECS")"
      else
        printf '󰔟 %s\n' "$(fmt_time "$left")"
      fi
    else
      printf '󱦟 %s\n' "$(fmt_time "$REM")"
    fi
    ;;
  *)
    echo "Usage: $0 {status|toggle|reset}" >&2
    exit 1
    ;;
esac
