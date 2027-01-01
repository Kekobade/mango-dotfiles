#!/usr/bin/env bash
# mangocapture.sh — Native MangoWM capture suite inspired by HyprCapture (minimal, theme-matched).
# Features:
#   - Theme-matched slurp overlay (colors from mango/capture-theme.env, updated by theme.py)
#   - Region / Active Window / Full Screen / 3s Delay + swappy annotation editor
#   - Instant Copy & Save + result thumbnail notification (via gdbus -> mako)
#   - Pin screenshot to desktop (floating, borderless, draggable, zoomable GTK3 pin window)
#   - Color picker (click pixel -> copies #rrggbb hex)
#   - OCR text-to-clipboard (uses tesseract when installed)
#   - Screen recording: MP4 / MP4+audio / GIF / animated WebP (wf-recorder + ffmpeg)
#   - Last-capture actions: Open, Edit, Copy, Pin, Show folder, Trash (+ restore previous clipboard)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SHOT_DIR="$HOME/Pictures/Screenshots"
REC_DIR="$HOME/Videos/Recordings"
THEME_ENV="$ROOT/mango/capture-theme.env"
FUZZEL="$ROOT/scripts/fuzzel-open.sh"
NOTIFY="$ROOT/scripts/notify.sh"
PIN_SCRIPT="$ROOT/scripts/mangocapture-pin.py"
LAST_SHOT="$ROOT/.last-capture"
PREV_CLIP="$ROOT/.prev-clipboard"
REC_STATE="$ROOT/.recording-state"

mkdir -p "$SHOT_DIR" "$REC_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
SHOT_FILE="$SHOT_DIR/mango-$STAMP.png"
MODE="${1:-menu}"

# Load theme colors (defaults match warm-stone)
SLURP_BG="#11100f88"
SLURP_BORDER="#e5e0d6ff"
SLURP_SEL="#e5e0d618"
SLURP_BOX="#11100fdd"
if [ -f "$THEME_ENV" ]; then
  # shellcheck disable=SC1090
  source "$THEME_ENV"
fi

slurp_select() {
  slurp -d -w 1 -F "JetBrains Mono" \
    -b "$SLURP_BG" \
    -c "$SLURP_BORDER" \
    -s "$SLURP_SEL" \
    -B "$SLURP_BOX" "$@"
}

notify() {
  "$NOTIFY" "MangoCapture" "$1" "${2:-}" "${3:-4000}"
}

save_prev_clipboard() {
  wl-paste --no-newline > "$PREV_CLIP" 2>/dev/null || : > "$PREV_CLIP"
}

record_last_shot() {
  printf '%s\n' "$1" > "$LAST_SHOT"
}

is_recording() {
  pgrep -x wf-recorder >/dev/null 2>&1
}

stop_recording() {
  if ! is_recording; then
    notify "No active recording"
    exit 0
  fi
  pkill -INT -x wf-recorder || true
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
    is_recording || break
    sleep 0.1
  done

  if [ ! -f "$REC_STATE" ]; then
    notify "Recording saved in ~/Videos/Recordings/"
    exit 0
  fi

  local rec_fmt rec_raw rec_fps rec_res
  IFS='|' read -r rec_fmt rec_raw rec_fps rec_res < "$REC_STATE"
  rec_fps="${rec_fps:-60}"
  rec_res="${rec_res:-1080}"
  rm -f "$REC_STATE"

  if [ "$rec_fmt" = "gif" ] && [ -f "$rec_raw" ]; then
    local out="${rec_raw%.mp4}.gif"
    local gfps="$rec_fps"
    [ "$gfps" -gt 24 ] 2>/dev/null && gfps=24
    notify "Converting to GIF (${gfps}fps)..."
    ffmpeg -y -i "$rec_raw" \
      -vf "fps=${gfps},scale='min(960,iw)':-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer" \
      "$out" >/dev/null 2>&1 \
      && rm -f "$rec_raw" \
      && notify "GIF saved: $(basename "$out")" \
      || notify "GIF conversion failed; MP4 kept: $(basename "$rec_raw")"
  elif [ "$rec_fmt" = "webp" ] && [ -f "$rec_raw" ]; then
    local out="${rec_raw%.mp4}.webp"
    local wfps="$rec_fps"
    [ "$wfps" -gt 30 ] 2>/dev/null && wfps=30
    notify "Converting to animated WebP (${wfps}fps)..."
    ffmpeg -y -i "$rec_raw" -vf "fps=${wfps},scale='min(960,iw)':-1:flags=lanczos" \
      -vcodec libwebp_anim -loop 0 -q:v 75 -preset default -an "$out" >/dev/null 2>&1 \
      && rm -f "$rec_raw" \
      && notify "WebP saved: $(basename "$out")" \
      || notify "WebP conversion failed; MP4 kept: $(basename "$rec_raw")"
  else
    notify "Video saved: $(basename "$rec_raw")"
  fi
}

