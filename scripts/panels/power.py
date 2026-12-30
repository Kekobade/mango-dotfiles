#!/usr/bin/env python3
"""KDE-style Battery, Power Profiles (tuned-adm), and Session popup (LayerShell + GTK3)."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import Gtk, LayerPanel, make_section, run_bg, run_panel


def read_sys(path, default=""):
    try:
        return open(path, "r", encoding="utf-8").read().strip()
    except OSError:
        return default


def get_active_profile():
    try:
        out = subprocess.check_output(["tuned-adm", "active"], text=True, stderr=subprocess.DEVNULL)
        if ": " in out:
            return out.split(": ", 1)[1].strip()
    except Exception:
        pass
    return "default"


def get_power_state(include_profile=True):
    cap = read_sys("/sys/class/power_supply/BAT1/capacity", "?")
    status = read_sys("/sys/class/power_supply/BAT1/status", "Unknown")
    prof = get_active_profile() if include_profile else ""
    return {"cap": cap, "status": status, "profile": prof}


class PowerPanel(LayerPanel):
    def __init__(self):
        super().__init__("power", "󰐥  Power & Battery", width=330, align="right")
        st = get_power_state(include_profile=False)
        btn_set = Gtk.Button(label="󰒓")
        btn_set.get_style_context().add_class("icon-btn")
        btn_set.set_tooltip_text("Settings")
        btn_set.connect("clicked", lambda _b: (subprocess.Popen(["python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.py")], start_new_session=True), self.destroy()))
        self.add_header_widget(btn_set)

        # Battery card
        bat_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bat_card.get_style_context().add_class("row-card")
        icon = "󰂄" if st["status"] == "Charging" else "󰁹"
        big = Gtk.Label(label=f"{icon}  {st['cap']}%", xalign=0)
        big.get_style_context().add_class("panel-title")
        bat_card.pack_start(big, False, False, 0)
        sub = Gtk.Label(label=st["status"], xalign=1)
        sub.get_style_context().add_class("muted")
        bat_card.pack_end(sub, True, True, 0)
        self.root.pack_start(bat_card, False, False, 0)

        # Power profiles (tuned-adm)
        self.root.pack_start(make_section("Power Profile"), False, False, 0)
        prow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.prof_btns = {}
        for label, prof_id in [("Saver", "powersave"), ("Balanced", "balanced"), ("Perf", "throughput-performance")]:
            b = Gtk.Button(label=label)
            if st["profile"] == prof_id:
                b.get_style_context().add_class("accent-btn")
            b.connect("clicked", self.set_profile, prof_id)
            prow.pack_start(b, True, True, 0)
            self.prof_btns[prof_id] = b
        self.root.pack_start(prow, False, False, 0)

        # Session controls
        self.root.pack_start(make_section("Session"), False, False, 0)
        grid = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        actions = [
            ("󰌾  Lock",     lambda: subprocess.Popen([os.path.expanduser("~/dotfiles-mango/scripts/lock.sh")], start_new_session=True), False),
            ("󰤄  Suspend",  lambda: subprocess.Popen(["systemctl", "suspend"]), False),
            ("󰍃  Logout",   lambda: subprocess.Popen(["mmsg", "dispatch", "quit"]), True),
            ("󰜉  Reboot",   lambda: subprocess.Popen(["systemctl", "reboot"]), True),
            ("󰐥  Power Off", lambda: subprocess.Popen(["systemctl", "poweroff"]), True),
        ]
        for idx, (label, fn, danger) in enumerate(actions):
            b = Gtk.Button(label=label)
            if danger:
                b.get_style_context().add_class("danger-btn")
            b.connect("clicked", lambda _b, f=fn: (f(), self.destroy()))
            if idx == 4:
                grid.attach(b, 0, 2, 2, 1)
            else:
                r, c = divmod(idx, 2)
                grid.attach(b, c, r, 1, 1)
        self.root.pack_start(grid, False, False, 0)
        # Load tuned-adm profile asynchronously (~0.48s) so panel opens instantly on click.
        run_bg(get_active_profile, self._on_profile_loaded)

    def _on_profile_loaded(self, prof):
        if isinstance(prof, Exception) or self._closing:
            return False
        for pid, b in self.prof_btns.items():
            ctx = b.get_style_context()
            if pid == prof:
                ctx.add_class("accent-btn")
            else:
                ctx.remove_class("accent-btn")
        return False

    def set_profile(self, _btn, prof_id):
        res = subprocess.run(["tuned-adm", "profile", prof_id], capture_output=True)
        if res.returncode != 0:
            subprocess.Popen(["pkexec", "tuned-adm", "profile", prof_id], start_new_session=True)
        for pid, b in self.prof_btns.items():
            ctx = b.get_style_context()
            if pid == prof_id:
                ctx.add_class("accent-btn")
            else:
                ctx.remove_class("accent-btn")


if __name__ == "__main__":
    if "--check" in sys.argv:
        print(f"OK: {get_power_state()}")
        raise SystemExit(0)
    raise SystemExit(run_panel("power", PowerPanel))
