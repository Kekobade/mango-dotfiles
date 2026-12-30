#!/usr/bin/env python3
"""Minimal theme-matched pin-to-desktop image viewer for MangoCapture (GTK3)."""
import os
import subprocess
import sys

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("GLib", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

GLib.set_prgname("mangocapture-pin")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THEME_ENV = os.path.join(ROOT, "mango", "capture-theme.env")

def load_colors():
    bg, border = "#11100f", "#e5e0d6"
    if os.path.exists(THEME_ENV):
        with open(THEME_ENV, "r", encoding="utf-8") as f:
            for line in f:
                if "=" in line and not line.startswith("#"):
                    k, v = line.strip().split("=", 1)
                    v = v.strip('"')
                    if k == "CAP_BG":
                        bg = v
                    elif k == "CAP_BORDER":
                        border = v
    return bg, border

class PinWindow(Gtk.Window):
    def __init__(self, image_path):
        super().__init__(title="mangocapture-pin")
        self.image_path = image_path
        self.orig = GdkPixbuf.Pixbuf.new_from_file(image_path)
        self.scale = 1.0

        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_resizable(False)
        self.set_wmclass("mangocapture-pin", "mangocapture-pin")

        bg, border = load_colors()
        provider = Gtk.CssProvider()
        css = f"""
        window {{ background-color: {bg}; border: 1px solid {border}; }}
        """.encode("utf-8")
        provider.load_from_data(css)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self.img = Gtk.Image.new_from_pixbuf(self.orig)
        ev = Gtk.EventBox()
        ev.add(self.img)
        ev.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.SCROLL_MASK
        )
        ev.connect("button-press-event", self.on_click)
        ev.connect("scroll-event", self.on_scroll)
        self.add(ev)

        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)

        # Clamp initial size neatly if larger than 80% of 1280x720
        w, h = self.orig.get_width(), self.orig.get_height()
        if w > 960 or h > 540:
            self.scale = min(960 / w, 540 / h)
            self.apply_scale()

    def apply_scale(self):
        self.scale = max(0.25, min(3.0, self.scale))
        nw = max(40, int(self.orig.get_width() * self.scale))
        nh = max(40, int(self.orig.get_height() * self.scale))
        scaled = self.orig.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
        self.img.set_from_pixbuf(scaled)
        self.resize(nw, nh)

    def copy_image(self):
        with open(self.image_path, "rb") as f:
            subprocess.run(["wl-copy", "--type", "image/png"], stdin=f, check=False)

    def on_click(self, _widget, event):
        if event.button == 1:
            self.begin_move_drag(event.button, int(event.x_root), int(event.y_root), event.time)
        elif event.button == 3:
            menu = Gtk.Menu()
            for label, fn in [
                ("Copy image (c)", self.copy_image),
                ("Reset size (0)", lambda: (setattr(self, "scale", 1.0), self.apply_scale())),
                ("Close (q / Esc)", self.destroy),
            ]:
                item = Gtk.MenuItem(label=label)
                item.connect("activate", lambda _i, f=fn: f())
                menu.append(item)
            menu.show_all()
            menu.popup_at_pointer(event)
        return True

    def on_scroll(self, _widget, event):
        if event.direction == Gdk.ScrollDirection.UP:
            self.scale *= 1.1
            self.apply_scale()
        elif event.direction == Gdk.ScrollDirection.DOWN:
            self.scale /= 1.1
            self.apply_scale()
        return True

    def on_key(self, _widget, event):
        name = Gdk.keyval_name(event.keyval)
        if name in ("Escape", "q"):
            self.destroy()
        elif name == "c":
            self.copy_image()
        elif name == "0":
            self.scale = 1.0
            self.apply_scale()
        elif name in ("plus", "equal"):
            self.scale *= 1.1
            self.apply_scale()
        elif name == "minus":
            self.scale /= 1.1
            self.apply_scale()

def main():
    args = [a for a in sys.argv[1:] if a != "--check"]
    if not args or not os.path.isfile(args[0]):
        print("Usage: mangocapture-pin.py <image.png>", file=sys.stderr)
        return 1
    if "--check" in sys.argv:
        GdkPixbuf.Pixbuf.new_from_file(args[0])
        print("OK")
        return 0
    win = PinWindow(args[0])
    win.show_all()
    Gtk.main()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
