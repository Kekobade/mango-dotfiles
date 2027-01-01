#!/usr/bin/env bash
# keybinds-sheet.sh — All MangoWM shortcuts & clickable bar icons (KDE-matched).
set -euo pipefail

SHEET=$(cat <<'EOF'
Ctrl + W / Ctrl + T                      Close / open app tab (works natively in apps)
Alt + Space / Super + Space / Alt + F1   App launcher (rofi — also click Fedora logo)
Alt + T / Super + Enter                  Open terminal (foot)
Alt + F4 / Super + Q / Alt + Q           Close focused window (middle-click title too)
Alt + Tab / Super + Tab                  Next window (+ Shift for previous)
Super + ` (grave)                        Jump back to last focused window
Super + W / Super + G / Ctrl + F10       Workspace overview
Super + PgUp / PgDn / Backspace          Maximize / Minimize / Restore window
Super + I / Super + Shift + I            Minimize / Restore window
Super + F / F11 / Super + Shift + F      Fullscreen / Fake fullscreen (inside tile)
Super + Shift + V / Super + C            Toggle floating / Center floating window
Super + P / Super + Z                    Pin on all desktops / Toggle scratchpad
Super + - / Super + =                    Shrink / grow tiled split (±5%)
Ctrl + Alt + Arrows                      Resize floating window (±40px)
Ctrl + Alt + H / J / K / L               Move floating window freely (±40px)
Super + Left/Right drag                  Move / resize window with mouse (+ edge snap)
Super + Shift + O                        Toggle transparency ON / OFF
Super + Shift + [ / ]                    Decrease / increase window opacity (±10%)
Super + L                                Lock screen (swaylock)
Ctrl + Alt + Del / Super + B             Power / Logout menu
Super + V                                Clipboard history menu (+ clear)
Super + Shift + S / Print                Full screenshot & recording overlay
Super + Alt + R                          Toggle screen recording (MP4 / MKV / GIF / WebP)
Super + , / Super + Shift + T            Settings (home/lock wallpapers)
Super + Shift + P                        Home wallpaper picker (home only)
Super + Alt + A / B / W / L              Audio / Bluetooth / Wi-Fi / Display & Transparency
Super + Alt + Arrows / Super + Arrows    Focus window
Super + Shift + Arrows                   Move window
Super + Ctrl + Left/Right                Switch desktop (tag) left/right
Super + Ctrl + Shift + Left/Right        Move window to desktop left/right
Ctrl + F1..F4 / Super + 1..9             Jump to desktop (tag)
Super + Shift + 1..9                     Move window to desktop (tag)
Super + N / Super + Shift + W            Cycle layout / Calm writing mode
Super + Shift + R / Super + Shift + E    Reload Mango config / Exit Mango
Super + /                                Show this shortcut sheet
--- Minimal 24px top bar ---
LEFT:    apps · 1..9 tags · []= layout · 'window title'
CENTER: 󰥔 HH:MM (click -> Calendar popup)
RIGHT:  󰝚 media · 󰅍 clipboard · 󰃟 display/transparency/night/DND · 󰂯 BT (R:on/off)
        󰤨 Wi-Fi (R:on/off) · 󰕾 vol/mic/apps (M:mic · R:mute) · 󰁹 battery · ◂ tray · 󰐥 power
EOF
)

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ "${1:-}" = "--print" ] || ! command -v fuzzel >/dev/null 2>&1; then
  printf '%s\n' "$SHEET"
else
  printf '%s\n' "$SHEET" | "$ROOT/scripts/fuzzel-open.sh" --dmenu --prompt="keys > " --lines=26 --width=88 >/dev/null || true
fi
