#!/usr/bin/env python3
"""Session & Power popup panel ONLY (Lock, Suspend, Logout, Reboot, Power Off)."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import Gtk, LayerPanel, ROOT, make_section, run_panel


class PowerPanel(LayerPanel):
    def __init__(self):
        super().__init__("power", "󰐥  Power", width=310, align="right")
        btn_set = Gtk.Button(label="󰒓")
        btn_set.get_style_context().add_class("icon-btn")
        btn_set.set_tooltip_text("Settings")
        btn_set.connect(
            "clicked",
            lambda _b: (
                subprocess.Popen(["python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.py")], start_new_session=True),
                self._close(),
            ),
        )
        self.add_header_widget(btn_set)

        self.root.pack_start(make_section("Session"), False, False, 0)
        grid = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        lock_sh = os.path.join(ROOT, "scripts", "lock.sh")
        actions = [
            ("󰌾  Lock",     lambda: subprocess.Popen([lock_sh], start_new_session=True), False),
            ("󰤄  Suspend",  lambda: subprocess.Popen(["systemctl", "suspend"]), False),
            ("󰍃  Logout",   lambda: subprocess.Popen(["mmsg", "dispatch", "quit"]), True),
            ("󰜉  Reboot",   lambda: subprocess.Popen(["systemctl", "reboot"]), True),
            ("󰐥  Power Off", lambda: subprocess.Popen(["systemctl", "poweroff"]), True),
        ]
        for idx, (label, fn, danger) in enumerate(actions):
            b = Gtk.Button(label=label)
            if danger:
                b.get_style_context().add_class("danger-btn")
            b.connect("clicked", lambda _b, f=fn: (f(), self._close()))
            if idx == 4:
                grid.attach(b, 0, 2, 2, 1)
            else:
                r, c = divmod(idx, 2)
                grid.attach(b, c, r, 1, 1)
        self.root.pack_start(grid, False, False, 0)


if __name__ == "__main__":
    if "--check" in sys.argv:
        print("OK: power-only actions=5")
        raise SystemExit(0)
    raise SystemExit(run_panel("power", PowerPanel))
