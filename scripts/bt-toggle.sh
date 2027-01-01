#!/usr/bin/env bash
# bt-toggle.sh — Instant one-click Bluetooth ON/OFF toggle (right-click BT icon on Waybar).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NOTIFY="$ROOT/scripts/notify.sh"
powered="$(bluetoothctl show | awk '/Powered:/{p=$2} END{print p}')"

if [ "${1:-}" = "--status" ]; then
  echo "bluetooth powered: ${powered:-unknown}"
  exit 0
fi

if [ "$powered" = "yes" ]; then
  bluetoothctl power off >/dev/null
  "$NOTIFY" "Bluetooth" "Turned OFF"
else
  bluetoothctl power on >/dev/null
  "$NOTIFY" "Bluetooth" "Turned ON"
fi