start_recording() {
  local fmt="${1:-mp4}"
  local with_audio="${2:-0}"
  local geom="${3:-}"
  local fps="${4:-60}"
  local res="${5:-1080}"
  local qual="${6:-balanced}"
  if is_recording; then
    stop_recording
    exit 0
  fi
  if ! command -v wf-recorder >/dev/null 2>&1; then
    notify "Install wf-recorder first: sudo dnf install wf-recorder"
    exit 1
  fi

  local ext="mp4"
  [ "$fmt" = "mkv" ] && ext="mkv"
  local crf="23"
  case "$qual" in
    high)  crf="18" ;;
    small) crf="28" ;;
  esac

  local vf="scale='trunc(iw/2)*2':'trunc(ih/2)*2',format=yuv420p"
  case "$res" in
    1080|720|480)
      vf="scale='trunc(iw*min(1,${res}/ih)/2)*2':'trunc(min(ih,${res})/2)*2',format=yuv420p"
      ;;
  esac

  local raw="$REC_DIR/mango-$STAMP.$ext"
  local logf="${XDG_RUNTIME_DIR:-/tmp}/mango-wf-recorder.log"
  local args=(-f "$raw" -r "$fps" -D -c libx264 -x yuv420p -p preset=ultrafast -p "crf=$crf" -F "$vf")
  [ -n "$geom" ] && args+=(-g "$geom")
  [ "$with_audio" = "1" ] && args+=(-a)
  printf '%s|%s|%s|%s\n' "$fmt" "$raw" "$fps" "$res" > "$REC_STATE"
  local rlabel="${res}p"
  [ "$res" = "native" ] && rlabel="native"
  notify "Recording ${rlabel} ${fps}fps (${fmt}) · Super+Alt+R or ● REC to stop"
  setsid wf-recorder "${args[@]}" >"$logf" 2>&1 </dev/null &
}

edit_capture() {
  local geom="${1:-}"
  save_prev_clipboard
  if [ -n "$geom" ]; then
    grim -g "$geom" "$SHOT_FILE"
  else
    grim "$SHOT_FILE"
  fi
  record_last_shot "$SHOT_FILE"
  if command -v swappy >/dev/null 2>&1; then
    swappy -f "$SHOT_FILE" -o "$SHOT_FILE"
    [ -f "$SHOT_FILE" ] && wl-copy --type image/png < "$SHOT_FILE"
    notify "Edited & copied: $(basename "$SHOT_FILE")" "$SHOT_FILE"
  else
    wl-copy --type image/png < "$SHOT_FILE"
    notify "Saved & copied: $(basename "$SHOT_FILE")" "$SHOT_FILE"
  fi
}

quick_capture() {
  local geom="${1:-}"
  save_prev_clipboard
  if [ -n "$geom" ]; then
    grim -g "$geom" "$SHOT_FILE"
  else
    grim "$SHOT_FILE"
  fi
  record_last_shot "$SHOT_FILE"
  wl-copy --type image/png < "$SHOT_FILE"
  notify "Saved & copied: $(basename "$SHOT_FILE")" "$SHOT_FILE"
}

pin_file() {
  local target="$1"
  [ -f "$target" ] || { notify "No capture found to pin"; exit 0; }
  setsid python3 "$PIN_SCRIPT" "$target" >/dev/null 2>&1 </dev/null &
}

active_window_geom() {
  python3 - <<'PY' 2>/dev/null || true
import json, subprocess
out = subprocess.check_output(["mmsg", "get", "focusing-client"], text=True, timeout=2)
d = json.loads(out)
c = d.get("client", d)
x, y, w, h = c.get("x"), c.get("y"), c.get("width"), c.get("height")
if all(isinstance(v, int) for v in (x, y, w, h)) and w > 0 and h > 0:
    print(f"{x},{y} {w}x{h}")
PY
}

