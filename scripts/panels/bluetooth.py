#!/usr/bin/env python3
"""KDE-style Bluetooth popup panel (LayerShell + GTK3, fully theme-matched)."""
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import Gtk, LayerPanel, make_section, notify, run_bg, run_panel

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
LE_SUFFIX_RE = re.compile(r"[\s_-]+le$", re.I)
AUDIO_MARKERS = (
    "0000110b-",  # Audio Sink
    "00001108-",  # Headset
    "0000111e-",  # Handsfree
    "0000110d-",  # Advanced Audio Distribution
    "icon: audio-headset",
    "icon: audio-headphones",
    "icon: audio-card",
)
# Airoha/JBL BLE companion control UUID advertised by dual-mode headsets alongside classic audio.
BLE_COMPANION_UUIDS = ("5052494d-2dab-0341-6972-6f6861424c45",)


def _bt_out(*args):
    res = subprocess.run(["bluetoothctl", *args], capture_output=True, text=True)
    return ANSI_RE.sub("", res.stdout or ""), ANSI_RE.sub("", res.stderr or ""), res.returncode


def _parse_devices(text):
    items = []
    for line in text.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) >= 3 and parts[0] == "Device":
            items.append((parts[1], parts[2]))
    return items


def _short_bt_error(stdout, stderr):
    lines = [ln.strip() for ln in (stdout + "\n" + stderr).splitlines() if ln.strip()]
    for ln in reversed(lines):
        low = ln.lower()
        if any(tok in low for tok in ("failed", "not available", "timeout", "down", "error", "busy", "refused")):
            return re.sub(r"^\[[^\]]+\]\s*", "", ln)[:72]
    return re.sub(r"^\[[^\]]+\]\s*", "", lines[-1])[:72] if lines else "connection failed"


def bt_show_powered():
    out, _, _ = _bt_out("show")
    for line in out.splitlines():
        if "Powered:" in line:
            return line.split(":", 1)[1].strip() == "yes"
    return False


def fetch_bt():
    powered = bt_show_powered()
    raw = []
    if powered:
        seen = {}
        for cmd in (("devices", "Connected"), ("devices", "Paired"), ("devices",)):
            out, _, _ = _bt_out(*cmd)
            for mac, name in _parse_devices(out):
                if mac not in seen:
                    seen[mac] = name
        for mac, name in seen.items():
            info, _, _ = _bt_out("info", mac)
            info_l = info.lower()
            connected = "Connected: yes" in info
            paired = "Paired: yes" in info
            is_audio = any(tok in info_l for tok in AUDIO_MARKERS)
            m = re.search(r"Battery Percentage:.*\((\d+)\)", info)
            bat = f"{m.group(1)}%" if m else ""
            raw.append({
                "mac": mac,
                "name": name,
                "connected": connected,
                "paired": paired,
                "is_audio": is_audio,
                "is_le_name": bool(LE_SUFFIX_RE.search(name.strip())),
                "base_name": LE_SUFFIX_RE.sub("", name.strip()).lower(),
                "has_companion_uuid": any(u in info_l for u in BLE_COMPANION_UUIDS),
                "bat": bat,
            })

        audio_bases = {d["base_name"] for d in raw if d["is_audio"]}
        for d in raw:
            d["is_le_companion"] = (
                not d["is_audio"]
                and not d["connected"]
                and d["is_le_name"]
                and (d["base_name"] in audio_bases or d["has_companion_uuid"])
            )
        raw.sort(key=lambda d: (not d["connected"], not d["paired"], not d["is_audio"], d["name"].lower()))
    return {"powered": powered, "devs": raw}


