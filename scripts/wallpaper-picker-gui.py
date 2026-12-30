#!/usr/bin/env python3
"""Minimal horizontal vertical-strip wallpaper picker (GTK3 + Cairo + GtkLayerShell).

Inspired by calm editorial card strips: vertical portrait previews rising toward center with
soft layered shadows, smooth wheel/arrow glide, live 4-swatch palette preview, and click-outside
dismiss. Reads ~/Pictures/Wallpapers/ directly and caches thumbnails in ~/.cache/mango-wp-thumbs/.
"""
import argparse
import hashlib
import json
import math
import os
import random
import signal
import subprocess
import sys

import cairo
from PIL import Image, ImageOps

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("GLib", "2.0")
gi.require_version("GLibUnix", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, GLibUnix, Gtk, GtkLayerShell

GLib.set_prgname("mango-wallpaper-picker")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WP_DIR = os.path.expanduser("~/Pictures/Wallpapers")
CACHE_DIR = os.path.expanduser("~/.cache/mango-wp-thumbs")
STATE_FILE = os.path.join(ROOT, ".current-wallpaper")
LOCK_STATE_FILE = os.path.join(ROOT, ".lock-wallpaper")
THEME_FILE = os.path.join(ROOT, ".current-theme")
WALLPAPER_PY = os.path.join(ROOT, "scripts", "wallpaper.py")
EXTS = (".png", ".jpg", ".jpeg", ".webp")

sys.path.insert(0, os.path.join(ROOT, "scripts"))
import wallpaper as wp_mod  # noqa: E402

THUMB_W, THUMB_H = 160, 320
CANVAS_W, CANVAS_H = 1140, 340
BASE_W, MAX_W = 86, 134
BASE_H, MAX_H = 168, 276
SLOT_STEP = 112


def hex_to_rgb(h):
    h = h.strip().lstrip("#")
    try:
        return int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    except ValueError:
        return 0.5, 0.5, 0.5


def list_wallpapers():
    if not os.path.isdir(WP_DIR):
        os.makedirs(WP_DIR, exist_ok=True)
        return []
    return [
        os.path.join(WP_DIR, name)
        for name in sorted(os.listdir(WP_DIR))
        if os.path.isfile(os.path.join(WP_DIR, name)) and name.lower().endswith(EXTS)
    ]


def load_state(target="home"):
    cur_wp, cur_mode = "", "generated"
    if os.path.exists(STATE_FILE):
        try:
            d = json.load(open(STATE_FILE, "r", encoding="utf-8"))
            cur_wp = d.get("wallpaper", "")
            cur_mode = d.get("mode", "generated")
        except Exception:
            pass
    if target == "lock" and os.path.exists(LOCK_STATE_FILE):
        try:
            cur_wp = json.load(open(LOCK_STATE_FILE, "r", encoding="utf-8")).get("wallpaper", cur_wp)
        except Exception:
            pass
    return cur_wp, cur_mode


def load_theme_colors():
    defaults = {
        "BG": "#11100f",
        "BG_ALT": "#0a0908",
        "FG": "#e5e0d6",
        "MUTED": "#968f84",
        "BORDER": "#2f2d29",
        "BORDER_ACTIVE": "#e5e0d6",
        "ACCENT": "#e5e0d6",
        "ACCENT_FG": "#11100f",
    }
    name = "warm-stone"
    if os.path.exists(THEME_FILE):
        name = open(THEME_FILE, "r", encoding="utf-8").read().strip() or name
    env_path = os.path.join(ROOT, "themes", f"{name}.env")
    if os.path.exists(env_path):
        for line in open(env_path, "r", encoding="utf-8"):
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                defaults[k.strip()] = v.strip().strip('"')
    return defaults


def ensure_thumb(path):
    os.makedirs(CACHE_DIR, exist_ok=True)
    st = os.stat(path)
    key = hashlib.sha1(f"vstrip:{path}:{st.st_mtime_ns}:{st.st_size}".encode()).hexdigest()
    thumb = os.path.join(CACHE_DIR, f"vstrip-{key}.jpg")
    if not os.path.exists(thumb):
        with Image.open(path) as im:
            im = im.convert("RGB")
            fitted = ImageOps.fit(im, (THUMB_W, THUMB_H), method=Image.Resampling.LANCZOS)
            fitted.save(thumb, "JPEG", quality=86)
    return thumb


def load_surface(path):
    thumb = ensure_thumb(path)
    with Image.open(thumb) as im:
        buf = bytearray(im.convert("RGBA").tobytes("raw", "BGRA"))
        w, h = im.size
        surf = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, w, h, w * 4)
        return surf, buf


