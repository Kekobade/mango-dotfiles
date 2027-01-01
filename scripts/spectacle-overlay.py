#!/usr/bin/env python3
"""KDE Spectacle-style native Wayland screenshot & recording overlay for MangoWM.

Reuses the active MangoWM theme from scripts/panels/base.py and existing system tools
(grim, wl-copy, wf-recorder, ffmpeg, Pillow, Cairo, GTK3, GtkLayerShell).
"""
import io
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import cairo
from PIL import Image

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("GLib", "2.0")
gi.require_version("GLibUnix", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, GLibUnix, Gtk, GtkLayerShell

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, os.path.join(SCRIPTS, "panels"))
from base import RUNTIME_DIR, load_theme, notify  # noqa: E402

SHOT_DIR = os.path.expanduser("~/Pictures/Screenshots")
LAST_SHOT = os.path.join(ROOT, ".last-capture")
PREV_CLIP = os.path.join(ROOT, ".prev-clipboard")
MANGOCAPTURE_SH = os.path.join(SCRIPTS, "mangocapture.sh")
PIN_SCRIPT = os.path.join(SCRIPTS, "mangocapture-pin.py")
PID_FILE = os.path.join(RUNTIME_DIR, "mango-spectacle.pid")

HANDLE_R = 6
MIN_SEL = 8
BAR_MARGIN = 18

PALETTE = [
    ("accent", None),
    ("red", "#e05f5f"),
    ("amber", "#e0b85f"),
    ("green", "#6cc48c"),
    ("blue", "#6ba8e5"),
    ("white", "#f2f2f2"),
    ("black", "#151515"),
]
SIZES = [("S", 2), ("M", 4), ("L", 7)]
DELAYS = [0, 3, 5]
REC_PREFS = os.path.expanduser("~/.cache/mango-rec-prefs.json")
REC_QUALITIES = [("high", "High"), ("balanced", "Bal"), ("small", "Small")]


def load_rec_prefs():
    defaults = {"fmt": "mp4", "res": "1080", "fps": 60, "qual": "balanced", "audio": False}
    try:
        if os.path.exists(REC_PREFS):
            with open(REC_PREFS, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                defaults.update({k: d[k] for k in defaults if k in d})
    except Exception:
        pass
    return defaults


def save_rec_prefs(prefs):
    try:
        os.makedirs(os.path.dirname(REC_PREFS), exist_ok=True)
        with open(REC_PREFS, "w", encoding="utf-8") as f:
            json.dump(prefs, f)
    except Exception:
        pass


def hex_to_rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    except ValueError:
        return 0.9, 0.9, 0.9


def save_prev_clipboard():
    try:
        out = subprocess.run(["wl-paste", "--no-newline"], capture_output=True, timeout=1.5)
        with open(PREV_CLIP, "wb") as f:
            f.write(out.stdout if out.returncode == 0 else b"")
    except Exception:
        pass


def copy_png_bytes(data):
    subprocess.run(["wl-copy", "--type", "image/png"], input=data, check=False)


def record_last_shot(path):
    os.makedirs(SHOT_DIR, exist_ok=True)
    with open(LAST_SHOT, "w", encoding="utf-8") as f:
        f.write(f"{path}\n")


def default_shot_path():
    os.makedirs(SHOT_DIR, exist_ok=True)
    return os.path.join(SHOT_DIR, f"mango-{time.strftime('%Y%m%d-%H%M%S')}.png")


def pil_to_cairo_surface(im):
    buf = bytearray(im.convert("RGBA").tobytes("raw", "BGRA"))
    w, h = im.size
    return cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, w, h, w * 4), buf


def capture_screen_pil():
    # Uncompressed PPM is ~4.7x faster than PNG here for instant overlay launch.
    raw = subprocess.check_output(["grim", "-t", "ppm", "-"], timeout=5)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def get_active_window_rect():
    try:
        out = subprocess.check_output(["mmsg", "get", "focusing-client"], text=True, timeout=2)
        d = json.loads(out)
        c = d.get("client", d)
        x, y, w, h = c.get("x"), c.get("y"), c.get("width"), c.get("height")
        if all(isinstance(v, int) for v in (x, y, w, h)) and w > 0 and h > 0:
            return (x, y, w, h)
    except Exception:
        pass
    return None


def norm_rect(x1, y1, x2, y2):
    x = min(x1, x2)
    y = min(y1, y2)
    return (x, y, abs(x2 - x1), abs(y2 - y1))


def clamp_rect(rect, max_w, max_h):
    x, y, w, h = rect
    w = max(MIN_SEL, min(int(w), max_w))
    h = max(MIN_SEL, min(int(h), max_h))
    x = max(0, min(int(x), max_w - w))
    y = max(0, min(int(y), max_h - h))
    return (x, y, w, h)