class BluetoothPanel(LayerPanel):
    def __init__(self):
        super().__init__("bluetooth", "󰂯  Bluetooth", width=360, align="right")
        self._busy = False
        self._show_le = False
        self._last_data = None

        btn_scan = Gtk.Button(label="󰑐")
        btn_scan.get_style_context().add_class("icon-btn")
        btn_scan.set_tooltip_text("Scan for devices")
        btn_scan.connect("clicked", self.on_scan)
        self.add_header_widget(btn_scan)

        self.sw = Gtk.Switch()
        self.sw.set_valign(Gtk.Align.CENTER)
        self.sw.connect("notify::active", self.on_toggle)
        self.add_header_widget(self.sw)

        self.status_lbl = Gtk.Label(label="Loading Bluetooth...", xalign=0)
        self.status_lbl.set_ellipsize(3)
        self.status_lbl.get_style_context().add_class("muted")
        self.root.pack_start(self.status_lbl, False, False, 0)

        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
        self.scroll.set_overlay_scrolling(True)
        self.scroll.set_min_content_height(140)
        self.scroll.set_max_content_height(340)
        self.scroll.set_propagate_natural_height(True)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.scroll.add(self.box)
        self.root.pack_start(self.scroll, True, True, 0)

        self.le_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.le_lbl = Gtk.Label(label="", xalign=0)
        self.le_lbl.get_style_context().add_class("muted")
        self.le_footer.pack_start(self.le_lbl, True, True, 0)
        self.le_btn = Gtk.Button(label="Show LE")
        self.le_btn.connect("clicked", self.on_toggle_le)
        self.le_footer.pack_end(self.le_btn, False, False, 0)
        self.root.pack_start(self.le_footer, False, False, 0)

        # Open immediately on frame 1 while bluetoothctl queries run in background.
        self.le_footer.set_no_show_all(True)
        self.le_footer.hide()
        self.refresh()

    def _set_status(self, text, urgent=False):
        ctx = self.status_lbl.get_style_context()
        if urgent:
            ctx.remove_class("muted")
            ctx.add_class("urgent")
        else:
            ctx.remove_class("urgent")
            ctx.add_class("muted")
        self.status_lbl.set_text(text)

    def refresh(self):
        run_bg(fetch_bt, self._render)

    def on_toggle_le(self, _btn):
        self._show_le = not self._show_le
        if self._last_data is not None:
            self._render(self._last_data)

    def _render(self, data, err_msg=""):
        if self._closing:
            return False
        self.suppress_focus_close(0.6)
        if isinstance(data, Exception):
            self._set_status(f"Error: {data}", urgent=True)
            return False
        self._last_data = data
        self._busy = True
        self.sw.set_active(data["powered"])
        self._busy = False

        for c in self.box.get_children():
            self.box.remove(c)

        if not data["powered"]:
            self._set_status("Bluetooth is turned off.")
            self.le_footer.set_visible(False)
            self.le_footer.set_no_show_all(True)
            self.box.show_all()
            return False

        all_devs = data["devs"]
        hidden_le = [d for d in all_devs if d.get("is_le_companion")]
        devs = all_devs if self._show_le else [d for d in all_devs if not d.get("is_le_companion")]

        if err_msg:
            self._set_status(err_msg, urgent=True)
        else:
            self._set_status(f"{len(devs)} device{'s' if len(devs) != 1 else ''}")

        conn = [d for d in devs if d["connected"]]
        paired = [d for d in devs if not d["connected"] and d["paired"]]
        avail = [d for d in devs if not d["connected"] and not d["paired"]]

        for label, group in [("Connected", conn), ("Paired", paired), ("Available", avail)]:
            if not group:
                continue
            self.box.pack_start(make_section(label), False, False, 0)
            for d in group:
                card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                card.get_style_context().add_class("row-card-active" if d["connected"] else "row-card")
                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                title = f"󰋋  {d['name']}" if d["is_audio"] else d["name"]
                n_lbl = Gtk.Label(label=title, xalign=0)
                n_lbl.set_ellipsize(3)
                info.pack_start(n_lbl, False, False, 0)
                sub_parts = [d["mac"]]
                if d["bat"]:
                    sub_parts.append(f"bat {d['bat']}")
                elif d.get("is_le_companion"):
                    sub_parts.append("LE control only")
                s_lbl = Gtk.Label(label=" · ".join(sub_parts), xalign=0)
                s_lbl.get_style_context().add_class("muted")
                info.pack_start(s_lbl, False, False, 0)
                card.pack_start(info, True, True, 0)

                if d["connected"]:
                    btn = Gtk.Button(label="Disconnect")
                    btn.get_style_context().add_class("danger-btn")
                    btn.connect("clicked", lambda _b, dev=d: self.do_action("disconnect", dev))
                else:
                    btn = Gtk.Button(label="Connect" if d["paired"] else "Pair")
                    btn.connect("clicked", lambda _b, dev=d: self.do_action("connect", dev))
                card.pack_end(btn, False, False, 0)
                self.box.pack_start(card, False, False, 0)

        if hidden_le:
            self.le_footer.set_no_show_all(False)
            n = len(hidden_le)
            self.le_lbl.set_text(
                f"Showing {n} LE companion entr{'y' if n == 1 else 'ies'}"
                if self._show_le
                else f"{n} LE companion entr{'y' if n == 1 else 'ies'} hidden"
            )
            self.le_btn.set_label("Hide LE" if self._show_le else "Show LE")
            self.le_footer.show_all()
        else:
            self.le_footer.set_no_show_all(True)
            self.le_footer.hide()

        self.box.show_all()
        return False

    def on_toggle(self, sw, _pspec):
        if self._busy:
            return
        self.suppress_focus_close(0.8)
        want = sw.get_active()
        self._set_status("Turning Bluetooth ON..." if want else "Turning Bluetooth OFF...")
        def act():
            subprocess.run(["bluetoothctl", "power", "on" if want else "off"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return fetch_bt()
        run_bg(act, self._render)

    def on_scan(self, _btn):
        self.suppress_focus_close(0.8)
        self._set_status("Scanning for 8s...")
        def act():
            subprocess.run(["bluetoothctl", "--timeout", "8", "scan", "on"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return fetch_bt()
        run_bg(act, self._render)

    def do_action(self, mode, dev):
        self.suppress_focus_close(0.8)
        self._set_status(f"{'Connecting' if mode == 'connect' else 'Disconnecting'} {dev['name']}...")
        def act():
            if mode == "connect" and not dev["paired"]:
                _bt_out("pair", dev["mac"])
                _bt_out("trust", dev["mac"])
            out, err, rc = _bt_out(mode, dev["mac"])
            if mode == "connect" and rc != 0 and dev["paired"]:
                _bt_out("trust", dev["mac"])
                time.sleep(0.4)
                out, err, rc = _bt_out("connect", dev["mac"])
            err_msg = ""
            if rc == 0:
                if mode == "connect":
                    time.sleep(0.6)
                notify("Bluetooth", f"{'Connected' if mode == 'connect' else 'Disconnected'}: {dev['name']}")
            else:
                reason = _short_bt_error(out, err)
                err_msg = f"{dev['name']}: {reason}"
                notify("Bluetooth", err_msg)
            return (fetch_bt(), err_msg)
        def done(res):
            if isinstance(res, Exception):
                self._render(res)
                return False
            data, err_msg = res
            self._render(data, err_msg)
            return False
        run_bg(act, done)


if __name__ == "__main__":
    if "--check" in sys.argv:
        d = fetch_bt()
        shown = [x["name"] for x in d["devs"] if not x.get("is_le_companion")]
        hidden = [x["name"] for x in d["devs"] if x.get("is_le_companion")]
        print(f"OK: powered={d['powered']} shown={len(shown)} ({', '.join(shown)}) hidden_le={len(hidden)} ({', '.join(hidden)})")
        raise SystemExit(0)
    raise SystemExit(run_panel("bluetooth", BluetoothPanel))