def draw_soft_shadow(cr, x, y, w, h):
    for i in range(5, 0, -1):
        pad = i * 2.2
        alpha = 0.045 * (6 - i) / 5.0
        cr.set_source_rgba(0, 0, 0, alpha)
        cr.rectangle(x - pad * 0.4, y + i * 2.0, w + pad * 0.8, h + pad * 0.5)
        cr.fill()


class WallpaperStripPicker(Gtk.Window):
    def __init__(self, files, target="home"):
        self.target = target
        heading = "Lock Screen Wallpaper" if target == "lock" else "Home Wallpaper"
        super().__init__(title=heading)
        self.files = files
        self.cur_wp, self.mode = load_state(target)
        self.theme = load_theme_colors()

        self.sel_idx = 0
        for i, fp in enumerate(self.files):
            if os.path.abspath(fp) == os.path.abspath(self.cur_wp):
                self.sel_idx = i
                break

        self.scroll_pos = float(self.sel_idx)
        self.target_pos = float(self.sel_idx)
        self.hover_idx = None
        self._anim_id = 0
        self._card_rects = []  # [(idx, x, y, w, h)]
        self._surfs = {}       # path -> (surface, buf)
        self._pal_cache = {}   # path -> [BG, BG_ALT, ACCENT, FG]
        self._load_queue = list(self.files)
        self._closing = False
        self._backdrop = None

        self.set_resizable(False)
        self.get_style_context().add_class("wp-window")

        css = f"""
        * {{ outline: none; box-shadow: none; }}
        window.wp-backdrop {{ background-color: transparent; background-image: none; border: none; }}
        window.wp-window {{
            background-color: {self.theme['BG']};
            color: {self.theme['FG']};
            border: 1px solid {self.theme['BORDER_ACTIVE']};
            font-family: "JetBrains Mono", "FiraCode Nerd Font", monospace;
        }}
        .wp-header {{
            padding: 10px 14px;
            border-bottom: 1px solid {self.theme['BORDER']};
            background-color: {self.theme['BG_ALT']};
        }}
        .wp-footer {{
            padding: 8px 14px 10px 14px;
            border-top: 1px solid {self.theme['BORDER']};
            background-color: {self.theme['BG_ALT']};
        }}
        .wp-title {{ font-size: 12px; font-weight: 600; color: {self.theme['FG']}; }}
        .wp-muted {{ font-size: 10px; color: {self.theme['MUTED']}; }}
        button {{
            background: transparent;
            background-image: none;
            color: {self.theme['FG']};
            border: 1px solid {self.theme['BORDER']};
            border-radius: 0px;
            padding: 3px 9px;
            min-height: 22px;
            font-family: "JetBrains Mono", "FiraCode Nerd Font", monospace;
            font-size: 10px;
        }}
        button:hover {{ border-color: {self.theme['ACCENT']}; color: {self.theme['ACCENT']}; }}
        button.mode-active {{
            background-color: {self.theme['ACCENT']};
            color: {self.theme['ACCENT_FG']};
            border-color: {self.theme['ACCENT']};
        }}
        button.icon-btn {{ border: none; padding: 2px 6px; font-size: 12px; }}
        """.encode("utf-8")
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        # Transparent click-outside backdrop
        self._backdrop = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self._backdrop.set_app_paintable(True)
        visual = self._backdrop.get_screen().get_rgba_visual()
        if visual is not None:
            self._backdrop.set_visual(visual)
        self._backdrop.get_style_context().add_class("wp-backdrop")
        self._backdrop.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self._backdrop.connect("draw", self._draw_backdrop)
        self._backdrop.connect("button-press-event", lambda _w, _e: (self._close(), True)[1])
        GtkLayerShell.init_for_window(self._backdrop)
        GtkLayerShell.set_namespace(self._backdrop, "mango-backdrop-wp")
        GtkLayerShell.set_layer(self._backdrop, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_exclusive_zone(self._backdrop, -1)
        for edge in (
            GtkLayerShell.Edge.TOP,
            GtkLayerShell.Edge.BOTTOM,
            GtkLayerShell.Edge.LEFT,
            GtkLayerShell.Edge.RIGHT,
        ):
            GtkLayerShell.set_anchor(self._backdrop, edge, True)
        GtkLayerShell.set_keyboard_mode(self._backdrop, GtkLayerShell.KeyboardMode.NONE)

        # Centered LayerShell picker window
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "mango-wallpaper-picker")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(root)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr.get_style_context().add_class("wp-header")
        t_lbl = Gtk.Label(label=heading)
        t_lbl.get_style_context().add_class("wp-title")
        hdr.pack_start(t_lbl, False, False, 0)
        cnt = Gtk.Label(label=f"({len(files)})")
        cnt.get_style_context().add_class("wp-muted")
        hdr.pack_start(cnt, False, False, 0)

        b_close = Gtk.Button(label="\U000f0156")
        b_close.get_style_context().add_class("icon-btn")
        b_close.connect("clicked", lambda _b: self._close())
        hdr.pack_end(b_close, False, False, 0)

        if self.target == "lock":
            b_same = Gtk.Button(label="Same as home")
            b_same.connect("clicked", self.reset_lock)
            hdr.pack_end(b_same, False, False, 0)
        else:
            self.btn_mode = Gtk.Button(label=self.mode_label())
            self.btn_mode.get_style_context().add_class("mode-active")
            self.btn_mode.connect("clicked", self.toggle_mode)
            hdr.pack_end(self.btn_mode, False, False, 0)

        b_rand = Gtk.Button(label="Random")
        b_rand.connect("clicked", self.pick_random)
        hdr.pack_end(b_rand, False, False, 0)
        root.pack_start(hdr, False, False, 0)

        self.canvas = Gtk.DrawingArea()
        self.canvas.set_size_request(CANVAS_W, CANVAS_H)
        self.canvas.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.SMOOTH_SCROLL_MASK
        )
        self.canvas.connect("draw", self.on_draw)
        self.canvas.connect("button-press-event", self.on_click)
        self.canvas.connect("motion-notify-event", self.on_motion)
        self.canvas.connect("leave-notify-event", lambda *_: (setattr(self, "hover_idx", None), self.canvas.queue_draw(), False)[2])
        self.canvas.connect("scroll-event", self.on_scroll)
        root.pack_start(self.canvas, True, True, 0)

        ftr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ftr.get_style_context().add_class("wp-footer")
        self.name_lbl = Gtk.Label(label="", xalign=0)
        self.name_lbl.get_style_context().add_class("wp-title")
        ftr.pack_start(self.name_lbl, False, False, 0)

        self.swatch_bar = Gtk.DrawingArea()
        self.swatch_bar.set_size_request(76, 14)
        self.swatch_bar.connect("draw", self.on_draw_swatches)
        ftr.pack_start(self.swatch_bar, False, False, 4)

        hint = Gtk.Label(label="Scroll or ← →  ·  Click or Enter to apply")
        hint.get_style_context().add_class("wp-muted")
        ftr.pack_end(hint, False, False, 0)
        root.pack_start(ftr, False, False, 0)

        self.connect("key-press-event", self.on_key)
        self.connect("destroy", self._on_destroy)

        # Preload visible cards around the current wallpaper (circularly) for a full frame 1
        n = len(self.files)
        if n:
            for offset in range(-6, 7):
                fp = self.files[(self.sel_idx + offset) % n]
                self._ensure_loaded(fp)
                if fp in self._load_queue:
                    self._load_queue.remove(fp)
        self._update_caption()
        if self._load_queue:
            GLib.idle_add(self._load_next_thumb)

    def _draw_backdrop(self, _w, cr):
        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.restore()
        return True

    def _ensure_loaded(self, path):
        if path in self._surfs:
            return
        try:
            self._surfs[path] = load_surface(path)
        except Exception:
            self._surfs[path] = None

    def _load_next_thumb(self):
        if self._closing or not self._load_queue:
            return False
        fp = self._load_queue.pop(0)
        self._ensure_loaded(fp)
        self.canvas.queue_draw()
        return bool(self._load_queue)

    def _get_preview_swatches(self, path):
        if path not in self._pal_cache:
            try:
                pal = wp_mod.extract_palette(path)
                self._pal_cache[path] = [pal["BG"], pal["BG_ALT"], pal["ACCENT"], pal["FG"]]
            except Exception:
                self._pal_cache[path] = []
        return self._pal_cache[path]

    def _update_caption(self):
        if not self.files:
            self.name_lbl.set_text("Drop .png / .jpg / .webp into ~/Pictures/Wallpapers/")
            return
        idx = self.hover_idx if self.hover_idx is not None else self.sel_idx
        idx = max(0, min(len(self.files) - 1, idx))
        name = os.path.splitext(os.path.basename(self.files[idx]))[0]
        is_cur = os.path.abspath(self.files[idx]) == os.path.abspath(self.cur_wp)
        self.name_lbl.set_text(f"{name}  (active)" if is_cur else name)
        self.swatch_bar.queue_draw()

    def on_draw_swatches(self, _w, cr):
        if not self.files or self.target == "lock" or self.mode != "generated":
            return False
        idx = self.hover_idx if self.hover_idx is not None else self.sel_idx
        cols = self._get_preview_swatches(self.files[max(0, min(len(self.files) - 1, idx))])
        br, bg, bb = hex_to_rgb(self.theme["BORDER"])
        for i, hx in enumerate(cols):
            r, g, b = hex_to_rgb(hx)
            cr.set_source_rgb(r, g, b)
            cr.rectangle(i * 18, 1, 13, 12)
            cr.fill()
            cr.set_source_rgb(br, bg, bb)
            cr.set_line_width(1)
            cr.rectangle(i * 18 + 0.5, 1.5, 12, 11)
            cr.stroke()
        return False

    def on_draw(self, _w, cr):
        w = self.canvas.get_allocated_width()
        h = self.canvas.get_allocated_height()
        br, bg, bb = hex_to_rgb(self.theme["BG"])
        cr.set_source_rgb(br, bg, bb)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        if not self.files:
            return False

        cx = w / 2.0
        mid_y = h / 2.0 - 4
        ar, ag, ab = hex_to_rgb(self.theme["ACCENT"])
        bor, bog, bob = hex_to_rgb(self.theme["BORDER"])

        # Circular distance so both left and right sides stay filled even at index 0.
        n = len(self.files)
        layout = []
        for idx, fp in enumerate(self.files):
            dist = ((idx - self.scroll_pos + n / 2.0) % n) - n / 2.0 if n > 1 else 0.0
            if abs(dist) > 5.8:
                continue
            focus = math.exp(-(dist * dist) / 2.6)
            is_hover = (self.hover_idx == idx)
            cw = BASE_W + (MAX_W - BASE_W) * focus + (6 if is_hover else 0)
            ch = BASE_H + (MAX_H - BASE_H) * focus + (10 if is_hover else 0)
            # Gentle push away from center so neighboring strips keep crisp breathing room & shadows
            spread = math.copysign(18.0 * (1.0 - math.exp(-abs(dist) * 1.8)), dist) if abs(dist) > 0.01 else 0.0
            stagger = math.sin(idx * 1.15) * 14 * (1.0 - focus * 0.65)
            x = cx + dist * SLOT_STEP + spread - cw / 2.0
            y = mid_y - ch / 2.0 + stagger
            layout.append((abs(dist), idx, fp, x, y, cw, ch, focus, is_hover))

        layout.sort(key=lambda item: -item[0])
        self._card_rects = [(idx, x, y, cw, ch) for _, idx, _, x, y, cw, ch, _, _ in reversed(layout)]

        for _ad, idx, fp, x, y, cw, ch, focus, is_hover in layout:
            draw_soft_shadow(cr, x, y, cw, ch)

            cr.save()
            cr.rectangle(x, y, cw, ch)
            cr.clip()
            entry = self._surfs.get(fp)
            if entry is not None:
                surf, _keep = entry
                sw, sh = surf.get_width(), surf.get_height()
                scale = max(cw / sw, ch / sh)
                tx = x + (cw - sw * scale) / 2.0
                ty = y + (ch - sh * scale) / 2.0
                cr.translate(tx, ty)
                cr.scale(scale, scale)
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
            else:
                cr.set_source_rgb(bor, bog, bob)
                cr.paint()

            # Soft dim for far cards so center focus pops cleanly
            dim = max(0.0, (1.0 - focus) * 0.28)
            if is_hover:
                dim *= 0.3
            if dim > 0.01:
                cr.reset_clip()
                cr.set_source_rgba(br, bg, bb, dim)
                cr.rectangle(x, y, cw, ch)
                cr.fill()
            cr.restore()

            is_sel = idx == self.sel_idx
            is_cur = os.path.abspath(fp) == os.path.abspath(self.cur_wp)
            if is_sel or is_hover:
                cr.set_source_rgb(ar, ag, ab)
                cr.set_line_width(2.0 if is_sel else 1.2)
                cr.rectangle(x + 0.5, y + 0.5, cw - 1, ch - 1)
                cr.stroke()
            else:
                cr.set_source_rgba(bor, bog, bob, 0.75)
                cr.set_line_width(1.0)
                cr.rectangle(x + 0.5, y + 0.5, cw - 1, ch - 1)
                cr.stroke()

            if is_cur:
                cr.set_source_rgb(ar, ag, ab)
                cr.rectangle(x + cw / 2.0 - 10, y + ch + 8, 20, 3)
                cr.fill()

        return False

    def _hit_card(self, px, py):
        for idx, x, y, cw, ch in self._card_rects:
            if x <= px <= x + cw and y <= py <= y + ch:
                return idx
        return None

    def _animate_to(self, target_idx):
        if not self.files:
            return
        n = len(self.files)
        self.sel_idx = target_idx % n
        # Move target_pos along the shortest circular path
        step = ((self.sel_idx - self.scroll_pos + n / 2.0) % n) - n / 2.0
        self.target_pos = self.scroll_pos + step
        self._update_caption()
        if not self._anim_id:
            self._anim_id = GLib.timeout_add(16, self._tick_anim)

    def _tick_anim(self):
        if self._closing:
            self._anim_id = 0
            return False
        n = len(self.files) or 1
        diff = self.target_pos - self.scroll_pos
        if abs(diff) < 0.01:
            self.scroll_pos = self.target_pos % n
            self.target_pos = self.scroll_pos
            self._anim_id = 0
            self.canvas.queue_draw()
            return False
        self.scroll_pos += diff * 0.24
        self.canvas.queue_draw()
        return True

    def on_motion(self, _w, event):
        hit = self._hit_card(event.x, event.y)
        if hit != self.hover_idx:
            self.hover_idx = hit
            self._update_caption()
            self.canvas.queue_draw()
        win = self.canvas.get_window()
        if win is not None:
            cur = Gdk.Cursor.new_from_name(self.get_display(), "pointer" if hit is not None else "default")
            win.set_cursor(cur)
        return False

    def on_click(self, _w, event):
        if event.button != 1:
            return False
        hit = self._hit_card(event.x, event.y)
        if hit is not None:
            self.apply_wp(self.files[hit])
            return True
        return False

    def on_scroll(self, _w, event):
        delta = 0
        if event.direction == Gdk.ScrollDirection.UP or event.direction == Gdk.ScrollDirection.LEFT:
            delta = -1
        elif event.direction == Gdk.ScrollDirection.DOWN or event.direction == Gdk.ScrollDirection.RIGHT:
            delta = 1
        elif event.direction == Gdk.ScrollDirection.SMOOTH:
            _ok, dx, dy = event.get_scroll_deltas()
            if abs(dx) > abs(dy) and abs(dx) > 0.15:
                delta = 1 if dx > 0 else -1
            elif abs(dy) > 0.15:
                delta = 1 if dy > 0 else -1
        if delta:
            self._animate_to(self.sel_idx + delta)
            return True
        return False

    def mode_label(self):
        return "Mode: Generated" if self.mode == "generated" else "Mode: Fixed"

    def toggle_mode(self, _btn):
        self.mode = "fixed" if self.mode == "generated" else "generated"
        self.btn_mode.set_label(self.mode_label())
        self.swatch_bar.queue_draw()

    def apply_wp(self, path):
        cmd = ["python3", WALLPAPER_PY, "set", path, "--target", self.target]
        if self.target == "home":
            cmd.extend(["--mode", self.mode, "--reload"])
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self._close()

    def reset_lock(self, _btn):
        subprocess.Popen(["python3", WALLPAPER_PY, "reset-lock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self._close()

    def pick_random(self, _btn):
        if self.files:
            pool = [p for p in self.files if os.path.abspath(p) != os.path.abspath(self.cur_wp)] or self.files
            self.apply_wp(random.choice(pool))

    def on_key(self, _w, event):
        name = Gdk.keyval_name(event.keyval)
        if name in ("Escape", "q"):
            self._close()
            return True
        if name in ("Left", "h"):
            self._animate_to(self.sel_idx - 1)
            return True
        if name in ("Right", "l"):
            self._animate_to(self.sel_idx + 1)
            return True
        if name in ("Return", "KP_Enter") and self.files:
            self.apply_wp(self.files[self.sel_idx])
            return True
        return False

    def present_picker(self):
        if self._backdrop is not None:
            self._backdrop.show_all()
            disp = Gdk.Display.get_default()
            if disp is not None:
                disp.sync()
        self.show_all()

    def _close(self):
        if self._closing:
            return
        self._closing = True
        if self._anim_id:
            GLib.source_remove(self._anim_id)
            self._anim_id = 0
        if self._backdrop is not None:
            bd, self._backdrop = self._backdrop, None
            bd.destroy()
        self.destroy()

    def _on_destroy(self, _w):
        self._closing = True
        if self._anim_id:
            GLib.source_remove(self._anim_id)
            self._anim_id = 0
        if self._backdrop is not None:
            bd, self._backdrop = self._backdrop, None
            bd.destroy()
        Gtk.main_quit()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", choices=["home", "lock"], default="home")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    files = list_wallpapers()
    if args.dry_run:
        ok = 0
        for fp in files[:6]:
            ensure_thumb(fp)
            ok += 1
        print(f"OK: target={args.target} found={len(files)} vstrip_thumbnails={ok}")
        return 0
    win = WallpaperStripPicker(files, target=args.target)
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: (win._close(), False)[1])
    win.present_picker()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