def draw_annotation(cr, ann, src_pil, ox=0, oy=0):
    kind = ann["kind"]
    r, g, b = hex_to_rgb(ann["color"])
    lw = ann["size"]
    cr.save()
    if kind == "rect":
        x, y, w, h = norm_rect(*ann["pts"])
        cr.set_source_rgb(r, g, b)
        cr.set_line_width(lw)
        cr.rectangle(x - ox, y - oy, w, h)
        cr.stroke()
    elif kind == "arrow":
        x1, y1, x2, y2 = ann["pts"]
        x1, y1, x2, y2 = x1 - ox, y1 - oy, x2 - ox, y2 - oy
        cr.set_source_rgb(r, g, b)
        cr.set_line_width(lw)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(x1, y1)
        cr.line_to(x2, y2)
        cr.stroke()
        ang = math.atan2(y2 - y1, x2 - x1)
        head = max(10, lw * 3.2)
        cr.move_to(x2, y2)
        cr.line_to(x2 - head * math.cos(ang - 0.48), y2 - head * math.sin(ang - 0.48))
        cr.line_to(x2 - head * math.cos(ang + 0.48), y2 - head * math.sin(ang + 0.48))
        cr.close_path()
        cr.fill()
    elif kind in ("pen", "highlight"):
        pts = ann["pts"]
        if len(pts) < 2:
            cr.restore()
            return
        if kind == "highlight":
            cr.set_source_rgba(r, g, b, 0.36)
            cr.set_line_width(max(12, lw * 4.2))
        else:
            cr.set_source_rgb(r, g, b)
            cr.set_line_width(lw)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(pts[0][0] - ox, pts[0][1] - oy)
        for px, py in pts[1:]:
            cr.line_to(px - ox, py - oy)
        cr.stroke()
    elif kind == "blur":
        x, y, w, h = norm_rect(*ann["pts"])
        sw, sh = src_pil.size
        cx1, cy1 = max(0, int(x)), max(0, int(y))
        cx2, cy2 = min(sw, int(x + w)), min(sh, int(y + h))
        if cx2 - cx1 >= 2 and cy2 - cy1 >= 2:
            key = (cx1, cy1, cx2, cy2, lw)
            cached = ann.get("_blur_cache")
            if cached is not None and cached[0] == key:
                surf = cached[1]
            else:
                crop = src_pil.crop((cx1, cy1, cx2, cy2))
                block = max(6, int(lw * 2.5))
                dw = max(1, (cx2 - cx1) // block)
                dh = max(1, (cy2 - cy1) // block)
                pix = crop.resize((dw, dh), Image.Resampling.BILINEAR).resize(
                    (cx2 - cx1, cy2 - cy1), Image.Resampling.NEAREST
                )
                surf, keep = pil_to_cairo_surface(pix)
                ann["_blur_cache"] = (key, surf, keep)
            cr.set_source_surface(surf, cx1 - ox, cy1 - oy)
            cr.paint()
    elif kind == "text":
        tx, ty = ann["pts"]
        text = ann.get("text", "")
        if text:
            font_sz = 13 + lw * 2
            cr.select_font_face("JetBrains Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(font_sz)
            ext = cr.text_extents(text)
            pad = 4
            cr.set_source_rgba(0, 0, 0, 0.55)
            cr.rectangle(tx - ox - pad, ty - oy - ext.height - pad, ext.width + pad * 2, ext.height + pad * 2 + 4)
            cr.fill()
            cr.set_source_rgb(r, g, b)
            cr.move_to(tx - ox, ty - oy)
            cr.show_text(text)
    cr.restore()


def build_css(t):
    swatches = []
    for name, hx in PALETTE:
        col = t["ACCENT"] if hx is None else hx
        swatches.append(f"button.swatch-{name} {{ background-color: {col}; border: 1px solid {t['BORDER']}; min-width: 16px; min-height: 16px; padding: 0; }}")
        swatches.append(f"button.swatch-{name}.active {{ border: 2px solid {t['FG']}; }}")
    return f"""
    * {{ outline: none; box-shadow: none; }}
    .hud-bar {{
        background-color: {t['BG']};
        color: {t['FG']};
        border: 1px solid {t['BORDER_ACTIVE']};
        padding: 6px 8px;
        font-family: "JetBrains Mono", "FiraCode Nerd Font", monospace;
        font-size: 10px;
    }}
    .hud-hint {{
        background-color: {t['BG']};
        color: {t['FG']};
        border: 1px solid {t['BORDER_ACTIVE']};
        padding: 5px 10px;
        font-family: "JetBrains Mono", "FiraCode Nerd Font", monospace;
        font-size: 11px;
    }}
    .hud-sep {{
        background-color: {t['BORDER']};
        min-width: 1px;
        margin: 2px 4px;
    }}
    .hud-muted {{
        color: {t['MUTED']};
        font-size: 10px;
    }}
    button {{
        background-color: {t['BG_ALT']};
        background-image: none;
        color: {t['FG']};
        border: 1px solid {t['BORDER']};
        border-radius: 0px;
        padding: 3px 8px;
        min-height: 24px;
        font-family: "JetBrains Mono", "FiraCode Nerd Font", monospace;
        font-size: 10px;
    }}
    button:hover {{
        border-color: {t['ACCENT']};
        color: {t['ACCENT']};
    }}
    button.tool-btn {{
        min-width: 28px;
        padding: 3px 6px;
        font-size: 12px;
    }}
    button.active {{
        background-color: {t['ACCENT']};
        color: {t['ACCENT_FG']};
        border-color: {t['ACCENT']};
    }}
    button.active:hover {{
        color: {t['ACCENT_FG']};
    }}
    button.rec-active {{
        background-color: {t['URGENT']};
        color: {t['BG']};
        border-color: {t['URGENT']};
    }}
    button.rec-active:hover {{
        color: {t['BG']};
    }}
    button.danger:hover {{
        border-color: {t['URGENT']};
        color: {t['URGENT']};
    }}
    entry.inline-text {{
        background-color: {t['BG']};
        color: {t['FG']};
        border: 1px solid {t['ACCENT']};
        border-radius: 0px;
        padding: 2px 6px;
        font-family: "JetBrains Mono", monospace;
        font-size: 13px;
        font-weight: bold;
    }}
    {chr(10).join(swatches)}
    """.encode("utf-8")


def acquire_pid():
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, "r", encoding="utf-8") as f:
                old = int(f.read().strip())
            if old != os.getpid():
                try:
                    os.kill(old, signal.SIGTERM)
                    return False
                except ProcessLookupError:
                    pass
        except Exception:
            pass
    with open(PID_FILE, "w", encoding="utf-8") as f:
        f.write(f"{os.getpid()}\n")
    return True


def release_pid():
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, "r", encoding="utf-8") as f:
                pid = int(f.read().strip())
            if pid == os.getpid():
                os.remove(PID_FILE)
    except Exception:
        pass


class SpectacleOverlay(Gtk.Window):
    def __init__(self, start_record=False):
        super().__init__(title="mango-spectacle")
        self.theme = load_theme()
        self.bg_pil = capture_screen_pil()
        self.bg_w, self.bg_h = self.bg_pil.size
        self.bg_surf, self._bg_buf = pil_to_cairo_surface(self.bg_pil)
        self.active_win_rect = get_active_window_rect()

        self.sel = None  # (x, y, w, h)
        self.mode = "record" if start_record else "region"  # region | window | full | record
        self.tool = "select"  # select | rect | arrow | pen | highlight | blur | text | dropper
        self.color_name = "accent"
        self.stroke_idx = 1  # M
        self.delay_idx = 0   # 0s
        rp = load_rec_prefs()
        self.rec_fmt = rp["fmt"]
        self.rec_res = str(rp["res"])
        self.rec_fps = int(rp["fps"])
        self.rec_qual = rp["qual"]
        self.rec_audio = bool(rp["audio"])

        self.annotations = []
        self.redo_stack = []
        self._draft = None
        self._drag_kind = None  # create | move | resize:<edge> | annotate
        self._drag_start = (0, 0)
        self._drag_orig_sel = None
        self._text_pos = None
        self._closing = False
        self._post_cmd = None
        self._hud_at_top = False

        provider = Gtk.CssProvider()
        provider.load_from_data(build_css(self.theme))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "mango-spectacle")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_exclusive_zone(self, -1)
        for edge in (
            GtkLayerShell.Edge.TOP,
            GtkLayerShell.Edge.BOTTOM,
            GtkLayerShell.Edge.LEFT,
            GtkLayerShell.Edge.RIGHT,
        ):
            GtkLayerShell.set_anchor(self, edge, True)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)

        self.overlay = Gtk.Overlay()
        self.add(self.overlay)

        self.canvas = Gtk.DrawingArea()
        self.canvas.set_size_request(self.bg_w, self.bg_h)
        self.canvas.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.canvas.connect("draw", self.on_draw)
        self.canvas.connect("button-press-event", self.on_press)
        self.canvas.connect("motion-notify-event", self.on_motion)
        self.canvas.connect("button-release-event", self.on_release)
        self.overlay.add(self.canvas)

        # Inline hint pill when nothing is selected yet
        self.hint_lbl = Gtk.Label(label="Drag to select region  ·  Enter: full screen  ·  Esc: cancel")
        self.hint_lbl.get_style_context().add_class("hud-hint")
        self.hint_lbl.set_halign(Gtk.Align.CENTER)
        self.hint_lbl.set_valign(Gtk.Align.CENTER)
        self.hint_lbl.set_no_show_all(True)
        self.overlay.add_overlay(self.hint_lbl)
        self.overlay.set_overlay_pass_through(self.hint_lbl, True)

        # Floating Spectacle-style HUD toolbar
        self.hud = self._build_hud()
        self.hud.set_halign(Gtk.Align.CENTER)
        self.hud.set_valign(Gtk.Align.END)
        self.hud.set_margin_bottom(BAR_MARGIN)
        self.overlay.add_overlay(self.hud)

        # Floating inline text entry (shown only when placing text annotation)
        self.text_entry = Gtk.Entry()
        self.text_entry.get_style_context().add_class("inline-text")
        self.text_entry.set_halign(Gtk.Align.START)
        self.text_entry.set_valign(Gtk.Align.START)
        self.text_entry.set_width_chars(18)
        self.text_entry.connect("activate", self._commit_text)
        self.text_entry.connect("key-press-event", self._on_text_key)
        self.text_entry.set_no_show_all(True)
        self.overlay.add_overlay(self.text_entry)

        self.connect("key-press-event", self.on_key)
        self.connect("destroy", self._on_destroy)
        self._sync_ui()

    def _cur_color(self):
        for name, hx in PALETTE:
            if name == self.color_name:
                return self.theme["ACCENT"] if hx is None else hx
        return self.theme["ACCENT"]

    def _build_hud(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        outer.get_style_context().add_class("hud-bar")

        # Row 1: capture modes, delay, divider, annotation tools
        r1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.mode_btns = {}
        for mkey, label, tip in [
            ("region", "Region", "Drag rectangular region (1)"),
            ("window", "Window", "Select active window"),
            ("full", "Full", "Select full screen"),
            ("record", "Record", "Switch to screen recording"),
        ]:
            b = Gtk.Button(label=label)
            b.set_tooltip_text(tip)
            b.connect("clicked", self._set_mode, mkey)
            r1.pack_start(b, False, False, 0)
            self.mode_btns[mkey] = b

        sep1 = Gtk.Box()
        sep1.get_style_context().add_class("hud-sep")
        r1.pack_start(sep1, False, False, 2)

        self.tool_btns = {}
        self.tool_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        for tkey, icon, tip in [
            ("select", "\U000f01bf", "Select / Move & resize (v)"),
            ("rect", "\u25a1", "Rectangle (r)"),
            ("arrow", "\u2197", "Arrow (a)"),
            ("pen", "\U000f03eb", "Pen (p)"),
            ("highlight", "\U000f0652", "Highlighter (h)"),
            ("blur", "\U000f00b5", "Blur / pixelate (b)"),
            ("text", "\U000f0284", "Text (t)"),
            ("dropper", "\U000f020a", "Color picker #hex (c)"),
        ]:
            b = Gtk.Button(label=icon)
            b.get_style_context().add_class("tool-btn")
            b.set_tooltip_text(tip)
            b.connect("clicked", self._set_tool, tkey)
            self.tool_box.pack_start(b, False, False, 0)
            self.tool_btns[tkey] = b
        r1.pack_start(self.tool_box, False, False, 0)

        self.delay_btn = Gtk.Button(label="Delay: 0s")
        self.delay_btn.set_tooltip_text("Capture delay (cycles 0s / 3s / 5s)")
        self.delay_btn.connect("clicked", self._cycle_delay)
        r1.pack_end(self.delay_btn, False, False, 0)
        outer.pack_start(r1, False, False, 0)

        # Row 2a: annotation style + screenshot actions
        self.shot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.swatch_btns = {}
        for name, _hx in PALETTE:
            b = Gtk.Button(label="")
            b.get_style_context().add_class(f"swatch-{name}")
            b.set_tooltip_text(name)
            b.connect("clicked", self._set_color, name)
            self.shot_row.pack_start(b, False, False, 0)
            self.swatch_btns[name] = b

        sep2 = Gtk.Box()
        sep2.get_style_context().add_class("hud-sep")
        self.shot_row.pack_start(sep2, False, False, 2)

        self.size_btns = []
        for idx, (lbl, _w) in enumerate(SIZES):
            b = Gtk.Button(label=lbl)
            b.set_tooltip_text(f"Stroke size {lbl}")
            b.connect("clicked", self._set_size, idx)
            self.shot_row.pack_start(b, False, False, 0)
            self.size_btns.append(b)

        for icon, tip, fn in [
            ("\U000f054c", "Undo (Ctrl+Z)", self.undo),
            ("\U000f044e", "Redo (Ctrl+Y)", self.redo),
            ("\U000f01b4", "Clear annotations", self.clear_anns),
        ]:
            b = Gtk.Button(label=icon)
            b.get_style_context().add_class("tool-btn")
            b.set_tooltip_text(tip)
            b.connect("clicked", lambda _b, f=fn: f())
            self.shot_row.pack_start(b, False, False, 0)

        sep3 = Gtk.Box()
        sep3.get_style_context().add_class("hud-sep")
        self.shot_row.pack_start(sep3, False, False, 2)

        spacer = Gtk.Box()
        self.shot_row.pack_start(spacer, True, True, 0)

        b_pin = Gtk.Button(label="\U000f0403 Pin")
        b_pin.set_tooltip_text("Pin floating on desktop")
        b_pin.connect("clicked", lambda _b: self._finish("pin"))
        self.shot_row.pack_start(b_pin, False, False, 0)

        b_saveas = Gtk.Button(label="Save As")
        b_saveas.set_tooltip_text("Choose file location")
        b_saveas.connect("clicked", lambda _b: self._finish("save-as"))
        self.shot_row.pack_start(b_saveas, False, False, 0)

        b_save = Gtk.Button(label="\U000f0193 Save")
        b_save.set_tooltip_text("Save & copy (Ctrl+S)")
        b_save.connect("clicked", lambda _b: self._finish("save"))
        self.shot_row.pack_start(b_save, False, False, 0)

        b_copy = Gtk.Button(label="\U000f018f Copy")
        b_copy.get_style_context().add_class("active")
        b_copy.set_tooltip_text("Copy to clipboard & save (Enter / Ctrl+C)")
        b_copy.connect("clicked", lambda _b: self._finish("copy"))
        self.shot_row.pack_start(b_copy, False, False, 0)

        b_cancel = Gtk.Button(label="\U000f0156")
        b_cancel.get_style_context().add_class("tool-btn")
        b_cancel.get_style_context().add_class("danger")
        b_cancel.set_tooltip_text("Cancel (Esc)")
        b_cancel.connect("clicked", lambda _b: self._close())
        self.shot_row.pack_start(b_cancel, False, False, 0)
        outer.pack_start(self.shot_row, False, False, 0)

        # Row 2b: OBS-style recording controls (shown in Record mode)
        self.rec_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.rec_fmt_btns = {}
        for fkey, label in [("mp4", "MP4"), ("mkv", "MKV"), ("gif", "GIF"), ("webp", "WebP")]:
            b = Gtk.Button(label=label)
            b.set_tooltip_text(f"Output format: {label}")
            b.connect("clicked", self._set_rec_fmt, fkey)
            self.rec_row.pack_start(b, False, False, 0)
            self.rec_fmt_btns[fkey] = b

        rsep1 = Gtk.Box()
        rsep1.get_style_context().add_class("hud-sep")
        self.rec_row.pack_start(rsep1, False, False, 2)

        self.rec_res_btns = {}
        for rkey, label in [("1080", "1080p"), ("720", "720p"), ("480", "480p")]:
            b = Gtk.Button(label=label)
            b.set_tooltip_text(f"Max output height: {label}")
            b.connect("clicked", self._set_rec_res, rkey)
            self.rec_row.pack_start(b, False, False, 0)
            self.rec_res_btns[rkey] = b

        rsep2 = Gtk.Box()
        rsep2.get_style_context().add_class("hud-sep")
        self.rec_row.pack_start(rsep2, False, False, 2)

        self.rec_fps_btns = {}
        for fval in (60, 30, 24):
            b = Gtk.Button(label=f"{fval}fps")
            b.set_tooltip_text(f"Framerate: {fval} fps")
            b.connect("clicked", self._set_rec_fps, fval)
            self.rec_row.pack_start(b, False, False, 0)
            self.rec_fps_btns[fval] = b

        rsep3 = Gtk.Box()
        rsep3.get_style_context().add_class("hud-sep")
        self.rec_row.pack_start(rsep3, False, False, 2)

        self.rec_qual_btn = Gtk.Button(label="Bal")
        self.rec_qual_btn.set_tooltip_text("Quality (cycles High / Balanced / Small)")
        self.rec_qual_btn.connect("clicked", self._cycle_rec_qual)
        self.rec_row.pack_start(self.rec_qual_btn, False, False, 0)

        self.rec_mic_btn = Gtk.Button(label="\U000f036c Mic")
        self.rec_mic_btn.set_tooltip_text("Toggle microphone audio")
        self.rec_mic_btn.connect("clicked", self._toggle_rec_audio)
        self.rec_row.pack_start(self.rec_mic_btn, False, False, 0)

        rec_spacer = Gtk.Box()
        self.rec_row.pack_start(rec_spacer, True, True, 0)

        b_go = Gtk.Button(label="\U000f044a Record")
        b_go.get_style_context().add_class("rec-active")
        b_go.connect("clicked", lambda _b: self._start_recording())
        self.rec_row.pack_start(b_go, False, False, 0)

        b_rcancel = Gtk.Button(label="\U000f0156")
        b_rcancel.get_style_context().add_class("tool-btn")
        b_rcancel.get_style_context().add_class("danger")
        b_rcancel.connect("clicked", lambda _b: self._close())
        self.rec_row.pack_start(b_rcancel, False, False, 0)
        self.rec_row.set_no_show_all(True)
        outer.pack_start(self.rec_row, False, False, 0)
        return outer

    def _sync_ui(self):
        is_rec = self.mode == "record"
        for k, b in self.mode_btns.items():
            ctx = b.get_style_context()
            if k == self.mode:
                ctx.add_class("rec-active" if k == "record" else "active")
                ctx.remove_class("active" if k == "record" else "rec-active")
            else:
                ctx.remove_class("active")
                ctx.remove_class("rec-active")
        self.delay_btn.set_label(f"Delay: {DELAYS[self.delay_idx]}s")
        for k, b in self.tool_btns.items():
            ctx = b.get_style_context()
            if k == self.tool:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")
        for name, b in self.swatch_btns.items():
            ctx = b.get_style_context()
            if name == self.color_name:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")
        for i, b in enumerate(self.size_btns):
            ctx = b.get_style_context()
            if i == self.stroke_idx:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")
        for k, b in self.rec_fmt_btns.items():
            ctx = b.get_style_context()
            if k == self.rec_fmt:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")
        for k, b in self.rec_res_btns.items():
            ctx = b.get_style_context()
            if k == self.rec_res:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")
        for fval, b in self.rec_fps_btns.items():
            ctx = b.get_style_context()
            if fval == self.rec_fps:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")
        qlabel = dict(REC_QUALITIES).get(self.rec_qual, "Bal")
        self.rec_qual_btn.set_label(qlabel)
        mctx = self.rec_mic_btn.get_style_context()
        if self.rec_audio and self.rec_fmt in ("mp4", "mkv"):
            mctx.add_class("active")
        else:
            mctx.remove_class("active")
        self.rec_mic_btn.set_sensitive(self.rec_fmt in ("mp4", "mkv"))

        self.tool_box.set_sensitive(not is_rec)
        if is_rec:
            self.shot_row.set_no_show_all(True)
            self.shot_row.hide()
            self.rec_row.set_no_show_all(False)
            self.rec_row.show_all()
        else:
            self.rec_row.set_no_show_all(True)
            self.rec_row.hide()
            self.shot_row.set_no_show_all(False)
            self.shot_row.show_all()

        self.hint_lbl.set_visible(self.sel is None and not self.annotations)
        self._position_hud()
        self.canvas.queue_draw()

    def _position_hud(self):
        want_top = False
        if self.sel is not None:
            _x, y, _w, h = self.sel
            if y + h > self.bg_h - 125 and y > 110:
                want_top = True
        if want_top != self._hud_at_top:
            self._hud_at_top = want_top
            if want_top:
                self.hud.set_valign(Gtk.Align.START)
                self.hud.set_margin_bottom(0)
                self.hud.set_margin_top(BAR_MARGIN)
            else:
                self.hud.set_valign(Gtk.Align.END)
                self.hud.set_margin_top(0)
                self.hud.set_margin_bottom(BAR_MARGIN)

    def _set_mode(self, _btn, mkey):
        self._cancel_text()
        self.mode = mkey
        if mkey == "full":
            self.sel = (0, 0, self.bg_w, self.bg_h)
        elif mkey == "window" and self.active_win_rect is not None:
            self.sel = clamp_rect(self.active_win_rect, self.bg_w, self.bg_h)
        elif mkey == "record":
            self.tool = "select"
        self._sync_ui()

    def _set_tool(self, _btn, tkey):
        self._cancel_text()
        self.tool = tkey
        self._sync_ui()

    def _set_color(self, _btn, name):
        self.color_name = name
        self._sync_ui()

    def _set_size(self, _btn, idx):
        self.stroke_idx = idx
        self._sync_ui()

    def _cycle_delay(self, _btn):
        self.delay_idx = (self.delay_idx + 1) % len(DELAYS)
        self._sync_ui()

    def _set_rec_fmt(self, _btn, fkey):
        self.rec_fmt = fkey
        self._sync_ui()

    def _set_rec_res(self, _btn, rkey):
        self.rec_res = rkey
        self._sync_ui()

    def _set_rec_fps(self, _btn, fval):
        self.rec_fps = fval
        self._sync_ui()

    def _cycle_rec_qual(self, _btn):
        keys = [k for k, _ in REC_QUALITIES]
        idx = (keys.index(self.rec_qual) + 1) % len(keys) if self.rec_qual in keys else 1
        self.rec_qual = keys[idx]
        self._sync_ui()

    def _toggle_rec_audio(self, _btn):
        self.rec_audio = not self.rec_audio
        self._sync_ui()

    def undo(self):
        if self.annotations:
            self.redo_stack.append(self.annotations.pop())
            self.canvas.queue_draw()

    def redo(self):
        if self.redo_stack:
            self.annotations.append(self.redo_stack.pop())
            self.canvas.queue_draw()

    def clear_anns(self):
        if self.annotations:
            self.redo_stack = list(reversed(self.annotations))
            self.annotations.clear()
            self.canvas.queue_draw()

    def _hit_handle(self, px, py):
        if self.sel is None:
            return None
        x, y, w, h = self.sel
        pts = {
            "nw": (x, y), "n": (x + w / 2, y), "ne": (x + w, y),
            "e": (x + w, y + h / 2), "se": (x + w, y + h),
            "s": (x + w / 2, y + h), "sw": (x, y + h), "w": (x, y + h / 2),
        }
        for name, (hx, hy) in pts.items():
            if abs(px - hx) <= HANDLE_R + 4 and abs(py - hy) <= HANDLE_R + 4:
                return f"resize:{name}"
        if x <= px <= x + w and y <= py <= y + h:
            return "move"
        return None

    def _set_cursor(self, name):
        win = self.canvas.get_window()
        if win is not None:
            cur = Gdk.Cursor.new_from_name(self.get_display(), name)
            win.set_cursor(cur)

    def on_draw(self, _widget, cr):
        cr.set_source_surface(self.bg_surf, 0, 0)
        cr.paint()

        if self.sel is None:
            cr.set_source_rgba(0, 0, 0, 0.42)
            cr.rectangle(0, 0, self.bg_w, self.bg_h)
            cr.fill()
            return False

        x, y, w, h = self.sel
        # Dim strictly outside the selection rectangle.
        cr.set_source_rgba(0, 0, 0, 0.50)
        cr.rectangle(0, 0, self.bg_w, y)
        cr.rectangle(0, y + h, self.bg_w, self.bg_h - (y + h))
        cr.rectangle(0, y, x, h)
        cr.rectangle(x + w, y, self.bg_w - (x + w), h)
        cr.fill()

        # Annotations clipped to selection
        cr.save()
        cr.rectangle(x, y, w, h)
        cr.clip()
        for ann in self.annotations:
            draw_annotation(cr, ann, self.bg_pil)
        if self._draft is not None:
            draw_annotation(cr, self._draft, self.bg_pil)
        cr.restore()

        # Rule-of-thirds guides while dragging selection
        if self._drag_kind in ("create", "move") or (self._drag_kind or "").startswith("resize:"):
            cr.set_source_rgba(1, 1, 1, 0.22)
            cr.set_line_width(1)
            for frac in (1 / 3, 2 / 3):
                cr.move_to(x + w * frac, y)
                cr.line_to(x + w * frac, y + h)
                cr.move_to(x, y + h * frac)
                cr.line_to(x + w, y + h * frac)
            cr.stroke()

        # Crisp accent border + 8 resize handles
        ar, ag, ab = hex_to_rgb(self.theme["ACCENT"])
        cr.set_source_rgb(ar, ag, ab)
        cr.set_line_width(1.5)
        cr.rectangle(x + 0.5, y + 0.5, max(1, w - 1), max(1, h - 1))
        cr.stroke()

        handles = [
            (x, y), (x + w / 2, y), (x + w, y),
            (x + w, y + h / 2), (x + w, y + h),
            (x + w / 2, y + h), (x, y + h), (x, y + h / 2),
        ]
        for hx, hy in handles:
            cr.set_source_rgb(ar, ag, ab)
            cr.rectangle(hx - 4, hy - 4, 8, 8)
            cr.fill()
            cr.set_source_rgb(0.07, 0.07, 0.07)
            cr.set_line_width(1)
            cr.rectangle(hx - 4, hy - 4, 8, 8)
            cr.stroke()

        # Size pill
        label = f"{int(w)} × {int(h)}"
        cr.select_font_face("JetBrains Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(11)
        ext = cr.text_extents(label)
        pw, ph = ext.width + 12, 20
        py = y - ph - 6 if y >= ph + 8 else y + 6
        px = max(6, min(x, self.bg_w - pw - 6))
        cr.set_source_rgba(0.07, 0.07, 0.06, 0.88)
        cr.rectangle(px, py, pw, ph)
        cr.fill()
        cr.set_source_rgb(ar, ag, ab)
        cr.set_line_width(1)
        cr.rectangle(px, py, pw, ph)
        cr.stroke()
        cr.set_source_rgb(0.92, 0.91, 0.88)
        cr.move_to(px + 6, py + 14)
        cr.show_text(label)
        return False

    def on_press(self, _w, event):
        if event.button != 1:
            return False
        px, py = int(event.x), int(event.y)
        self._cancel_text()

        if self.tool == "dropper":
            ix = max(0, min(self.bg_w - 1, px))
            iy = max(0, min(self.bg_h - 1, py))
            r, g, b = self.bg_pil.getpixel((ix, iy))
            hx = f"#{r:02x}{g:02x}{b:02x}"
            subprocess.run(["wl-copy"], input=hx.encode("utf-8"), check=False)
            notify("Color Picker", f"Copied {hx}")
            self._close()
            return True

        if self.tool == "text" and self.mode != "record":
            if self.sel is None:
                self.sel = (0, 0, self.bg_w, self.bg_h)
            self._open_text(px, py)
            return True

        if self.tool == "select" or self.mode == "record":
            if event.type == Gdk.EventType._2BUTTON_PRESS and self.sel is not None:
                x, y, w, h = self.sel
                if x <= px <= x + w and y <= py <= y + h and self.mode != "record":
                    self._finish("copy")
                    return True
            hit = self._hit_handle(px, py)
            self._drag_start = (px, py)
            self._drag_orig_sel = self.sel
            if hit is not None:
                self._drag_kind = hit
            else:
                self._drag_kind = "create"
                self.sel = (px, py, 1, 1)
            self.hint_lbl.set_visible(False)
            self.canvas.queue_draw()
            return True

        # Annotation drag
        if self.sel is None:
            self.sel = (0, 0, self.bg_w, self.bg_h)
            self.hint_lbl.set_visible(False)
        self._drag_kind = "annotate"
        self._drag_start = (px, py)
        col = self._cur_color()
        sz = SIZES[self.stroke_idx][1]
        if self.tool in ("pen", "highlight"):
            self._draft = {"kind": self.tool, "color": col, "size": sz, "pts": [(px, py)]}
        else:
            self._draft = {"kind": self.tool, "color": col, "size": sz, "pts": (px, py, px, py)}
        self.canvas.queue_draw()
        return True

    def on_motion(self, _w, event):
        px, py = int(event.x), int(event.y)
        if self._drag_kind is None:
            if self.tool == "select" or self.mode == "record":
                hit = self._hit_handle(px, py)
                cmap = {
                    "move": "fleur",
                    "resize:nw": "nwse-resize", "resize:se": "nwse-resize",
                    "resize:ne": "nesw-resize", "resize:sw": "nesw-resize",
                    "resize:n": "ns-resize", "resize:s": "ns-resize",
                    "resize:e": "ew-resize", "resize:w": "ew-resize",
                }
                self._set_cursor(cmap.get(hit, "crosshair"))
            else:
                self._set_cursor("crosshair")
            return False

        sx, sy = self._drag_start
        if self._drag_kind == "create":
            self.sel = clamp_rect(norm_rect(sx, sy, px, py), self.bg_w, self.bg_h)
        elif self._drag_kind == "move" and self._drag_orig_sel is not None:
            ox, oy, ow, oh = self._drag_orig_sel
            self.sel = clamp_rect((ox + px - sx, oy + py - sy, ow, oh), self.bg_w, self.bg_h)
        elif self._drag_kind.startswith("resize:") and self._drag_orig_sel is not None:
            edge = self._drag_kind.split(":", 1)[1]
            ox, oy, ow, oh = self._drag_orig_sel
            x1, y1, x2, y2 = ox, oy, ox + ow, oy + oh
            if "w" in edge:
                x1 = px
            if "e" in edge:
                x2 = px
            if "n" in edge:
                y1 = py
            if "s" in edge:
                y2 = py
            self.sel = clamp_rect(norm_rect(x1, y1, x2, y2), self.bg_w, self.bg_h)
        elif self._drag_kind == "annotate" and self._draft is not None:
            if self._draft["kind"] in ("pen", "highlight"):
                self._draft["pts"].append((px, py))
            else:
                self._draft["pts"] = (sx, sy, px, py)

        self._position_hud()
        self.canvas.queue_draw()
        return True

    def on_release(self, _w, _event):
        if self._drag_kind == "annotate" and self._draft is not None:
            self.annotations.append(self._draft)
            self.redo_stack.clear()
            self._draft = None
        if self._drag_kind == "create" and self.sel is not None and (self.sel[2] < MIN_SEL or self.sel[3] < MIN_SEL):
            self.sel = None
        self._drag_kind = None
        self._drag_orig_sel = None
        self._sync_ui()
        return True

    def _open_text(self, px, py):
        self._text_pos = (px, py)
        self.text_entry.set_margin_start(max(4, min(px, self.bg_w - 190)))
        self.text_entry.set_margin_top(max(4, min(py - 18, self.bg_h - 40)))
        self.text_entry.set_text("")
        self.text_entry.set_no_show_all(False)
        self.text_entry.show()
        self.text_entry.grab_focus()

    def _commit_text(self, _entry):
        if self._text_pos is not None:
            txt = self.text_entry.get_text().strip()
            if txt:
                self.annotations.append({
                    "kind": "text",
                    "color": self._cur_color(),
                    "size": SIZES[self.stroke_idx][1],
                    "pts": self._text_pos,
                    "text": txt,
                })
                self.redo_stack.clear()
        self._cancel_text()
        self.canvas.queue_draw()

    def _cancel_text(self):
        self._text_pos = None
        self.text_entry.hide()
        self.text_entry.set_no_show_all(True)

    def _on_text_key(self, _w, event):
        if Gdk.keyval_name(event.keyval) == "Escape":
            self._cancel_text()
            return True
        return False

    def on_key(self, _w, event):
        if self._text_pos is not None:
            return False
        name = Gdk.keyval_name(event.keyval)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)

        if name == "Escape":
            self._close()
            return True
        if name in ("Return", "KP_Enter"):
            if self.mode == "record":
                self._start_recording()
            else:
                self._finish("copy")
            return True
        if ctrl and name.lower() == "z":
            self.redo() if shift else self.undo()
            return True
        if ctrl and name.lower() == "y":
            self.redo()
            return True
        if ctrl and name.lower() == "c":
            self._finish("copy")
            return True
        if ctrl and name.lower() == "s":
            self._finish("save")
            return True
        if not ctrl:
            keymap = {
                "1": "select", "v": "select",
                "2": "rect", "r": "rect",
                "3": "arrow", "a": "arrow",
                "4": "pen", "p": "pen",
                "5": "highlight", "h": "highlight",
                "6": "blur", "b": "blur",
                "7": "text", "t": "text",
                "c": "dropper",
            }
            if name.lower() in keymap and self.mode != "record":
                self._set_tool(None, keymap[name.lower()])
                return True
        return False

    def _render_png_bytes(self):
        rx, ry, rw, rh = self.sel if self.sel is not None else (0, 0, self.bg_w, self.bg_h)
        crop = self.bg_pil.crop((rx, ry, rx + rw, ry + rh))
        surf, _keep = pil_to_cairo_surface(crop)
        cr = cairo.Context(surf)
        for ann in self.annotations:
            draw_annotation(cr, ann, self.bg_pil, ox=rx, oy=ry)
        out = io.BytesIO()
        surf.write_to_png(out)
        return out.getvalue()

    def _geom_str(self):
        if self.sel is None:
            return ""
        x, y, w, h = self.sel
        return f"{int(x)},{int(y)} {int(w)}x{int(h)}"

    def _finish(self, action):
        delay = DELAYS[self.delay_idx]
        if delay > 0 and not self.annotations:
            self._post_cmd = [
                sys.executable, os.path.abspath(__file__),
                "--delay-capture", action, str(delay), self._geom_str(),
            ]
            self._close()
            return

        png = self._render_png_bytes()
        if action == "save-as":
            fd, tmp = tempfile.mkstemp(prefix="mango-shot-", suffix=".png", dir=RUNTIME_DIR)
            with os.fdopen(fd, "wb") as f:
                f.write(png)
            self._post_cmd = [sys.executable, os.path.abspath(__file__), "--save-as", tmp]
            self._close()
            return

        save_prev_clipboard()
        path = default_shot_path()
        with open(path, "wb") as f:
            f.write(png)
        record_last_shot(path)
        copy_png_bytes(png)

        if action == "pin":
            self._post_cmd = [sys.executable, PIN_SCRIPT, path]
        else:
            notify("Screenshot", f"{'Saved & copied' if action == 'save' else 'Copied & saved'}: {os.path.basename(path)}", path)
        self._close()

    def _start_recording(self):
        delay = DELAYS[self.delay_idx]
        geom = self._geom_str()
        audio_flag = "1" if (self.rec_audio and self.rec_fmt in ("mp4", "mkv")) else "0"
        save_rec_prefs({
            "fmt": self.rec_fmt,
            "res": self.rec_res,
            "fps": self.rec_fps,
            "qual": self.rec_qual,
            "audio": self.rec_audio,
        })
        self._post_cmd = [
            MANGOCAPTURE_SH, "rec-custom",
            self.rec_fmt, audio_flag, geom, str(delay),
            str(self.rec_fps), self.rec_res, self.rec_qual,
        ]
        self._close()

    def _close(self):
        if self._closing:
            return
        self._closing = True
        self.destroy()

    def _on_destroy(self, _w):
        self._closing = True
        release_pid()
        Gtk.main_quit()


def run_save_as(tmp_path):
    if not os.path.isfile(tmp_path):
        return 1
    dlg = Gtk.FileChooserDialog(
        title="Save Screenshot As",
        action=Gtk.FileChooserAction.SAVE,
    )
    dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.ACCEPT)
    dlg.set_do_overwrite_confirmation(True)
    os.makedirs(SHOT_DIR, exist_ok=True)
    dlg.set_current_folder(SHOT_DIR)
    dlg.set_current_name(f"mango-{time.strftime('%Y%m%d-%H%M%S')}.png")
    filt = Gtk.FileFilter()
    filt.set_name("PNG images")
    filt.add_pattern("*.png")
    dlg.add_filter(filt)
    resp = dlg.run()
    dest = dlg.get_filename()
    dlg.destroy()
    if resp == Gtk.ResponseType.ACCEPT and dest:
        if not dest.lower().endswith(".png"):
            dest += ".png"
        save_prev_clipboard()
        shutil.move(tmp_path, dest)
        record_last_shot(dest)
        with open(dest, "rb") as f:
            copy_png_bytes(f.read())
        notify("Screenshot", f"Saved & copied: {os.path.basename(dest)}", dest)
    else:
        os.remove(tmp_path)
    return 0


