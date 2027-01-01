#!/usr/bin/env bash
# wifi-toggle.sh — Instant one-click Wi-Fi ON/OFF toggle (right-click Wi-Fi icon on Waybar).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NOTIFY="$ROOT/scripts/notify.sh"
state="$(nmcli radio wifi)"

if [ "${1:-}" = "--status" ]; then
  echo "wifi: $state"
  exit 0
fi

if [ "$state" = "enabled" ]; then
  nmcli radio wifi off
  "$NOTIFY" "Wi-Fi" "Turned OFF"
else
  nmcli radio wifi on
  "$NOTIFY" "Wi-Fi" "Turned ON"
fi
