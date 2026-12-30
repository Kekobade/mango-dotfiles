#!/usr/bin/env python3
"""KDE-style Display Brightness, Night Light & Do Not Disturb popup (LayerShell + GTK3)."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import GLib, Gtk, LayerPanel, make_section, run_panel


def get_brightness():
    try:
        out = subprocess.check_output(["brightnessctl", "-m"], text=True).strip()
        pct = out.split(",")[3].rstrip("%")
        return int(pct)
    except Exception:
        return 100


def is_running(proc):
    return subprocess.run(["pgrep", "-x", proc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def is_dnd():
    out = subprocess.run(["makoctl", "mode"], capture_output=True, text=True).stdout
    return "do-not-disturb" in out.splitlines()


class BrightnessPanel(LayerPanel):
    def __init__(self):
        super().__init__("brightness", "󰃟  Display & Focus", width=330, align="right")
        self._busy = False
        self._bri_timer = None
        btn_set = Gtk.Button(label="󰒓")
        btn_set.get_style_context().add_class("icon-btn")
        btn_set.set_tooltip_text("Settings")
        btn_set.connect("clicked", lambda _b: (subprocess.Popen(["python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.py")], start_new_session=True), self.destroy()))
        self.add_header_widget(btn_set)

        self.root.pack_start(make_section("Brightness"), False, False, 0)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.get_style_context().add_class("row-card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        cur = get_brightness()
        top.pack_start(Gtk.Label(label="󰃟  Screen brightness", xalign=0), True, True, 0)
        self.val_lbl = Gtk.Label(label=f"{cur}%")
        self.val_lbl.get_style_context().add_class("muted")
        top.pack_end(self.val_lbl, False, False, 0)
        card.pack_start(top, False, False, 0)

        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 1)
        self.scale.set_draw_value(False)
        self.scale.set_value(max(5, min(100, cur)))
        self.scale.connect("value-changed", self.on_scale)
        card.pack_start(self.scale, False, False, 0)

        presets = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for p in (15, 40, 70, 100):
            b = Gtk.Button(label=f"{p}%")
            b.connect("clicked", lambda _b, v=p: self.scale.set_value(v))
            presets.pack_start(b, True, True, 0)
        card.pack_start(presets, False, False, 0)
        self.root.pack_start(card, False, False, 0)

        self.root.pack_start(make_section("Night Light & Calm"), False, False, 0)

        # Night light row
        nl_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        nl_card.get_style_context().add_class("row-card")
        nl_card.pack_start(Gtk.Label(label="󰖔  Night warmth (3800K)", xalign=0), True, True, 0)
        self.sw_nl = Gtk.Switch()
        self.sw_nl.set_valign(Gtk.Align.CENTER)
        self.sw_nl.set_active(is_running("wlsunset"))
        self.sw_nl.connect("notify::active", self.on_night)
        nl_card.pack_end(self.sw_nl, False, False, 0)
        self.root.pack_start(nl_card, False, False, 0)

        # DND row
        dnd_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dnd_card.get_style_context().add_class("row-card")
        dnd_card.pack_start(Gtk.Label(label="󰂛  Do Not Disturb", xalign=0), True, True, 0)
        self.sw_dnd = Gtk.Switch()
        self.sw_dnd.set_valign(Gtk.Align.CENTER)
        self.sw_dnd.set_active(is_dnd())
        self.sw_dnd.connect("notify::active", self.on_dnd)
        dnd_card.pack_end(self.sw_dnd, False, False, 0)
        self.root.pack_start(dnd_card, False, False, 0)

    def on_cleanup(self):
        if self._bri_timer is not None:
            GLib.source_remove(self._bri_timer)
            self._bri_timer = None

    def on_scale(self, sc):
        v = int(sc.get_value())
        self.val_lbl.set_text(f"{v}%")
        if self._bri_timer is not None:
            GLib.source_remove(self._bri_timer)
        def fire(val=v):
            self._bri_timer = None
            subprocess.Popen(["brightnessctl", "set", f"{val}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return False
        self._bri_timer = GLib.timeout_add(30, fire)

    def on_night(self, sw, _pspec):
        if sw.get_active():
            if not is_running("wlsunset"):
                subprocess.Popen(["wlsunset", "-t", "3800", "-T", "6500"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            subprocess.run(["pkill", "-x", "wlsunset"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_dnd(self, sw, _pspec):
        mode = "-a" if sw.get_active() else "-r"
        subprocess.run(["makoctl", "mode", mode, "do-not-disturb"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    if "--check" in sys.argv:
        print(f"OK: brightness={get_brightness()}% wlsunset={is_running('wlsunset')} dnd={is_dnd()}")
        raise SystemExit(0)
    raise SystemExit(run_panel("brightness", BrightnessPanel))
