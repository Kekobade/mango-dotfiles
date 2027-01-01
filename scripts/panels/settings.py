#!/usr/bin/env python3
"""Minimal KDE-style Settings popup: Home & Lock screen wallpapers and system actions."""
import json
import os
import shutil
import subprocess
import sys

from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import Gtk, LayerPanel, ROOT, make_section, notify, run_panel

import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

HOME_WP_FILE = os.path.join(ROOT, ".current-wallpaper")
LOCK_WP_FILE = os.path.join(ROOT, ".lock-wallpaper")
PICKER_PY = os.path.join(ROOT, "scripts", "wallpaper-picker-gui.py")
WALLPAPER_PY = os.path.join(ROOT, "scripts", "wallpaper.py")
LOCK_SH = os.path.join(ROOT, "scripts", "lock.sh")
KEYS_SH = os.path.join(ROOT, "scripts", "keybinds-sheet.sh")
CAVA_PY = os.path.join(ROOT, "scripts", "media-cava.py")
CAVA_STATE = os.path.join(ROOT, ".cava-style")
THUMB_CACHE = os.path.expanduser("~/.cache/mango-wp-thumbs")


def read_json(path):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def mini_thumb(path):
    if not path or not os.path.isfile(path):
        return None
    try:
        os.makedirs(THUMB_CACHE, exist_ok=True)
        out = os.path.join(THUMB_CACHE, f"mini-{os.path.basename(path)}.jpg")
        st = os.stat(path)
        if not os.path.exists(out) or os.path.getmtime(out) < st.st_mtime:
            with Image.open(path) as im:
                im = im.convert("RGB")
                ImageOps.fit(im, (72, 42), method=Image.Resampling.LANCZOS).save(out, "JPEG", quality=85)
        return GdkPixbuf.Pixbuf.new_from_file(out)
    except Exception:
        return None


class SettingsPanel(LayerPanel):
    def __init__(self):
        super().__init__("settings", "󰒓  Settings", width=404, align="right")

        # --- Wallpapers (Home & Lock separate!) ---
        self.root.pack_start(make_section("Wallpapers"), False, False, 0)
        home_data = read_json(HOME_WP_FILE)
        lock_data = read_json(LOCK_WP_FILE)
        home_wp = home_data.get("wallpaper", "")
        lock_custom = lock_data.get("wallpaper", "")

        self.root.pack_start(self._wp_row("Home screen", home_wp, "home", False), False, False, 0)
        self.root.pack_start(
            self._wp_row("Lock screen", lock_custom or home_wp, "lock", bool(lock_custom)),
            False, False, 0,
        )

        # --- Sound Bar style switcher (instant live switch, zero restart) ---
        self.root.pack_start(make_section("Sound Bar"), False, False, 0)
        cur_cava = "blocks"
        if os.path.exists(CAVA_STATE):
            try:
                with open(CAVA_STATE, "r", encoding="utf-8") as f:
                    cur_cava = f.read().strip() or cur_cava
            except OSError:
                pass
        cava_row = Gtk.Grid(column_spacing=5, row_spacing=5, column_homogeneous=True)
        self._cava_btns = {}
        for idx, (label, style_id) in enumerate([
            ("Blocks", "blocks"),
            ("Wave", "wave"),
            ("Braille", "braille"),
            ("Dots", "dots"),
            ("Shade", "shade"),
            ("Off", "off"),
        ]):
            b = Gtk.Button(label=label)
            if style_id == cur_cava:
                b.get_style_context().add_class("accent-btn")
            b.connect("clicked", self.on_switch_cava, style_id)
            r, c = divmod(idx, 3)
            cava_row.attach(b, c, r, 1, 1)
            self._cava_btns[style_id] = b
        self.root.pack_start(cava_row, False, False, 0)

        # --- System ---
        self.root.pack_start(make_section("System"), False, False, 0)
        locker = "gtklock" if shutil.which("gtklock") else "swaylock"
        sys_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl = Gtk.Label(label=f"Locker: {locker}", xalign=0)
        lbl.get_style_context().add_class("muted")
        sys_row.pack_start(lbl, True, True, 0)
        btn_keys = Gtk.Button(label="Shortcuts")
        btn_keys.connect("clicked", lambda _b: (subprocess.Popen([KEYS_SH], start_new_session=True), self._close()))
        sys_row.pack_end(btn_keys, False, False, 0)
        btn_lock = Gtk.Button(label="󰌾  Lock")
        btn_lock.connect("clicked", lambda _b: (subprocess.Popen([LOCK_SH], start_new_session=True), self._close()))
        sys_row.pack_end(btn_lock, False, False, 0)
        self.root.pack_start(sys_row, False, False, 0)

    def _wp_row(self, title, wp_path, target, is_custom):
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        card.get_style_context().add_class("row-card")
        pb = mini_thumb(wp_path)
        if pb:
            card.pack_start(Gtk.Image.new_from_pixbuf(pb), False, False, 0)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        info.pack_start(Gtk.Label(label=title, xalign=0), False, False, 0)
        if target == "lock" and not is_custom:
            sub = "same as home"
        else:
            sub = os.path.basename(wp_path) if wp_path else "none selected"
        sl = Gtk.Label(label=sub[:26], xalign=0)
        sl.get_style_context().add_class("muted")
        info.pack_start(sl, False, False, 0)
        card.pack_start(info, True, True, 0)

        btns = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        chg = Gtk.Button(label="Change")
        chg.connect("clicked", lambda _b: (subprocess.Popen(["python3", PICKER_PY, "--target", target], start_new_session=True), self._close()))
        btns.pack_start(chg, False, False, 0)
        if target == "lock" and is_custom:
            rst = Gtk.Button(label="Reset")
            rst.connect("clicked", self.on_reset_lock)
            btns.pack_start(rst, False, False, 0)
        card.pack_end(btns, False, False, 0)
        return card

    def on_switch_cava(self, _btn, style_id):
        self.suppress_focus_close(0.5)
        for sid, b in self._cava_btns.items():
            ctx = b.get_style_context()
            ctx.add_class("accent-btn") if sid == style_id else ctx.remove_class("accent-btn")
        subprocess.run(["python3", CAVA_PY, "--set", style_id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_reset_lock(self, _btn):
        subprocess.run(["python3", WALLPAPER_PY, "reset-lock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        notify("Lock Screen", "Reset to match home wallpaper")
        self._close()


if __name__ == "__main__":
    if "--check" in sys.argv:
        print(f"OK: home={bool(read_json(HOME_WP_FILE).get('wallpaper'))} custom_lock={bool(read_json(LOCK_WP_FILE).get('wallpaper'))}")
        raise SystemExit(0)
    raise SystemExit(run_panel("settings", SettingsPanel))