pick_color() {
  local pt hex
  pt="$(slurp_select -p)" || exit 0
  [ -n "$pt" ] || exit 0
  hex="$(grim -g "$pt" -t ppm - | python3 -c '
import sys
data = sys.stdin.buffer.read()
# Skip 3 P6 header tokens (magic, width height, maxval)
idx = 0
tokens = 0
while tokens < 4 and idx < len(data):
    while idx < len(data) and data[idx] in b" \t\r\n": idx += 1
    if idx < len(data) and data[idx:idx+1] == b"#":
        while idx < len(data) and data[idx] != 10: idx += 1
        continue
    while idx < len(data) and data[idx] not in b" \t\r\n": idx += 1
    tokens += 1
while idx < len(data) and data[idx] in b" \t\r\n": idx += 1
rgb = data[idx:idx+3]
if len(rgb) == 3:
    print(f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}")
')"
  if [ -n "$hex" ]; then
    printf '%s' "$hex" | wl-copy
    notify "Copied color: $hex"
  fi
}

ocr_region() {
  if ! command -v tesseract >/dev/null 2>&1; then
    notify "OCR needs tesseract: sudo dnf install tesseract tesseract-langpack-eng"
    exit 1
  fi
  local geom tmp text
  geom="$(slurp_select)" || exit 0
  [ -n "$geom" ] || exit 0
  tmp="$(mktemp --suffix=.png)"
  trap 'rm -f "$tmp"' EXIT
  grim -g "$geom" "$tmp"
  text="$(tesseract "$tmp" stdout 2>/dev/null || true)"
  if [ -n "$text" ]; then
    printf '%s' "$text" | wl-copy
    notify "OCR text copied (${#text} chars)"
  else
    notify "No text recognized in selection"
  fi
}

last_file() {
  [ -f "$LAST_SHOT" ] && cat "$LAST_SHOT" || true
}

if [ "$MODE" = "rec-toggle" ]; then
  if is_recording; then
    stop_recording
    exit 0
  fi
  exec python3 "$ROOT/scripts/spectacle-overlay.py" --record
fi

if [ "$MODE" = "overlay" ]; then
  exec python3 "$ROOT/scripts/spectacle-overlay.py"
fi

if [ "$MODE" = "menu" ]; then
  items=()
  if is_recording; then
    items+=("Stop recording (save)")
  fi
  items+=(
    "Region + Edit (arrows, text, blur)"
    "Active Window + Edit"
    "Full Screen + Edit"
    "Full Screen (3s delay) + Edit"
    "Region -> Copy & Save (instant)"
    "Full Screen -> Copy & Save (instant)"
    "Pin Region to Desktop"
    "Color Picker (copy #hex)"
    "OCR Text from Region"
    "Record Region (MP4)"
    "Record Region + Audio (MP4)"
    "Record Region (GIF)"
    "Record Region (animated WebP)"
    "Record Full Screen (MP4)"
    "Record Full Screen + Audio (MP4)"
  )
  lf="$(last_file)"
  if [ -n "$lf" ] && [ -f "$lf" ]; then
    items+=(
      "Last: Open"
      "Last: Edit"
      "Last: Copy"
      "Last: Pin"
      "Last: Open Folder"
      "Last: Move to Trash (restore clipboard)"
    )
  fi
  choice="$(printf '%s\n' "${items[@]}" | "$FUZZEL" --dmenu --prompt="capture > " --lines=14 --width=46 || true)"
  [ -n "$choice" ] || exit 0
  case "$choice" in
    "Stop recording"*)                MODE="rec-stop" ;;
    "Region + Edit"*)                 MODE="region" ;;
    "Active Window + Edit")           MODE="active" ;;
    "Full Screen + Edit")             MODE="full" ;;
    "Full Screen (3s delay)"*)        MODE="delay3" ;;
    "Region -> Copy"*)                MODE="quick" ;;
    "Full Screen -> Copy"*)           MODE="full-quick" ;;
    "Pin Region to Desktop")          MODE="pin" ;;
    "Color Picker"*)                  MODE="color" ;;
    "OCR Text"*)                      MODE="ocr" ;;
    "Record Region (MP4)")            MODE="rec-region" ;;
    "Record Region + Audio"*)         MODE="rec-region-audio" ;;
    "Record Region (GIF)")            MODE="rec-gif" ;;
    "Record Region (animated WebP)")  MODE="rec-webp" ;;
    "Record Full Screen (MP4)")       MODE="rec-full" ;;
    "Record Full Screen + Audio"*)    MODE="rec-full-audio" ;;
    "Last: Open Folder")              MODE="last-folder" ;;
    "Last: Open")                     MODE="last-open" ;;
    "Last: Edit")                     MODE="last-edit" ;;
    "Last: Copy")                     MODE="last-copy" ;;
    "Last: Pin")                      MODE="last-pin" ;;
    "Last: Move to Trash"*)           MODE="last-trash" ;;
    *) exit 0 ;;
  esac
