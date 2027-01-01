#!/usr/bin/env python3
"""Streaming centered-waveform audio visualizer for Waybar powered by cava.

Runs cava ONLY while a player is actively Playing (0% CPU when paused/idle).
Uses cava stereo mode (naturally symmetric, peaks in center, tapers at edges)
with Pango-sized thin vertical bars dead-centered inside a rounded pill.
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

N_BARS = 22  # even count for cava stereo mode (naturally symmetric around center)
# Pango size (1024ths of pt) & positive rise so every bar centers vertically around midline.
LEVEL_STYLES = [
    ("·", 6400, 300),    # 0: quiet dot
    ("│", 3000, 2200),   # 1
    ("│", 4000, 1750),   # 2
    ("│", 5000, 1300),   # 3
    ("│", 6000, 850),    # 4
    ("│", 7000, 400),    # 5
    ("│", 8000, -50),    # 6
    ("│", 8800, -400),   # 7: tallest peak (fits cleanly inside 20px pill)
]
TAPER = [0.42 + 0.58 * math.sin(math.pi * (i + 0.5) / N_BARS) ** 0.7 for i in range(N_BARS)]

CAVA_CFG = f"""
[general]
bars = {N_BARS}
framerate = 20
sensitivity = 120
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
integral = 65
"""

stop_flag = threading.Event()
playing_flag = threading.Event()
cava_proc = None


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
        if is_any_playing():
            playing_flag.set()
        else:
            playing_flag.clear()
            if cava_proc is not None and cava_proc.poll() is None:
                try:
                    cava_proc.terminate()
                except OSError:
                    pass
        stop_flag.wait(1.5)


def format_wave(values):
    vals = (values + [0] * N_BARS)[:N_BARS]
    parts = []
    for idx, raw in enumerate(vals):
        # Scale 0..100 -> 0..7 with mild compression so quiet passages still visibly breathe.
        norm = min(1.0, max(0.0, raw / 100.0)) ** 0.78
        lvl = max(0, min(7, int(round(norm * 7.0 * TAPER[idx]))))
        ch, sz, rise = LEVEL_STYLES[lvl]
        if rise:
            parts.append(f"<span size='{sz}' rise='{rise}'>{ch}</span>")
        else:
            parts.append(f"<span size='{sz}'>{ch}</span>")
    return "".join(parts)


def main():
    global cava_proc
    signal.signal(signal.SIGTERM, handle_sig)
    signal.signal(signal.SIGINT, handle_sig)

    if "--check" in sys.argv:
        sample = format_wave([5, 12, 22, 35, 50, 68, 80, 90, 72, 55, 40, 40, 55, 72, 90, 80, 68, 50, 35, 22, 12, 5])
        print(f"OK: bars={N_BARS} len={len(sample)} playing={is_any_playing()}")
        return 0

    t = threading.Thread(target=monitor_playing, daemon=True)
    t.start()

    with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False, encoding="utf-8") as tf:
        tf.write(CAVA_CFG)
        cfg_path = tf.name

    try:
        hidden_sent = False
        while not stop_flag.is_set():
            if not playing_flag.is_set():
                if not hidden_sent:
                    emit("", "hidden")
                    hidden_sent = True
                stop_flag.wait(0.4)
                continue

            hidden_sent = False
            try:
                cava_proc = subprocess.Popen(
                    ["cava", "-p", cfg_path],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    bufsize=1,
                )
            except FileNotFoundError:
                emit("", "hidden")
                return 0

            last_txt = None
            while not stop_flag.is_set() and playing_flag.is_set():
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
                txt = format_wave(vals)
                if txt != last_txt:
                    last_txt = txt
                    emit(txt, "playing")

            if cava_proc is not None and cava_proc.poll() is None:
                cava_proc.terminate()
                try:
                    cava_proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    cava_proc.kill()
            cava_proc = None
            if not playing_flag.is_set() and not hidden_sent:
                emit("", "hidden")
                hidden_sent = True
            time.sleep(0.1)
    finally:
        if cava_proc is not None and cava_proc.poll() is None:
            try:
                cava_proc.terminate()
            except OSError:
                pass
        try:
            os.remove(cfg_path)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
