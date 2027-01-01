#!/usr/bin/env python3
"""Battery-only popup panel (LayerShell + GTK3): level, status, health, and power profiles."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import Gtk, LayerPanel, make_section, run_bg, run_panel


def find_bat():
    base = "/sys/class/power_supply"
    if not os.path.isdir(base):
        return ""
    for name in sorted(os.listdir(base)):
        if name.startswith("BAT"):
            return os.path.join(base, name)
    return ""


def read_sys(path, default=""):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return default


def read_num(path):
    v = read_sys(path, "")
    try:
        return int(v)
    except ValueError:
        return None


def get_active_profile():
    try:
        with open("/etc/tuned/active_profile", "r", encoding="utf-8") as f:
            prof = f.read().strip()
            if prof:
                return prof
    except OSError:
        pass
    try:
        out = subprocess.check_output(["tuned-adm", "active"], text=True, stderr=subprocess.DEVNULL)
        if ": " in out:
            return out.split(": ", 1)[1].strip()
    except Exception:
        pass
    return "default"


def get_battery_info():
    bat = find_bat()
    if not bat:
        return {"cap": "?", "status": "No battery", "health": "", "cycles": "", "tech": ""}
    cap = read_sys(os.path.join(bat, "capacity"), "?")
    status = read_sys(os.path.join(bat, "status"), "Unknown")
    tech = read_sys(os.path.join(bat, "technology"), "")
    cyc = read_num(os.path.join(bat, "cycle_count"))
    full = read_num(os.path.join(bat, "energy_full")) or read_num(os.path.join(bat, "charge_full"))
    design = read_num(os.path.join(bat, "energy_full_design")) or read_num(os.path.join(bat, "charge_full_design"))
    health = f"{min(100, int(round(full * 100 / design)))}%" if (full and design and design > 0) else ""
    cycles = str(cyc) if (cyc is not None and cyc > 0) else ""
    return {"cap": cap, "status": status, "health": health, "cycles": cycles, "tech": tech}


class BatteryPanel(LayerPanel):
    def __init__(self):
        super().__init__("battery", "󰁹  Battery", width=330, align="right")
        st = get_battery_info()

        # Main battery status card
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

        # Level bar (flat, theme-matched — avoids Adwaita bevel/backdrop dim)
        try:
            pct = max(0.0, min(1.0, int(st["cap"]) / 100.0))
        except ValueError:
            pct = 0.0
        from gi.repository import Gdk
        t = self.theme
        pcss = (
            f"progressbar.bat-bar, progressbar.bat-bar:backdrop {{ background: transparent; border: none; }}"
            f"progressbar.bat-bar trough, progressbar.bat-bar:backdrop trough {{ background-color: {t['BORDER']}; background-image: none; border: none; border-radius: 0px; box-shadow: none; min-height: 6px; }}"
            f"progressbar.bat-bar progress, progressbar.bat-bar:backdrop progress {{ background-color: {t['ACCENT']}; background-image: none; border: none; border-radius: 0px; box-shadow: none; min-height: 6px; }}"
        ).encode("utf-8")
        pp = Gtk.CssProvider()
        pp.load_from_data(pcss)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), pp, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
        )
        pbar = Gtk.ProgressBar()
        pbar.get_style_context().add_class("bat-bar")
        pbar.set_fraction(pct)
        pbar.set_margin_bottom(2)
        self.root.pack_start(pbar, False, False, 0)

        # Battery details (only show fields actually exposed by hardware)
        details = []
        if st["tech"]:
            details.append(("Type", st["tech"]))
        if st["health"]:
            details.append(("Health", st["health"]))
        if st["cycles"]:
            details.append(("Cycles", st["cycles"]))
        if details:
            info_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            info_card.get_style_context().add_class("row-card")
            for k, v in details:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                kl = Gtk.Label(label=k, xalign=0)
                kl.get_style_context().add_class("muted")
                vl = Gtk.Label(label=v, xalign=1)
                row.pack_start(kl, True, True, 0)
                row.pack_end(vl, False, False, 0)
                info_card.pack_start(row, False, False, 0)
            self.root.pack_start(info_card, False, False, 0)

        # Power profiles (tuned-adm) — strictly battery/performance tuning, no power off/sleep
        self.root.pack_start(make_section("Power Profile"), False, False, 0)
        prow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.prof_btns = {}
        for label, prof_id in [("Saver", "powersave"), ("Balanced", "balanced"), ("Perf", "throughput-performance")]:
            b = Gtk.Button(label=label)
            b.connect("clicked", self.set_profile, prof_id)
            prow.pack_start(b, True, True, 0)
            self.prof_btns[prof_id] = b
        self.root.pack_start(prow, False, False, 0)

        self._on_profile_loaded(get_active_profile())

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
        self.suppress_focus_close(0.8)
        def act():
            res = subprocess.run(["tuned-adm", "profile", prof_id], capture_output=True)
            if res.returncode != 0:
                subprocess.Popen(["pkexec", "tuned-adm", "profile", prof_id], start_new_session=True)
            return prof_id
        run_bg(act, self._on_profile_loaded)


if __name__ == "__main__":
    if "--check" in sys.argv:
        st = get_battery_info()
        print(f"OK: {st} profile={get_active_profile()}")
        raise SystemExit(0)
    raise SystemExit(run_panel("battery", BatteryPanel))
