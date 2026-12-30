#!/usr/bin/env bash
# block-social.sh — Optional reversible /etc/hosts block for x.com and twitter.com.
# Usage:
#   ./block-social.sh status
#   ./block-social.sh on    (requires sudo; backs up /etc/hosts once first)
#   ./block-social.sh off   (requires sudo; removes only our marked block)

set -euo pipefail

BEGIN_MARK="# >>> MANGO-FOCUS-BLOCK >>>"
END_MARK="# <<< MANGO-FOCUS-BLOCK <<<"
HOSTS="/etc/hosts"
BACKUP="$HOME/dotfiles-mango/.backups/hosts.orig"

cmd="${1:-status}"

is_blocked() {
  grep -qF "$BEGIN_MARK" "$HOSTS"
}

case "$cmd" in
  status)
    if is_blocked; then
      echo "Focus block: ON (x.com and twitter.com blocked)"
    else
      echo "Focus block: OFF"
    fi
    ;;
  on)
    if is_blocked; then
      echo "Focus block is already ON."
      exit 0
    fi
    mkdir -p "$(dirname "$BACKUP")"
    if [ ! -f "$BACKUP" ]; then
      cp "$HOSTS" "$BACKUP"
      echo "Backed up $HOSTS to $BACKUP"
    fi
    sudo tee -a "$HOSTS" >/dev/null <<EOF
$BEGIN_MARK
127.0.0.1 x.com www.x.com twitter.com www.twitter.com mobile.twitter.com
::1 x.com www.x.com twitter.com www.twitter.com mobile.twitter.com
$END_MARK
EOF
    echo "Focus block enabled. Run '$0 off' to undo cleanly."
    ;;
  off)
    if ! is_blocked; then
      echo "Focus block is already OFF."
      exit 0
    fi
    tmp="$(mktemp)"
    trap 'rm -f "$tmp"' EXIT
    awk -v b="$BEGIN_MARK" -v e="$END_MARK" '
      $0 == b { skip=1; next }
      $0 == e { skip=0; next }
      !skip { print }
    ' "$HOSTS" > "$tmp"
    sudo cp "$tmp" "$HOSTS"
    echo "Focus block removed cleanly."
    ;;
  *)
    echo "Usage: $0 {status|on|off}" >&2
    exit 1
    ;;
esac
