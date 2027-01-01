#!/usr/bin/env python3
"""KDE-style Networks popup panel (LayerShell + GTK3, fully theme-matched)."""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import Gtk, GLib, LayerPanel, make_section, notify, run_bg, run_panel


def unescape_nm(s):
    return re.sub(r"\\(.)", r"\1", s)


def split_nm(line, cols):
    parts = re.split(r"(?<!\\):", line, maxsplit=cols - 1)
    while len(parts) < cols:
        parts.append("")
    return [unescape_nm(p) for p in parts]


def wifi_icon(sig, sec):
    if sig >= 75:
        base = "󰤨"
    elif sig >= 50:
        base = "󰤥"
    elif sig >= 25:
        base = "󰤢"
    else:
        base = "󰤟"
    lock = " 󰌾" if sec and sec != "--" and sec.lower() != "open" else ""
    return base + lock


def _nm_rescan_flag():
    return ["--rescan", "no"]


def fetch_state(rescan=False):
    radio = subprocess.run(["nmcli", "radio", "wifi"], capture_output=True, text=True).stdout.strip()
    wifi_on = radio == "enabled"
    try:
        vals = subprocess.run(["nmcli", "-t", "-f", "WIFI,WWAN", "radio", "all"], capture_output=True, text=True).stdout.strip().split(":")
        airplane = all(v in ("disabled", "missing") for v in vals)
    except Exception:
        airplane = not wifi_on

    saved = set()
    con_out = subprocess.run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"], capture_output=True, text=True).stdout
    for line in con_out.splitlines():
        name, ctype = split_nm(line, 2)
        if ctype == "802-11-wireless" and name:
            saved.add(name)

    nets = []
    if wifi_on:
        cmd = ["nmcli", "-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list"]
        if not rescan:
            cmd.extend(_nm_rescan_flag())
        out = subprocess.run(cmd, capture_output=True, text=True).stdout
        seen = set()
        for line in out.splitlines():
            inuse, sig, sec, ssid = split_nm(line, 4)
            if not ssid or ssid in seen:
                continue
            seen.add(ssid)
            nets.append({
                "active": inuse == "*",
                "signal": int(sig) if sig.isdigit() else 0,
                "security": sec.strip() or "open",
                "ssid": ssid,
                "saved": ssid in saved,
            })
        nets.sort(key=lambda n: (not n["active"], -n["signal"], n["ssid"].lower()))
    return {"wifi_on": wifi_on, "airplane": airplane, "nets": nets}


