#!/usr/bin/env bash
# apply-configs.sh — Safely symlink MangoWM dotfiles into ~/.config.
# Renders $HOME and repo-path placeholders into .generated/ (gitignored) so this repo
# works for any username and clone location. Backs up existing configs into .backups/.
# Never touches KDE Plasma's ~/.config/kdeglobals or browser configs.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_ROOT="$ROOT/.backups"
GEN_DIR="$ROOT/.generated"
mkdir -p "$GEN_DIR"

render_template() {
  local src="$1"
  local rel="$2"
  local out="$GEN_DIR/$rel"
  mkdir -p "$(dirname "$out")"
  python3 - "$src" "$out" "$HOME" "$ROOT" <<'PY'
import sys
src, out, home, root = sys.argv[1:5]
txt = open(src, "r", encoding="utf-8").read()
txt = txt.replace("__ROOT__", root).replace("__HOME__", home)
open(out, "w", encoding="utf-8").write(txt)
PY
  printf '%s\n' "$out"
}

link_one() {
  local src="$1"
  local dst="$2"

  if [ ! -e "$src" ]; then
    echo "Skip (missing source): $src"
    return 0
  fi

  mkdir -p "$(dirname "$dst")"

  if [ -L "$dst" ] && [ "$(readlink "$dst")" = "$src" ]; then
    echo "OK (already linked): $dst -> $src"
    return 0
  fi

  if [ -e "$dst" ] || [ -L "$dst" ]; then
    local backup="${BACKUP_ROOT}${dst#$HOME}"
    mkdir -p "$(dirname "$backup")"
    cp -a "$dst" "$backup"
    rm -f "$dst"
    echo "Backed up existing: $dst -> $backup"
  fi

  ln -s "$src" "$dst"
  echo "Linked: $dst -> $src"
}

# Generate initial theme files with this user's own $HOME if no theme is active yet
if [ ! -f "$ROOT/.current-theme" ]; then
  python3 "$ROOT/scripts/theme.py" warm-stone >/dev/null
fi

MANGO_CFG="$(render_template "$ROOT/mango/config.conf" "mango/config.conf")"
WAYBAR_CFG="$(render_template "$ROOT/waybar/config.jsonc" "waybar/config.jsonc")"
QT6CT_CFG="$(render_template "$ROOT/qt/qt6ct.conf" "qt/qt6ct.conf")"

link_one "$ROOT/foot/foot.ini"                 "$HOME/.config/foot/foot.ini"
link_one "$ROOT/foot/theme.ini"                "$HOME/.config/foot/theme.ini"
link_one "$WAYBAR_CFG"                         "$HOME/.config/waybar/config.jsonc"
link_one "$ROOT/waybar/style.css"              "$HOME/.config/waybar/style.css"
link_one "$ROOT/waybar/colors.css"             "$HOME/.config/waybar/colors.css"
link_one "$ROOT/fuzzel/fuzzel.ini"             "$HOME/.config/fuzzel/fuzzel.ini"
link_one "$ROOT/fuzzel/theme.ini"              "$HOME/.config/fuzzel/theme.ini"
link_one "$ROOT/mako/config"                   "$HOME/.config/mako/config"
link_one "$ROOT/swaylock/config"               "$HOME/.config/swaylock/config"
link_one "$ROOT/gtklock/config.ini"            "$HOME/.config/gtklock/config.ini"
link_one "$ROOT/gtklock/style.css"             "$HOME/.config/gtklock/style.css"
link_one "$MANGO_CFG"                          "$HOME/.config/mango/config.conf"
link_one "$ROOT/mango/theme.conf"              "$HOME/.config/mango/theme.conf"
link_one "$ROOT/mango/opacity.conf"                "$HOME/.config/mango/opacity.conf"
link_one "$ROOT/xdg-desktop-portal-wlr/config" "$HOME/.config/xdg-desktop-portal-wlr/config"
link_one "$ROOT/swappy/config"                 "$HOME/.config/swappy/config"
link_one "$ROOT/rofi/config.rasi"              "$HOME/.config/rofi/config.rasi"
link_one "$ROOT/rofi/colors.rasi"              "$HOME/.config/rofi/colors.rasi"
link_one "$ROOT/btop/mango.theme"              "$HOME/.config/btop/themes/mango.theme"
link_one "$QT6CT_CFG"                          "$HOME/.config/qt6ct/qt6ct.conf"
link_one "$ROOT/kde/MangoTheme.colors"         "$HOME/.local/share/color-schemes/MangoTheme.colors"
link_one "$ROOT/tmux/tmux.conf"                "$HOME/.tmux.conf"
link_one "$ROOT/nvim/init.lua"                 "$HOME/.config/nvim/init.lua"
link_one "$ROOT/nvim/lua/mango-theme.lua"      "$HOME/.config/nvim/lua/mango-theme.lua"

echo ""
echo "Done. Log into the 'Mango' session at your login screen (KDE Plasma untouched)."
