#!/usr/bin/env bash
# media-status.sh — Shows tiny now-playing indicator ONLY when media is actively playing/paused.
set -euo pipefail

command -v playerctl >/dev/null 2>&1 || exit 0
status="$(playerctl status 2>/dev/null || true)"
if [ "$status" != "Playing" ] && [ "$status" != "Paused" ]; then
  printf '{"text":""}\n'
  exit 0
fi

meta="$(playerctl metadata --format '{{artist}} - {{title}}' 2>/dev/null || true)"
meta="${meta# - }"
[ -z "$meta" ] && meta="Media"
if [ "${#meta}" -gt 22 ]; then
  meta="${meta:0:21}…"
fi
icon="󰝚"
[ "$status" = "Paused" ] && icon="󰏤"

python3 - "$icon $meta" "$status" <<'PY'
import json, sys
print(json.dumps({"text": sys.argv[1], "tooltip": f"{sys.argv[2]} · {sys.argv[1]}", "class": sys.argv[2].lower()}))
PY
