#!/usr/bin/env python3
"""Fixed-width, multi-style cava sound bar for Waybar (live-switchable, zero restart).

Styles (stored in ~/.config/.cava-style or <repo>/.cava-style):
  blocks   ▁▂▃▄▅▆▇█  (sharp equalizer, 84x14px exact)
  wave     ···│││··· (symmetric centered thin waveform, max 96x15px <= 100px box)
  braille  ⠀⣀⣤⣶⣿    (dense Braille meter, 84x13px exact)
  dots     ⠀⡀⡄⡆⡇⣇⣧⣷⣿ (single-column dot bars, 84x13px exact)
  shade     ░▒▓█     (minimal analog shade meter, 84x14px exact)
  off                (hidden, 0% CPU)

Usage:
  media-cava.py              Stream JSON lines for Waybar
  media-cava.py --set STYLE  Switch style live (instant, no Waybar restart)
  media-cava.py --next       Cycle to the next style live
  media-cava.py --current    Print active style
  media-cava.py --check      Self-check
"""
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLE_FILE = os.path.join(ROOT, ".cava-style")
STYLES = ["blocks", "wave", "braille", "dots", "shade", "off"]

N_BARS = 14
N_WAVE = 14
WAVE_LVLS = [
    ("·", 6000, 900),
    ("│", 3200, 2200),
    ("│", 4000, 1800),
    ("│", 4800, 1400),
    ("│", 5600, 1000),
    ("│", 6400, 600),
    ("│", 7200, 200),
    ("│", 7800, -100),
]
WAVE_TAPER = [0.45 + 0.55 * math.sin(math.pi * (i + 0.5) / N_WAVE) ** 0.7 for i in range(N_WAVE)]

GLYPH_SETS = {
    "blocks": "▁▂▃▄▅▆▇█",
    "braille": "⣀⣤⣶⣿",
    "dots": "·⡀⡄⡆⡇⣇⣧⣷⣿",
    "shade": "·░▒▓█",
}

stop_flag = threading.Event()
playing_flag = threading.Event()
cava_proc = None


def read_style():
    try:
        with open(STYLE_FILE, "r", encoding="utf-8") as f:
            st = f.read().strip().lower()
            if st in STYLES:
                return st
    except OSError:
        pass
    return "blocks"


def write_style(st):
    if st not in STYLES:
        raise SystemExit(f"Unknown style '{st}'. Choose: {', '.join(STYLES)}")
    with open(STYLE_FILE, "w", encoding="utf-8") as f:
        f.write(st + "\n")
    print(st)


def make_cava_cfg(bars):
    return f"""
[general]
bars = {bars}
framerate = 16
sensitivity = 115
autosens = 1
[input]
method = pulse
source = auto
[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 100
bar_delimiter = 59
frame_delimiter = 10
[smoothing]
monstercat = 1
waves = 0
integral = 75
"""


def render_style(style, values):
    if style == "wave":
        vals = (values + [0] * N_WAVE)[:N_WAVE]
        parts = []
        for idx, raw in enumerate(vals):
            norm = min(1.0, max(0.0, raw / 100.0)) ** 0.8
            lvl = max(0, min(7, int(round(norm * 7.0 * WAVE_TAPER[idx]))))
            ch, sz, rise = WAVE_LVLS[lvl]
            parts.append(f"<span size='{sz}' rise='{rise}'>{ch}</span>")
        return "".join(parts)

    glyphs = GLYPH_SETS.get(style, GLYPH_SETS["blocks"])
    top = len(glyphs) - 1
    vals = (values + [0] * N_BARS)[:N_BARS]
    out = []
    for raw in vals:
        norm = min(1.0, max(0.0, raw / 100.0)) ** 0.82
        lvl = max(0, min(top, int(round(norm * top))))
        out.append(glyphs[lvl])
    return "".join(out)


def handle_sig(_sig, _frame):
    stop_flag.set()
    if cava_proc is not None and cava_proc.poll() is None:
        try:
            cava_proc.terminate()
        except OSError:
            pass


def emit(text, cls="playing"):
    sys.stdout.write(json.dumps({"text": text, "class": cls}) + "\n")
    sys.stdout.flush()


def is_any_playing():
    try:
        out = subprocess.check_output(
            ["playerctl", "-a", "status"], text=True, stderr=subprocess.DEVNULL, timeout=1.0
        )
        return any(line.strip() == "Playing" for line in out.splitlines())
    except Exception:
        return False


def monitor_playing():
    while not stop_flag.is_set():
        if read_style() != "off" and is_any_playing():
            playing_flag.set()
        else:
            playing_flag.clear()
            if cava_proc is not None and cava_proc.poll() is None:
                try:
                    cava_proc.terminate()
                except OSError:
                    pass
        stop_flag.wait(1.0)


def run_stream():
    global cava_proc
    signal.signal(signal.SIGTERM, handle_sig)
    signal.signal(signal.SIGINT, handle_sig)
    threading.Thread(target=monitor_playing, daemon=True).start()

    hidden_sent = False
    while not stop_flag.is_set():
        style = read_style()
        if style == "off" or not playing_flag.is_set():
            if not hidden_sent:
                emit("", "hidden")
                hidden_sent = True
            stop_flag.wait(0.25)
            continue

        hidden_sent = False
        nbars = N_WAVE if style == "wave" else N_BARS
        with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False, encoding="utf-8") as tf:
            tf.write(make_cava_cfg(nbars))
            cfg_path = tf.name

        try:
            cava_proc = subprocess.Popen(
                ["cava", "-p", cfg_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
            last_txt = None
            cur_style = style
            while not stop_flag.is_set() and playing_flag.is_set():
                new_style = read_style()
                if new_style == "off":
                    break
                cur_style = new_style

                line = cava_proc.stdout.readline()
                if not line:
                    break
                raw = [x for x in line.strip().split(";") if x != ""]
                if not raw:
                    continue
                try:
                    vals = [int(x) for x in raw]
                except ValueError:
                    continue
                txt = render_style(cur_style, vals)
                if txt != last_txt:
                    last_txt = txt
                    emit(txt, "playing")
        except FileNotFoundError:
            emit("", "hidden")
            return 0
        finally:
            if cava_proc is not None and cava_proc.poll() is None:
                cava_proc.terminate()
                try:
                    cava_proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    cava_proc.kill()
            cava_proc = None
            try:
                os.remove(cfg_path)
            except OSError:
                pass
        if not playing_flag.is_set() or read_style() == "off":
            if not hidden_sent:
                emit("", "hidden")
                hidden_sent = True
        time.sleep(0.05)
    return 0


def main():
    args = sys.argv[1:]
    if not args:
        return run_stream()
    if args[0] == "--current":
        print(read_style())
        return 0
    if args[0] == "--set" and len(args) >= 2:
        write_style(args[1].lower())
        return 0
    if args[0] == "--next":
        cur = read_style()
        idx = (STYLES.index(cur) + 1) % len(STYLES)
        write_style(STYLES[idx])
        return 0
    if args[0] == "--check":
        cur = read_style()
        sample = render_style("blocks", [0, 15, 30, 50, 75, 95, 100, 100, 95, 75, 50, 30, 15, 0])
        print(f"OK: style={cur} styles={STYLES} sample={sample} playing={is_any_playing()}")
        return 0
    print("Usage: media-cava.py [--set STYLE|--next|--current|--check]", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
