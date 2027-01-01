#!/usr/bin/env python3
"""KDE-style Display Brightness, Transparency, Night Light & Do Not Disturb popup."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import GLib, Gtk, LayerPanel, ROOT, make_section, run_panel

OPACITY_SH = os.path.join(ROOT, "scripts", "opacity.sh")


def get_brightness():
    try:
        out = subprocess.check_output(["brightnessctl", "-m"], text=True).strip()
        pct = out.split(",")[3].rstrip("%")
        return int(pct)
    except Exception:
        return 100


def get_opacity():
    try:
        out = subprocess.check_output([OPACITY_SH, "status"], text=True).strip().split()
        return out[0] == "1", int(out[1]), int(out[2])
    except Exception:
        return True, 88, 40


def is_running(proc):
    return subprocess.run(["pgrep", "-x", proc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def is_dnd():
    out = subprocess.run(["makoctl", "mode"], capture_output=True, text=True).stdout
    return "do-not-disturb" in out.splitlines()


class BrightnessPanel(LayerPanel):
    def __init__(self):
        super().__init__("brightness", "󰃟  Display & Focus", width=336, align="right", margin_right=21)
        self._bri_timer = None
        self._op_timer = None

        btn_set = Gtk.Button(label="󰒓")
        btn_set.get_style_context().add_class("icon-btn")
        btn_set.set_tooltip_text("Settings")
        btn_set.connect(
            "clicked",
            lambda _b: (
                subprocess.Popen(
                    ["python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.py")],
                    start_new_session=True,
                ),
                self._close(),
            ),
        )
        self.add_header_widget(btn_set)

        # Brightness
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
        self.root.pack_start(card, False, False, 0)

        # Transparency (zero-lag, blur stays off)
        op_on, op_win, op_term = get_opacity()
        self.root.pack_start(make_section("Transparency"), False, False, 0)
        op_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        op_card.get_style_context().add_class("row-card")

        op_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        op_top.pack_start(Gtk.Label(label="󰂵  Enable transparency", xalign=0), True, True, 0)
        self.sw_op = Gtk.Switch()
        self.sw_op.set_valign(Gtk.Align.CENTER)
        self.sw_op.set_active(op_on)
        self.sw_op.connect("notify::active", self.on_op_toggle)
        op_top.pack_end(self.sw_op, False, False, 0)
        op_card.pack_start(op_top, False, False, 0)

        w_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        w_row.pack_start(Gtk.Label(label="Windows (all apps)", xalign=0), True, True, 0)
        self.op_win_lbl = Gtk.Label(label=f"{op_win}%")
        self.op_win_lbl.get_style_context().add_class("muted")
        w_row.pack_end(self.op_win_lbl, False, False, 0)
        op_card.pack_start(w_row, False, False, 0)

        self.op_win_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 40, 100, 1)
        self.op_win_scale.set_draw_value(False)
        self.op_win_scale.set_value(op_win)
        self.op_win_scale.set_sensitive(op_on)
        self.op_win_scale.connect("value-changed", self.on_op_slider)
        op_card.pack_start(self.op_win_scale, False, False, 0)

        t_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        t_row.pack_start(Gtk.Label(label="Terminal / Rofi", xalign=0), True, True, 0)
        self.op_term_lbl = Gtk.Label(label=f"{op_term}%")
        self.op_term_lbl.get_style_context().add_class("muted")
        t_row.pack_end(self.op_term_lbl, False, False, 0)
        op_card.pack_start(t_row, False, False, 0)

        self.op_term_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 40, 100, 1)
        self.op_term_scale.set_draw_value(False)
        self.op_term_scale.set_value(op_term)
        self.op_term_scale.set_sensitive(op_on)
        self.op_term_scale.connect("value-changed", self.on_op_slider)
        op_card.pack_start(self.op_term_scale, False, False, 0)
        self.root.pack_start(op_card, False, False, 0)

        # Night light & DND
        self.root.pack_start(make_section("Night Light & Calm"), False, False, 0)
        nl_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        nl_card.get_style_context().add_class("row-card")
        nl_card.pack_start(Gtk.Label(label="󰖔  Night warmth (3800K)", xalign=0), True, True, 0)
        self.sw_nl = Gtk.Switch()
        self.sw_nl.set_valign(Gtk.Align.CENTER)
        self.sw_nl.set_active(is_running("wlsunset"))
        self.sw_nl.connect("notify::active", self.on_night)
        nl_card.pack_end(self.sw_nl, False, False, 0)
        self.root.pack_start(nl_card, False, False, 0)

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
        if self._op_timer is not None:
            GLib.source_remove(self._op_timer)
            self._op_timer = None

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

    def on_op_toggle(self, sw, _pspec):
        active = sw.get_active()
        self.op_win_scale.set_sensitive(active)
        self.op_term_scale.set_sensitive(active)
        self.suppress_focus_close(1.5)
        subprocess.Popen([OPACITY_SH, "on" if active else "off"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_op_slider(self, _sc):
        win_v = int(self.op_win_scale.get_value())
        term_v = int(self.op_term_scale.get_value())
        self.op_win_lbl.set_text(f"{win_v}%")
        self.op_term_lbl.set_text(f"{term_v}%")
        self.suppress_focus_close(1.5)
        if self._op_timer is not None:
            GLib.source_remove(self._op_timer)

        def fire(wv=win_v, tv=term_v):
            self._op_timer = None
            subprocess.Popen([OPACITY_SH, "set", str(wv), str(tv)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return False

        self._op_timer = GLib.timeout_add(120, fire)

    def on_night(self, sw, _pspec):
        if sw.get_active():
            if not is_running("wlsunset"):
                subprocess.Popen(["wlsunset", "-t", "3800", "-T", "6500"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            subprocess.Popen(["pkill", "-x", "wlsunset"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_dnd(self, sw, _pspec):
        mode = "-a" if sw.get_active() else "-r"
        subprocess.Popen(["makoctl", "mode", mode, "do-not-disturb"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    if "--check" in sys.argv:
        op_on, op_w, op_t = get_opacity()
        print(f"OK: brightness={get_brightness()}% opacity={op_on}/{op_w}/{op_t} wlsunset={is_running('wlsunset')} dnd={is_dnd()}")
        raise SystemExit(0)
    raise SystemExit(run_panel("brightness", BrightnessPanel))
