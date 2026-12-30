#!/usr/bin/env bash
# menu-power.sh — Minimal fuzzel battery, power profile (tuned-adm), and session menu.
set -euo pipefail

cap="$(cat /sys/class/power_supply/BAT1/capacity 2>/dev/null || echo '?')"
stat="$(cat /sys/class/power_supply/BAT1/status 2>/dev/null || echo 'Unknown')"
prof="$(tuned-adm active 2>/dev/null | awk -F': ' '{print $2}' || echo 'default')"

if [ "${1:-}" = "--status" ]; then
  echo "Battery: ${cap}% (${stat}) | Profile: ${prof}"
  exit 0
fi

entries=("Battery: ${cap}% (${stat}) | Profile: ${prof}")
if command -v tuned-adm >/dev/null 2>&1; then
  entries+=(
    "Profile: powersave"
    "Profile: balanced"
    "Profile: throughput-performance"
  )
fi
entries+=(
  "Lock screen"
  "Suspend"
  "Exit Mango (back to login)"
  "Reboot"
  "Power off"
)

choice="$(printf '%s\n' "${entries[@]}" | "$HOME/dotfiles-mango/scripts/fuzzel-open.sh" --dmenu --prompt="power > " --lines=9 --width=50 || true)"
[ -n "$choice" ] || exit 0

case "$choice" in
  "Profile: powersave")
    tuned-adm profile powersave >/dev/null 2>&1 || pkexec tuned-adm profile powersave >/dev/null 2>&1 || true
    ;;
  "Profile: balanced")
    tuned-adm profile balanced >/dev/null 2>&1 || pkexec tuned-adm profile balanced >/dev/null 2>&1 || true
    ;;
  "Profile: throughput-performance")
    tuned-adm profile throughput-performance >/dev/null 2>&1 || pkexec tuned-adm profile throughput-performance >/dev/null 2>&1 || true
    ;;
  "Lock screen")
    swaylock -C "$HOME/.config/swaylock/config"
    ;;
  "Suspend")
    systemctl suspend
    ;;
  "Exit Mango"*)
    mmsg dispatch quit
    ;;
  "Reboot")
    systemctl reboot
    ;;
  "Power off")
    systemctl poweroff
    ;;
esac
