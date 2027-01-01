#!/usr/bin/env python3
"""KDE-style Audio popup: Output, Microphone, Devices, and Per-App volume sliders."""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import GLib, Gtk, LayerPanel, make_section, run_bg, run_panel


def pct_from_vol(vol_dict):
    for v in (vol_dict or {}).values():
        p = v.get("value_percent", "0%").rstrip("%")
        if p.isdigit():
            return int(p)
    return 0


def pactl_json(kind):
    out = subprocess.check_output(["pactl", "--format=json", "list", kind], text=True)
    return json.loads(out)


def fetch_audio():
    info = json.loads(
        subprocess.check_output(["pactl", "--format=json", "info"], text=True)
    )
    def_sink = info.get("default_sink_name", "")
    def_src = info.get("default_source_name", "")
    sinks = [
        {
            "name": s["name"],
            "desc": s.get("description") or s["name"],
            "mute": bool(s.get("mute")),
            "vol": pct_from_vol(s.get("volume")),
            "default": s["name"] == def_sink,
        }
        for s in pactl_json("sinks")
    ]
    sources = [
        {
            "name": s["name"],
            "desc": s.get("description") or s["name"],
            "mute": bool(s.get("mute")),
            "vol": pct_from_vol(s.get("volume")),
            "default": s["name"] == def_src,
        }
        for s in pactl_json("sources")
        if ".monitor" not in s.get("name", "")
    ]
    apps = [
        {
            "index": str(a["index"]),
            "name": a.get("properties", {}).get("application.name") or a.get("properties", {}).get("media.name") or "App",
            "mute": bool(a.get("mute")),
            "vol": pct_from_vol(a.get("volume")),
        }
        for a in pactl_json("sink-inputs")
    ]
    return {"sinks": sinks, "sources": sources, "apps": apps}