def run_delay_capture(action, delay_s, geom):
    delay = max(0, int(delay_s))
    if delay > 0:
        notify("Screenshot", f"Capturing in {delay}s...")
        time.sleep(delay)
    cmd = ["grim", "-t", "png"]
    if geom:
        cmd.extend(["-g", geom])
    cmd.append("-")
    png = subprocess.check_output(cmd, timeout=5)
    if action == "save-as":
        fd, tmp = tempfile.mkstemp(prefix="mango-shot-", suffix=".png", dir=RUNTIME_DIR)
        with os.fdopen(fd, "wb") as f:
            f.write(png)
        return run_save_as(tmp)
    save_prev_clipboard()
    path = default_shot_path()
    with open(path, "wb") as f:
        f.write(png)
    record_last_shot(path)
    copy_png_bytes(png)
    if action == "pin":
        subprocess.Popen([sys.executable, PIN_SCRIPT, path], start_new_session=True)
    else:
        notify("Screenshot", f"Saved & copied: {os.path.basename(path)}", path)
    return 0


def main():
    if "--check" in sys.argv:
        t = load_theme()
        css = build_css(t)
        assert b".hud-bar" in css
        assert os.path.isfile(MANGOCAPTURE_SH)
        print(f"OK: theme_bg={t['BG']} accent={t['ACCENT']} css={len(css)}B tools=8")
        return 0
    if len(sys.argv) >= 3 and sys.argv[1] == "--save-as":
        return run_save_as(sys.argv[2])
    if len(sys.argv) >= 4 and sys.argv[1] == "--delay-capture":
        return run_delay_capture(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "")

    if not acquire_pid():
        return 0
    win = SpectacleOverlay(start_record=("--record" in sys.argv))
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: (win._close(), False)[1])
    win.show_all()
    Gtk.main()
    if win._post_cmd:
        subprocess.Popen(
            win._post_cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
