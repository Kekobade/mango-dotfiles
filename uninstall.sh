#!/usr/bin/env bash
# uninstall.sh — Safely unlink MangoWM dotfiles managed by ~/dotfiles-mango.
# Does NOT delete your personal files, ~/dotfiles-mango, or any KDE package.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_ROOT="$ROOT/.backups"

restore_or_unlink() {
  local target="$1"
  local expected_prefix="$ROOT/"

  if [ -L "$target" ]; then
    local dest
    dest="$(readlink "$target")"
    case "$dest" in
      "${expected_prefix}"*)
        rm "$target"
        echo "Removed symlink: $target"
        local backup_file="${BACKUP_ROOT}${target#$HOME}"
        if [ -e "$backup_file" ] || [ -L "$backup_file" ]; then
          cp -a "$backup_file" "$target"
          echo "Restored backup: $target"
        fi
        ;;
      *)
        echo "Skipped (not managed by dotfiles-mango): $target -> $dest"
        ;;
    esac
  else
    echo "Skipped (not a symlink): $target"
  fi
}

echo "Unlinking configs managed by ~/dotfiles-mango ..."
restore_or_unlink "$HOME/.config/mango/config.conf"
restore_or_unlink "$HOME/.config/mango/theme.conf"
restore_or_unlink "$HOME/.config/mango/opacity.conf"
restore_or_unlink "$HOME/.config/waybar/config.jsonc"
restore_or_unlink "$HOME/.config/waybar/style.css"
restore_or_unlink "$HOME/.config/waybar/colors.css"
restore_or_unlink "$HOME/.config/foot/foot.ini"
restore_or_unlink "$HOME/.config/foot/theme.ini"
restore_or_unlink "$HOME/.config/fuzzel/fuzzel.ini"
restore_or_unlink "$HOME/.config/fuzzel/theme.ini"
restore_or_unlink "$HOME/.config/mako/config"
restore_or_unlink "$HOME/.config/swaylock/config"
restore_or_unlink "$HOME/.config/gtklock/config.ini"
restore_or_unlink "$HOME/.config/gtklock/style.css"
restore_or_unlink "$HOME/.config/xdg-desktop-portal-wlr/config"
restore_or_unlink "$HOME/.config/swappy/config"
restore_or_unlink "$HOME/.config/rofi/config.rasi"
restore_or_unlink "$HOME/.config/rofi/colors.rasi"
restore_or_unlink "$HOME/.config/btop/themes/mango.theme"
restore_or_unlink "$HOME/.config/qt6ct/qt6ct.conf"
restore_or_unlink "$HOME/.local/share/color-schemes/MangoTheme.colors"
restore_or_unlink "$HOME/.tmux.conf"
restore_or_unlink "$HOME/.config/nvim/init.lua"
restore_or_unlink "$HOME/.config/nvim/lua/mango-theme.lua"

echo ""
echo "Done. KDE Plasma and all your personal files are untouched."
echo "If you also want to remove the added packages later, run manually in Konsole:"
echo "  sudo dnf remove mango mango-contrib jetbrains-mono-fonts foot waybar fuzzel mako swaylock swaybg grim slurp cliphist brightnessctl playerctl wlsunset xdg-desktop-portal-wlr"
echo "(Review the list carefully before confirming — never remove any KDE package.)"
