#!/usr/bin/env bash
# waybar-layout.sh — Lightweight dwl-style layout symbol streamer (bash + jq, saves ~8 MB vs Python).
set -euo pipefail

JQ_FILTER='
  def map_sym:
    {
      T:"[]=", S:"|||", M:"[M]", G:"+++", K:"[D]", CT:"[T]", RT:"=[]",
      VS:"===", VT:"TTT", VG:"###", VK:"[V]", DW:"[\\]", F:"###", VF:"###"
    }[.] // (if . == "" then "[]=" else "[" + . + "]" end);
  ((.monitors // (if has("layout_symbol") then [.] else [] end))) as $ms |
  (($ms | map(select(.active)) | .[0]) // $ms[0] // empty) |
  (.layout_symbol // "") | map_sym
'

if [ "${1:-}" = "--dry-run" ]; then
  printf '{"monitors":[{"name":"WL-1","active":true,"layout_symbol":"T"}]}\n' | jq -r "$JQ_FILTER"
  exit 0
fi

if [ -z "${MANGO_INSTANCE_SIGNATURE:-}" ] || ! command -v jq >/dev/null 2>&1; then
  printf '[]=\n'
  exit 0
fi

last=""
init="$(mmsg get all-monitors 2>/dev/null | jq -r "$JQ_FILTER" 2>/dev/null || true)"
if [ -n "$init" ]; then
  printf '%s\n' "$init"
  last="$init"
fi

mmsg watch all-monitors 2>/dev/null | while IFS= read -r line; do
  [ -z "$line" ] && continue
  cur="$(printf '%s\n' "$line" | jq -r "$JQ_FILTER" 2>/dev/null || true)"
  if [ -n "$cur" ] && [ "$cur" != "$last" ]; then
    printf '%s\n' "$cur"
    last="$cur"
  fi
done
