#!/usr/bin/env python3
"""Minimal searchable Clipboard History popup (LayerShell + GTK3 + cliphist)."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import Gtk, LayerPanel, notify, run_panel


def fetch_items():
    try:
        out = subprocess.check_output(["cliphist", "list"], text=True, stderr=subprocess.DEVNULL)
        return [l for l in out.splitlines() if l.strip()][:80]
    except Exception:
        return []


class ClipboardPanel(LayerPanel):
    def __init__(self):
        super().__init__("clipboard", "󰅍  Clipboard", width=390, align="right", margin_right=17)
        self.items = fetch_items()

        btn_clear = Gtk.Button(label="Clear")
        btn_clear.get_style_context().add_class("danger-btn")
        btn_clear.connect("clicked", self.on_clear)
        self.add_header_widget(btn_clear)

        self.search = Gtk.Entry()
        self.search.set_placeholder_text("Search clipboard...")
        self.search.connect("changed", lambda _e: self.render())
        self.root.pack_start(self.search, False, False, 4)

        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
        self.scroll.set_overlay_scrolling(True)
        self.scroll.set_max_content_height(360)
        self.scroll.set_propagate_natural_height(True)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.scroll.add(self.box)
        self.root.pack_start(self.scroll, True, True, 0)

        self.render()

    def render(self):
        self.suppress_focus_close(0.6)
        for c in self.box.get_children():
            self.box.remove(c)
        q = self.search.get_text().strip().lower()
        hits = [i for i in self.items if not q or q in i.lower()]
        if not hits:
            lbl = Gtk.Label(label="Clipboard is empty.", xalign=0)
            lbl.get_style_context().add_class("muted")
            self.box.pack_start(lbl, False, False, 6)
        else:
            for raw in hits:
                # Strip cliphist numeric id prefix for display
                preview = raw.split("\t", 1)[1] if "\t" in raw else raw
                btn = Gtk.Button()
                btn.get_style_context().add_class("row-card")
                lbl = Gtk.Label(label=preview[:64], xalign=0)
                lbl.set_ellipsize(3)
                btn.add(lbl)
                btn.connect("clicked", self.on_pick, raw)
                self.box.pack_start(btn, False, False, 0)
        self.box.show_all()

    def on_pick(self, _btn, raw):
        dec = subprocess.run(["cliphist", "decode"], input=raw.encode("utf-8"), capture_output=True)
        if dec.returncode == 0:
            subprocess.run(["wl-copy"], input=dec.stdout, check=False)
        self._close()

    def on_clear(self, _btn):
        subprocess.run(["cliphist", "wipe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["wl-copy", "--clear"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.items = []
        self.render()
        notify("Clipboard", "History cleared")


if __name__ == "__main__":
    if "--check" in sys.argv:
        print(f"OK: items={len(fetch_items())}")
        raise SystemExit(0)
    raise SystemExit(run_panel("clipboard", ClipboardPanel))