class WifiPanel(LayerPanel):
    def __init__(self):
        super().__init__("wifi", "󰤨  Networks", width=386, align="right")
        self._busy_switch = False
        self._nets = []
        self._wifi_on = True

        btn_scan = Gtk.Button(label="󰑐")
        btn_scan.get_style_context().add_class("icon-btn")
        btn_scan.set_tooltip_text("Refresh")
        btn_scan.connect("clicked", self.on_rescan)
        self.add_header_widget(btn_scan)

        # KDE-style control strip: Wi-Fi switch | Airplane switch | Search
        ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ctrl.set_margin_bottom(6)

        self.sw_wifi = Gtk.Switch()
        self.sw_wifi.set_valign(Gtk.Align.CENTER)
        self.sw_wifi.connect("notify::active", self.on_toggle_wifi)
        ctrl.pack_start(self.sw_wifi, False, False, 0)
        lbl_w = Gtk.Label(label="󰤨")
        lbl_w.set_tooltip_text("Wi-Fi")
        ctrl.pack_start(lbl_w, False, False, 0)

        self.sw_air = Gtk.Switch()
        self.sw_air.set_valign(Gtk.Align.CENTER)
        self.sw_air.connect("notify::active", self.on_toggle_airplane)
        ctrl.pack_start(self.sw_air, False, False, 4)
        lbl_a = Gtk.Label(label="󰀝")
        lbl_a.set_tooltip_text("Airplane mode")
        ctrl.pack_start(lbl_a, False, False, 0)

        self.search = Gtk.Entry()
        self.search.set_placeholder_text("Search networks...")
        self.search.connect("changed", lambda _e: self.render_list())
        ctrl.pack_start(self.search, True, True, 0)
        self.root.pack_start(ctrl, False, False, 0)

        self.status_lbl = Gtk.Label(label="Loading networks...", xalign=0)
        self.status_lbl.get_style_context().add_class("muted")
        self.root.pack_start(self.status_lbl, False, False, 0)

        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
        self.scroll.set_overlay_scrolling(True)
        self.scroll.set_min_content_height(180)
        self.scroll.set_max_content_height(380)
        self.scroll.set_propagate_natural_height(True)
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.scroll.add(self.list_box)
        self.root.pack_start(self.scroll, True, True, 0)

        # Open immediately with cached nmcli snapshot (--rescan no) so first click never feels ignored.
        self.set_status("Loading networks...")
        self.refresh()

    def set_status(self, text, urgent=False):
        ctx = self.status_lbl.get_style_context()
        ctx.remove_class("urgent")
        ctx.remove_class("muted")
        ctx.add_class("urgent" if urgent else "muted")
        self.status_lbl.set_text(text)

    def refresh(self):
        run_bg(fetch_state, self._on_loaded)

    def _on_loaded(self, res):
        if self._closing:
            return False
        if isinstance(res, Exception):
            self.set_status(f"Error: {res}", urgent=True)
            return False
        self._busy_switch = True
        self._wifi_on = res["wifi_on"]
        self.sw_wifi.set_active(res["wifi_on"])
        self.sw_air.set_active(res["airplane"])
        self._busy_switch = False
        self._nets = res["nets"]
        if not res["wifi_on"]:
            self.set_status("Wi-Fi is turned off.")
        else:
            self.set_status(f"{len(self._nets)} network{'s' if len(self._nets) != 1 else ''} found")
            # Auto-refresh once when NM cache only holds the currently connected AP.
            if not getattr(self, "_auto_scanned", False) and len(self._nets) <= 1:
                self._auto_scanned = True
                self.set_status("Scanning nearby networks...")
                def bg_scan():
                    subprocess.run(["nmcli", "device", "wifi", "rescan"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    import time
                    time.sleep(1.4)
                    return fetch_state(rescan=True)
                run_bg(bg_scan, self._on_loaded)
        self.render_list()
        return False

    def render_list(self):
        self.suppress_focus_close(0.6)
        for child in self.list_box.get_children():
            self.list_box.remove(child)
        if not self._wifi_on:
            self.list_box.show_all()
            return

        q = self.search.get_text().strip().lower()
        filtered = [n for n in self._nets if not q or q in n["ssid"].lower()]
        conn = [n for n in filtered if n["active"]]
        avail = [n for n in filtered if not n["active"]]

        if conn:
            self.list_box.pack_start(make_section("Connected"), False, False, 0)
            for n in conn:
                self.list_box.pack_start(self._make_row(n), False, False, 0)

        if avail:
            self.list_box.pack_start(make_section("Available"), False, False, 0)
            for n in avail:
                self.list_box.pack_start(self._make_row(n), False, False, 0)
        elif not conn:
            lbl = Gtk.Label(label="No matching networks", xalign=0)
            lbl.get_style_context().add_class("muted")
            self.list_box.pack_start(lbl, False, False, 6)

        self.list_box.show_all()

    def _make_row(self, net):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.get_style_context().add_class("row-card-active" if net["active"] else "row-card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        icon = Gtk.Label(label=wifi_icon(net["signal"], net["security"]))
        icon.set_width_chars(4)
        top.pack_start(icon, False, False, 0)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        name_lbl = Gtk.Label(label=net["ssid"], xalign=0)
        name_lbl.set_ellipsize(3)  # END
        info.pack_start(name_lbl, False, False, 0)
        sub_txt = f"{net['signal']}% · {net['security']}" + (" · saved" if net["saved"] and not net["active"] else "")
        sub_lbl = Gtk.Label(label=sub_txt, xalign=0)
        sub_lbl.get_style_context().add_class("muted")
        info.pack_start(sub_lbl, False, False, 0)
        top.pack_start(info, True, True, 0)

        pw_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pw_box.set_no_show_all(True)
        pw_entry = Gtk.Entry()
        pw_entry.set_visibility(False)
        pw_entry.set_placeholder_text("Wi-Fi password...")
        pw_entry.connect("activate", lambda e, n=net: self.do_connect_pw(n, e.get_text()))

        if net["active"]:
            btn = Gtk.Button(label="Disconnect")
            btn.get_style_context().add_class("danger-btn")
            btn.connect("clicked", lambda _b, n=net: self.do_disconnect(n))
            top.pack_end(btn, False, False, 0)
        else:
            btn = Gtk.Button(label="Connect")
            btn.connect("clicked", lambda _b, n=net, pb=pw_box, pe=pw_entry: self.on_connect_clicked(n, pb, pe))
            top.pack_end(btn, False, False, 0)

        card.pack_start(top, False, False, 0)

        # Inline password box for unsaved secured networks
        eye = Gtk.Button(label="󰈈")
        eye.get_style_context().add_class("icon-btn")
        eye.connect("clicked", lambda _b, e=pw_entry: e.set_visibility(not e.get_visibility()))
        go = Gtk.Button(label="Join")
        go.get_style_context().add_class("accent-btn")
        go.connect("clicked", lambda _b, n=net, e=pw_entry: self.do_connect_pw(n, e.get_text()))
        pw_box.pack_start(pw_entry, True, True, 0)
        pw_box.pack_start(eye, False, False, 0)
        pw_box.pack_start(go, False, False, 0)
        card.pack_start(pw_box, False, False, 0)
        return card

    def on_toggle_wifi(self, sw, _pspec):
        if self._busy_switch:
            return
        self.suppress_focus_close(0.8)
        want = sw.get_active()
        self.set_status("Turning Wi-Fi ON..." if want else "Turning Wi-Fi OFF...")
        def act():
            subprocess.run(["nmcli", "radio", "wifi", "on" if want else "off"], check=False)
            return fetch_state()
        run_bg(act, self._on_loaded)

    def on_toggle_airplane(self, sw, _pspec):
        if self._busy_switch:
            return
        self.suppress_focus_close(0.8)
        want = sw.get_active()
        self.set_status("Enabling airplane mode..." if want else "Disabling airplane mode...")
        def act():
            subprocess.run(["nmcli", "radio", "all", "off" if want else "on"], check=False)
            return fetch_state()
        run_bg(act, self._on_loaded)

    def on_rescan(self, _btn):
        self.suppress_focus_close(0.8)
        self.set_status("Scanning nearby networks...")
        def act():
            subprocess.run(["nmcli", "device", "wifi", "rescan"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            import time
            time.sleep(1.5)
            return fetch_state(rescan=True)
        run_bg(act, self._on_loaded)

    def do_disconnect(self, net):
        self.suppress_focus_close(0.8)
        ssid = net["ssid"]
        self.set_status(f"Disconnecting {ssid}...")
        def act():
            subprocess.run(["nmcli", "connection", "down", ssid], capture_output=True, text=True)
            notify("Wi-Fi", f"Disconnected: {ssid}")
            return fetch_state()
        run_bg(act, self._on_loaded)

    def on_connect_clicked(self, net, pw_box, pw_entry):
        self.suppress_focus_close(0.8)
        if net["saved"] or net["security"] == "open":
            self.set_status(f"Connecting to {net['ssid']}...")
            def act():
                cmd = ["nmcli", "connection", "up", net["ssid"]] if net["saved"] else ["nmcli", "device", "wifi", "connect", net["ssid"]]
                res = subprocess.run(cmd, capture_output=True, text=True)
                return (res.returncode == 0, res.stderr.strip() or res.stdout.strip(), net, fetch_state())
            def done(out):
                if isinstance(out, Exception):
                    self.set_status(str(out), urgent=True)
                    return False
                ok, err, n, st = out
                self._on_loaded(st)
                if ok:
                    notify("Wi-Fi", f"Connected: {n['ssid']}")
                else:
                    self.set_status(f"Failed: {err.splitlines()[0] if err else 'Password needed'}", urgent=True)
                return False
            run_bg(act, done)
        else:
            vis = not pw_box.get_visible()
            pw_box.set_no_show_all(False)
            pw_box.set_visible(vis)
            if vis:
                pw_box.show_all()
                pw_entry.grab_focus()

    def do_connect_pw(self, net, pw):
        self.suppress_focus_close(0.8)
        if not pw:
            self.set_status("Enter a password first.", urgent=True)
            return
        self.set_status(f"Connecting to {net['ssid']}...")
        def act():
            res = subprocess.run(["nmcli", "device", "wifi", "connect", net["ssid"], "password", pw], capture_output=True, text=True)
            return (res.returncode == 0, res.stderr.strip() or res.stdout.strip(), fetch_state())
        def done(out):
            if isinstance(out, Exception):
                self.set_status(str(out), urgent=True)
                return False
            ok, err, st = out
            self._on_loaded(st)
            if ok:
                notify("Wi-Fi", f"Connected: {net['ssid']}")
            else:
                self.set_status(f"Failed: {err.splitlines()[0] if err else 'Check password'}", urgent=True)
            return False
        run_bg(act, done)


if __name__ == "__main__":
    if "--check" in sys.argv:
        st = fetch_state()
        print(f"OK: wifi_on={st['wifi_on']} airplane={st['airplane']} nets={len(st['nets'])}")
        raise SystemExit(0)
    raise SystemExit(run_panel("wifi", WifiPanel))