class AudioPanel(LayerPanel):
    def __init__(self):
        super().__init__("audio", "󰕾  Audio", width=400, align="right")
        self._pending_timers = {}
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
        self.scroll.set_overlay_scrolling(True)
        self.scroll.set_min_content_height(240)
        self.scroll.set_max_content_height(460)
        self.scroll.set_propagate_natural_height(True)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.scroll.add(self.body)
        self.root.pack_start(self.scroll, True, True, 0)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        foot.set_margin_top(6)
        btn_full = Gtk.Button(label="Open full mixer (pavucontrol)")
        btn_full.connect("clicked", lambda _b: (subprocess.Popen(["pavucontrol"], start_new_session=True), self._close()))
        foot.pack_end(btn_full, False, False, 0)
        self.root.pack_start(foot, False, False, 0)

        # Load immediately so sliders appear on frame 1 (~65ms)
        try:
            self._render(fetch_audio())
        except Exception as exc:
            self._render(exc)

    def on_cleanup(self):
        for tid in list(self._pending_timers.values()):
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
        self._pending_timers.clear()

    def refresh(self):
        run_bg(fetch_audio, self._render)

    def _slider_row(self, icon_on, icon_off, label, vol, muted, on_vol, on_mute, active_card=False):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("row-card-active" if active_card else "row-card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mbtn = Gtk.Button(label=icon_off if muted else icon_on)
        mbtn.get_style_context().add_class("icon-btn")
        mbtn.set_tooltip_text("Mute")
        top.pack_start(mbtn, False, False, 0)

        name = Gtk.Label(label=label, xalign=0)
        name.set_ellipsize(3)
        top.pack_start(name, True, True, 0)

        val_lbl = Gtk.Label(label=f"{vol}%" if not muted else "mute")
        val_lbl.get_style_context().add_class("muted")
        val_lbl.set_width_chars(5)
        top.pack_end(val_lbl, False, False, 0)
        card.pack_start(top, False, False, 0)

        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_draw_value(False)
        scale.set_value(max(0, min(100, vol)))
        timer_key = f"{label}:{id(card)}"

        def apply_debounced(sc):
            v = int(sc.get_value())
            val_lbl.set_text(f"{v}%")
            old = self._pending_timers.pop(timer_key, None)
            if old is not None:
                GLib.source_remove(old)
            def fire(val=v):
                self._pending_timers.pop(timer_key, None)
                on_vol(val)
                return False
            self._pending_timers[timer_key] = GLib.timeout_add(30, fire)

        scale.connect("value-changed", apply_debounced)
        mbtn.connect("clicked", lambda _b: (self.suppress_focus_close(0.6), run_bg(lambda: (on_mute(), fetch_audio())[1], self._render)))
        card.pack_start(scale, False, False, 0)
        return card

    def _render(self, data):
        if self._closing:
            return False
        self.suppress_focus_close(0.6)
        self.on_cleanup()
        if isinstance(data, Exception):
            lbl = Gtk.Label(label=f"Audio error: {data}", xalign=0)
            lbl.get_style_context().add_class("urgent")
            self.body.pack_start(lbl, False, False, 4)
            self.body.show_all()
            return False

        for c in self.body.get_children():
            self.body.remove(c)

        # Output devices
        self.body.pack_start(make_section("Output"), False, False, 0)
        for s in data["sinks"]:
            row = self._slider_row(
                "󰕾", "󰝟", s["desc"], s["vol"], s["mute"],
                lambda v, n=s["name"]: subprocess.Popen(["pactl", "set-sink-volume", n, f"{v}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
                lambda n=s["name"]: subprocess.run(["pactl", "set-sink-mute", n, "toggle"], check=False),
                active_card=s["default"],
            )
            if not s["default"]:
                use_btn = Gtk.Button(label="Set default")
                use_btn.connect("clicked", lambda _b, n=s["name"]: (self.suppress_focus_close(0.6), run_bg(lambda: (subprocess.run(["pactl", "set-default-sink", n], check=False), fetch_audio())[1], self._render)))
                row.pack_start(use_btn, False, False, 0)
            self.body.pack_start(row, False, False, 0)

        # Input devices (Microphone)
        self.body.pack_start(make_section("Microphone"), False, False, 0)
        for s in data["sources"]:
            row = self._slider_row(
                "󰍬", "󰍭", s["desc"], s["vol"], s["mute"],
                lambda v, n=s["name"]: subprocess.Popen(["pactl", "set-source-volume", n, f"{v}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
                lambda n=s["name"]: subprocess.run(["pactl", "set-source-mute", n, "toggle"], check=False),
                active_card=s["default"],
            )
            if not s["default"]:
                use_btn = Gtk.Button(label="Set default")
                use_btn.connect("clicked", lambda _b, n=s["name"]: (self.suppress_focus_close(0.6), run_bg(lambda: (subprocess.run(["pactl", "set-default-source", n], check=False), fetch_audio())[1], self._render)))
                row.pack_start(use_btn, False, False, 0)
            self.body.pack_start(row, False, False, 0)

        # Per-application streams (KDE-style!)
        self.body.pack_start(make_section("Applications"), False, False, 0)
        if not data["apps"]:
            lbl = Gtk.Label(label="No apps playing audio right now.", xalign=0)
            lbl.get_style_context().add_class("muted")
            self.body.pack_start(lbl, False, False, 4)
        else:
            for a in data["apps"]:
                row = self._slider_row(
                    "󰝚", "󰝟", a["name"], a["vol"], a["mute"],
                    lambda v, idx=a["index"]: subprocess.Popen(["pactl", "set-sink-input-volume", idx, f"{v}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
                    lambda idx=a["index"]: subprocess.run(["pactl", "set-sink-input-mute", idx, "toggle"], check=False),
                )
                self.body.pack_start(row, False, False, 0)

        self.body.show_all()
        return False


if __name__ == "__main__":
    if "--check" in sys.argv:
        d = fetch_audio()
        print(f"OK: sinks={len(d['sinks'])} sources={len(d['sources'])} apps={len(d['apps'])}")
        raise SystemExit(0)
    raise SystemExit(run_panel("audio", AudioPanel))