fi

case "$MODE" in
  region)
    geom="$(slurp_select)" || exit 0
    [ -n "$geom" ] && edit_capture "$geom"
    ;;
  active)
    geom="$(active_window_geom)"
    [ -z "$geom" ] && { geom="$(slurp_select)" || exit 0; }
    [ -n "$geom" ] && edit_capture "$geom"
    ;;
  full)
    edit_capture ""
    ;;
  delay3)
    notify "Capturing in 3 seconds..."
    sleep 3
    edit_capture ""
    ;;
  quick)
    geom="$(slurp_select)" || exit 0
    [ -n "$geom" ] && quick_capture "$geom"
    ;;
  full-quick)
    quick_capture ""
    ;;
  pin)
    geom="$(slurp_select)" || exit 0
    [ -n "$geom" ] || exit 0
    grim -g "$geom" "$SHOT_FILE"
    record_last_shot "$SHOT_FILE"
    pin_file "$SHOT_FILE"
    ;;
  color)
    pick_color
    ;;
  ocr)
    ocr_region
    ;;
  rec-region)
    geom="$(slurp_select)" || exit 0
    [ -n "$geom" ] && start_recording mp4 0 "$geom"
    ;;
  rec-region-audio)
    geom="$(slurp_select)" || exit 0
    [ -n "$geom" ] && start_recording mp4 1 "$geom"
    ;;
  rec-gif)
    geom="$(slurp_select)" || exit 0
    [ -n "$geom" ] && start_recording gif 0 "$geom"
    ;;
  rec-webp)
    geom="$(slurp_select)" || exit 0
    [ -n "$geom" ] && start_recording webp 0 "$geom"
    ;;
  rec-full)
    start_recording mp4 0 ""
    ;;
  rec-full-audio)
    start_recording mp4 1 ""
    ;;
  rec-custom)
    fmt="${2:-mp4}"
    with_audio="${3:-0}"
    geom="${4:-}"
    delay="${5:-0}"
    fps="${6:-60}"
    res="${7:-1080}"
    qual="${8:-balanced}"
    if [ "$delay" -gt 0 ] 2>/dev/null; then
      notify "Recording in ${delay}s..."
      sleep "$delay"
    fi
    start_recording "$fmt" "$with_audio" "$geom" "$fps" "$res" "$qual"
    ;;
  rec-stop)
    stop_recording
    ;;
  last-open)
    lf="$(last_file)"
    [ -n "$lf" ] && [ -f "$lf" ] && setsid xdg-open "$lf" >/dev/null 2>&1 </dev/null &
    ;;
  last-edit)
    lf="$(last_file)"
    [ -n "$lf" ] && [ -f "$lf" ] && swappy -f "$lf" -o "$lf"
    ;;
  last-copy)
    lf="$(last_file)"
    if [ -n "$lf" ] && [ -f "$lf" ]; then
      wl-copy --type image/png < "$lf"
      notify "Copied: $(basename "$lf")" "$lf"
    fi
    ;;
  last-pin)
    pin_file "$(last_file)"
    ;;
  last-folder)
    setsid xdg-open "$SHOT_DIR" >/dev/null 2>&1 </dev/null &
    ;;
  last-trash)
    lf="$(last_file)"
    if [ -n "$lf" ] && [ -f "$lf" ]; then
      gio trash "$lf"
      rm -f "$LAST_SHOT"
      if [ -f "$PREV_CLIP" ]; then
        wl-copy < "$PREV_CLIP" 2>/dev/null || true
      fi
      notify "Moved to Trash & restored clipboard"
    fi
    ;;
  --list-modes)
    echo "overlay menu region active full delay3 quick full-quick pin color ocr rec-region rec-region-audio rec-gif rec-webp rec-full rec-full-audio rec-custom rec-stop rec-toggle last-open last-edit last-copy last-pin last-folder last-trash"
    ;;
  *)
    echo "Usage: $0 <mode> (try --list-modes)" >&2
    exit 1
    ;;
esac
