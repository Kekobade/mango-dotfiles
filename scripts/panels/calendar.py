#!/usr/bin/env python3
"""KDE-style Calendar popup anchored top-center beneath the clock (LayerShell + GTK3)."""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import GLib, Gtk, LayerPanel, run_panel


class CalendarPanel(LayerPanel):
    def __init__(self):
        super().__init__("calendar", "󰥔  Calendar", width=310, align="center")

        self.time_lbl = Gtk.Label(xalign=0)
        self.time_lbl.get_style_context().add_class("panel-title")
        self.date_lbl = Gtk.Label(xalign=0)
        self.date_lbl.get_style_context().add_class("muted")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top.get_style_context().add_class("row-card")
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        vbox.pack_start(self.time_lbl, False, False, 0)
        vbox.pack_start(self.date_lbl, False, False, 0)
        top.pack_start(vbox, True, True, 0)

        btn_today = Gtk.Button(label="Today")
        btn_today.connect("clicked", self.go_today)
        top.pack_end(btn_today, False, False, 0)
        self.root.pack_start(top, False, False, 0)

        self.cal = Gtk.Calendar()
        self.root.pack_start(self.cal, True, True, 4)

        self._tick_id = 0
        self._tick()
        self._tick_id = GLib.timeout_add_seconds(1, self._tick)

    def on_cleanup(self):
        if self._tick_id:
            GLib.source_remove(self._tick_id)
            self._tick_id = 0

    def _tick(self):
        if self._closing:
            self._tick_id = 0
            return False
        now = datetime.datetime.now()
        self.time_lbl.set_text(now.strftime("%H:%M:%S"))
        self.date_lbl.set_text(now.strftime("%A, %B %d, %Y"))
        return True

    def go_today(self, _btn):
        now = datetime.datetime.now()
        self.cal.select_month(now.month - 1, now.year)
        self.cal.select_day(now.day)


if __name__ == "__main__":
    if "--check" in sys.argv:
        print(f"OK: {datetime.datetime.now().isoformat()}")
        raise SystemExit(0)
    raise SystemExit(run_panel("calendar", CalendarPanel))
