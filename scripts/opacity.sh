#!/usr/bin/env bash
# opacity.sh — Zero-lag live transparency toggle & sliders for MangoWM, foot, Waybar, and Rofi.
# Keeps blur=0 so Vega 3 never stalls. State persists in ~/dotfiles-mango/.opacity.env.
# Usage: opacity.sh [toggle|on|off|set <win_pct> <term_pct>|step <delta>|apply|status]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE="$ROOT/.opacity.env"
THEME_STATE="$ROOT/.current-theme"
THEMES_DIR="$ROOT/themes"

load_state() {
  OPACITY_ENABLED=1
  OPACITY_WIN=88
  OPACITY_TERM=40
  if [ -f "$STATE" ]; then
    # shellcheck disable=SC1090
    source "$STATE"
  fi
}

clamp() {
  local v="${1:-88}" min="${2:-40}" max="${3:-100}"
  v="${v%%.*}"
  [ -z "$v" ] && v="$min"
  (( v < min )) && v="$min"
  (( v > max )) && v="$max"
  printf '%s' "$v"
}

save_state() {
  OPACITY_WIN="$(clamp "$OPACITY_WIN" 40 100)"
  OPACITY_TERM="$(clamp "$OPACITY_TERM" 40 100)"
  OPACITY_ENABLED=$(( OPACITY_ENABLED ? 1 : 0 ))
  cat > "$STATE" <<EOF
OPACITY_ENABLED=$OPACITY_ENABLED
OPACITY_WIN=$OPACITY_WIN
OPACITY_TERM=$OPACITY_TERM
EOF
}

