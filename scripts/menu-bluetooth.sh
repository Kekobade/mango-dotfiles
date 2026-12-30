#!/usr/bin/env bash
# menu-bluetooth.sh — Minimal fuzzel Bluetooth menu using bluetoothctl (already installed).
set -euo pipefail

list_devices() {
  bluetoothctl devices | while read -r _ mac name; do
    [ -n "$mac" ] || continue
    info="$(bluetoothctl info "$mac" 2>/dev/null || true)"
    conn="$(printf '%s\n' "$info" | awk '/Connected:/{c=$2} END{print c}')"
    is_audio=0
    if printf '%s\n' "$info" | grep -qiE '0000110b-|00001108-|0000111e-|0000110d-|Icon: audio-(headset|headphones|card)'; then
      is_audio=1
    fi
    # Skip non-audio BLE companion entries (e.g., "JBL Tune 770NC-LE") unless connected.
    if [ "$is_audio" -eq 0 ] && [ "$conn" != "yes" ] && printf '%s' "$name" | grep -qiE '[-_ ]LE$'; then
      if printf '%s\n' "$info" | grep -qi '5052494d-2dab-0341-6972-6f6861424c45'; then
        continue
      fi
    fi
    printf '%s\t%s\t%s\n' "$conn" "$mac" "$name"
  done
}

if [ "${1:-}" = "--status" ]; then
  bluetoothctl show | grep -E 'Powered|Name' || true
  list_devices | while IFS=$'\t' read -r conn mac name; do
    printf "%s  %s  (%s)\n" "$([ "$conn" = "yes" ] && echo "●" || echo "○")" "$name" "$mac"
  done
  exit 0
fi

powered="$(bluetoothctl show | awk '/Powered:/{p=$2} END{print p}')"
if [ "$powered" = "yes" ]; then
  toggle_label="Turn Bluetooth OFF"
else
  toggle_label="Turn Bluetooth ON"
fi

entries=("$toggle_label" "Scan for devices (8s)")
if [ "$powered" = "yes" ]; then
  while IFS=$'\t' read -r conn mac name; do
    if [ "$conn" = "yes" ]; then
      entries+=("Disconnect: $name [$mac]")
    else
      entries+=("Connect: $name [$mac]")
    fi
  done < <(list_devices)
fi

choice="$(printf '%s\n' "${entries[@]}" | "$HOME/dotfiles-mango/scripts/fuzzel-open.sh" --dmenu --prompt="bt > " --lines=10 --width=48 || true)"
[ -n "$choice" ] || exit 0

case "$choice" in
  "Turn Bluetooth OFF")
    bluetoothctl power off >/dev/null
    "$HOME/dotfiles-mango/scripts/notify.sh" "Bluetooth" "Turned off"
    ;;
  "Turn Bluetooth ON")
    bluetoothctl power on >/dev/null
    "$HOME/dotfiles-mango/scripts/notify.sh" "Bluetooth" "Turned on"
    ;;
  "Scan for devices"*)
    "$HOME/dotfiles-mango/scripts/notify.sh" "Bluetooth" "Scanning for 8 seconds..."
    bluetoothctl --timeout 8 scan on >/dev/null 2>&1 || true
    exec "$0"
    ;;
  "Connect:"*)
    mac="$(printf '%s' "$choice" | sed -n 's/.*\[\([^]]*\)\].*/\1/p')"
    bluetoothctl connect "$mac" >/dev/null 2>&1 \
      && "$HOME/dotfiles-mango/scripts/notify.sh" "Bluetooth" "Connected" \
      || "$HOME/dotfiles-mango/scripts/notify.sh" "Bluetooth" "Could not connect"
    ;;
  "Disconnect:"*)
    mac="$(printf '%s' "$choice" | sed -n 's/.*\[\([^]]*\)\].*/\1/p')"
    bluetoothctl disconnect "$mac" >/dev/null 2>&1 \
      && "$HOME/dotfiles-mango/scripts/notify.sh" "Bluetooth" "Disconnected" || true
    ;;
esac