apply_all() {
  local reload="${1:-1}"
  python3 - "$ROOT" "$OPACITY_ENABLED" "$OPACITY_WIN" "$OPACITY_TERM" <<'PY'
import os, re, sys

root, enabled_s, win_s, term_s = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
enabled = enabled_s == "1"
win_pct = max(40, min(100, int(win_s)))
term_pct = max(40, min(100, int(term_s)))

eff_win = win_pct / 100.0 if enabled else 1.0
eff_unfocused = max(0.35, (win_pct - 8) / 100.0) if enabled else 1.0
eff_term = term_pct / 100.0 if enabled else 1.0
eff_foot_unfocused = max(0.85, eff_win) if enabled else 1.0
eff_bar = min(0.95, eff_win) if enabled else 1.0
eff_rofi = max(0.55, min(0.92, (term_pct + 38) / 100.0)) if enabled else 1.0
eff_rofi_alt = max(0.60, min(0.95, eff_rofi + 0.06)) if enabled else 1.0

# 1. mango/opacity.conf (live reload via mmsg dispatch reload_config)
op_conf = os.path.join(root, "mango", "opacity.conf")
os.makedirs(os.path.dirname(op_conf), exist_ok=True)
with open(op_conf, "w", encoding="utf-8") as f:
    f.write(
        "# Managed by scripts/opacity.sh (keep blur=0 for zero GPU lag)\n"
        f"focused_opacity={eff_win:.2f}\n"
        f"unfocused_opacity={eff_unfocused:.2f}\n"
        f"window_rule=focused_opacity:1.0,unfocused_opacity:{eff_foot_unfocused:.2f},app_id:foot\n"
        "window_rule=is_floating:1,is_global:1,is_overlay:1,no_animation:1,"
        "focused_opacity:1.0,unfocused_opacity:1.0,app_id:mangocapture-pin\n"
    )

# Load active theme colors for Waybar/Rofi alpha values
theme_name = "warm-stone"
state_path = os.path.join(root, ".current-theme")
if os.path.exists(state_path):
    with open(state_path, "r", encoding="utf-8") as f:
        theme_name = f.read().strip() or theme_name
colors = {"BG": "#261d23", "BG_ALT": "#1a1419"}
tpath = os.path.join(root, "themes", f"{theme_name}.env")
if os.path.exists(tpath):
    with open(tpath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                colors[k.strip()] = v.strip().strip('"')

def rgb_tuple(h):
    s = h.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)

def hex_alpha(h, a):
    s = h.lstrip("#").lower()
    return f"#{s}{max(0, min(255, int(round(a * 255)))):02x}"

# 2. foot/theme.ini alpha (applies to new foot windows; text stays 100% opaque)
fp = os.path.join(root, "foot", "theme.ini")
if os.path.exists(fp):
    with open(fp, "r", encoding="utf-8") as f:
        s = f.read()
    if re.search(r"^alpha=", s, flags=re.M):
        s = re.sub(r"^alpha=.*$", f"alpha={eff_term:.2f}", s, flags=re.M)
    else:
        s = s.replace("[colors-dark]\n", f"[colors-dark]\nalpha={eff_term:.2f}\n")
        s = s.replace("[colors-light]\n", f"[colors-light]\nalpha={eff_term:.2f}\n")
    with open(fp, "w", encoding="utf-8") as f:
        f.write(s)

# 3. waybar/colors.css @define-color bg_bar
wp = os.path.join(root, "waybar", "colors.css")
if os.path.exists(wp):
    r, g, b = rgb_tuple(colors["BG"])
    line_bar = f"@define-color bg_bar rgba({r}, {g}, {b}, {eff_bar:.2f});"
    with open(wp, "r", encoding="utf-8") as f:
        ws = f.read()
    if re.search(r"^@define-color bg_bar\b.*$", ws, flags=re.M):
        ws = re.sub(r"^@define-color bg_bar\b.*$", line_bar, ws, flags=re.M)
    else:
        ws = ws.rstrip() + "\n" + line_bar + "\n"
    with open(wp, "w", encoding="utf-8") as f:
        f.write(ws)

# 4. rofi/colors.rasi bg / bg-alt with alpha
rp = os.path.join(root, "rofi", "colors.rasi")
if os.path.exists(rp):
    with open(rp, "r", encoding="utf-8") as f:
        rs = f.read()
    rs = re.sub(r"(\bbg:\s*)#[0-9a-fA-F]{6,8};", rf"\1{hex_alpha(colors['BG'], eff_rofi)};", rs)
    rs = re.sub(r"(\bbg-alt:\s*)#[0-9a-fA-F]{6,8};", rf"\1{hex_alpha(colors['BG_ALT'], eff_rofi_alt)};", rs)
    with open(rp, "w", encoding="utf-8") as f:
        f.write(rs)
PY

  if [ "$reload" = "1" ]; then
    mmsg dispatch reload_config >/dev/null 2>&1 || true
    pkill -USR2 -x waybar >/dev/null 2>&1 || true
  fi
}

load_state
cmd="${1:-status}"
case "$cmd" in
  toggle)
    OPACITY_ENABLED=$(( OPACITY_ENABLED ? 0 : 1 ))
    save_state
    apply_all 1
    ;;
  on)
    OPACITY_ENABLED=1
    save_state
    apply_all 1
    ;;
  off)
    OPACITY_ENABLED=0
    save_state
    apply_all 1
    ;;
  set)
    OPACITY_WIN="$(clamp "${2:-$OPACITY_WIN}" 40 100)"
    OPACITY_TERM="$(clamp "${3:-$OPACITY_TERM}" 40 100)"
    OPACITY_ENABLED=1
    save_state
    apply_all 1
    ;;
  step)
    delta="${2:-0}"
    OPACITY_WIN="$(clamp "$(( OPACITY_WIN + delta ))" 40 100)"
    OPACITY_ENABLED=1
    save_state
    apply_all 1
    ;;
  apply)
    save_state
    apply_all 0
    ;;
  status)
    printf '%s %s %s\n' "$OPACITY_ENABLED" "$OPACITY_WIN" "$OPACITY_TERM"
    ;;
  *)
    echo "Usage: $0 [toggle|on|off|set <win_pct> <term_pct>|step <delta>|apply|status]" >&2
    exit 1
    ;;
esac
