#!/usr/bin/env python3
"""KDE-style centered On-Screen Display (OSD) bar for volume, microphone, and brightness.

Single-instance, zero focus steal, click-through, live-updates via SIGUSR1, auto-hides after 1.5s.
Usage: osd.py <kind: vol|mic|bri> <percent: 0..100> [muted: 0|1]
"""
import fcntl
import json
import os
import signal
import sys
import time

RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
STATE_FILE = os.path.join(RUNTIME_DIR, "mango-osd.state")
PID_FILE = os.path.join(RUNTIME_DIR, "mango-osd.pid")
LOCK_FILE = os.path.join(RUNTIME_DIR, "mango-osd.lock")
HIDE_MS = 1500


def write_state(kind, pct, muted):
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    tmp = f"{STATE_FILE}.{os.getpid()}"
    data = {
        "kind": kind,
        "pct": max(0, min(100, int(pct))),
        "muted": bool(muted),
        "ts": time.monotonic_ns(),
    }
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, STATE_FILE)


def read_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"kind": "vol", "pct": 0, "muted": False}


def signal_existing():
    if not os.path.exists(PID_FILE):
        return False
    try:
        with open(PID_FILE, "r", encoding="utf-8") as f:
            pid = int(f.read().strip())
        if pid != os.getpid():
            os.kill(pid, signal.SIGUSR1)
            return True
    except (ProcessLookupError, ValueError, OSError):
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
    return False


def pick_icon(kind, pct, muted):
    if kind == "bri":
        return "\U000f00df"
    if kind == "mic":
        return "\U000f036d" if muted else "\U000f036c"
    if muted or pct <= 0:
        return "\U000f075f"
    if pct < 34:
        return "\U000f057f"
    if pct < 67:
        return "\U000f0580"
    return "\U000f057e"


def _remove_pid_if_self():
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, "r", encoding="utf-8") as f:
                if int(f.read().strip()) == os.getpid():
                    os.remove(PID_FILE)
    except Exception:
        pass


def _build_and_run():
    import cairo
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("GLib", "2.0")
    gi.require_version("GLibUnix", "2.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import Gdk, GLib, GLibUnix, Gtk, GtkLayerShell

    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "panels"))
    from base import load_theme

    class OSDWindow(Gtk.Window):
        def __init__(self):
            super().__init__(title="mango-osd")
            self.theme = load_theme()
            self._hide_id = 0
            self._state_ts = 0
            self.set_resizable(False)
            self.set_default_size(288, 54)
            self.get_style_context().add_class("mango-osd")

            t = self.theme
            css = f"""
            window.mango-osd, window.mango-osd:backdrop {{
                background-color: {t['BG']};
                background-image: none;
                color: {t['FG']};
                border: 1px solid {t['BORDER_ACTIVE']};
                font-family: "JetBrains Mono", "FiraCode Nerd Font", monospace;
            }}
            .osd-root {{
                padding: 12px 16px;
            }}
            .osd-icon, .osd-icon:backdrop {{
                font-size: 18px;
                color: {t['ACCENT']};
            }}
            .osd-icon-muted, .osd-icon-muted:backdrop {{
                font-size: 18px;
                color: {t['MUTED']};
            }}
            .osd-val, .osd-val:backdrop {{
                font-size: 11px;
                color: {t['FG']};
                min-width: 38px;
            }}
            progressbar, progressbar:backdrop {{
                background-color: transparent;
                border: none;
            }}
            progressbar trough, progressbar:backdrop trough {{
                background-color: {t['BORDER']};
                background-image: none;
                border: none;
                border-radius: 0px;
                box-shadow: none;
                min-height: 6px;
            }}
            progressbar progress, progressbar:backdrop progress {{
                background-color: {t['ACCENT']};
                background-image: none;
                border: none;
                border-radius: 0px;
                box-shadow: none;
                min-height: 6px;
            }}
            progressbar.muted progress, progressbar.muted:backdrop progress {{
                background-color: {t['MUTED']};
            }}
            """.encode("utf-8")
            provider = Gtk.CssProvider()
            provider.load_from_data(css)
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

            GtkLayerShell.init_for_window(self)
            GtkLayerShell.set_namespace(self, "mango-osd")
            GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.BOTTOM, True)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, 110)
            GtkLayerShell.set_exclusive_zone(self, -1)
            GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.get_style_context().add_class("osd-root")

            self.icon_lbl = Gtk.Label(label="\U000f057e")
            self.icon_lbl.set_size_request(24, -1)
            row.pack_start(self.icon_lbl, False, False, 0)

            self.bar = Gtk.ProgressBar()
            self.bar.set_valign(Gtk.Align.CENTER)
            self.bar.set_size_request(156, 6)
            row.pack_start(self.bar, True, True, 0)

            self.val_lbl = Gtk.Label(label="0%", xalign=1)
            self.val_lbl.get_style_context().add_class("osd-val")
            row.pack_end(self.val_lbl, False, False, 0)
            self.add(row)

            self.connect("realize", self._make_click_through)
            self.connect("destroy", self._on_destroy)
            self.apply_state()

        def _make_click_through(self, _w):
            win = self.get_window()
            if win is not None:
                win.input_shape_combine_region(cairo.Region(), 0, 0)

        def apply_state(self):
            st = read_state()
            self._state_ts = int(st.get("ts", 0))
            kind = st.get("kind", "vol")
            pct = int(st.get("pct", 0))
            muted = bool(st.get("muted", False))

            self.icon_lbl.set_text(pick_icon(kind, pct, muted))
            ictx = self.icon_lbl.get_style_context()
            pctx = self.bar.get_style_context()
            if muted:
                ictx.remove_class("osd-icon")
                ictx.add_class("osd-icon-muted")
                pctx.add_class("muted")
                self.bar.set_fraction(0.0 if kind == "mic" else max(0.0, min(1.0, pct / 100.0)))
                self.val_lbl.set_text("Mute")
            else:
                ictx.remove_class("osd-icon-muted")
                ictx.add_class("osd-icon")
                pctx.remove_class("muted")
                self.bar.set_fraction(max(0.0, min(1.0, pct / 100.0)))
                self.val_lbl.set_text(f"{pct}%")

            if self._hide_id:
                GLib.source_remove(self._hide_id)
            self._hide_id = GLib.timeout_add(HIDE_MS, self._hide_timeout)
            return True

        def _hide_timeout(self):
            self._hide_id = 0
            with open(LOCK_FILE, "a+", encoding="utf-8") as lf:
                fcntl.flock(lf, fcntl.LOCK_EX)
                st = read_state()
                if int(st.get("ts", 0)) > self._state_ts:
                    fcntl.flock(lf, fcntl.LOCK_UN)
                    self.apply_state()
                    return False
                _remove_pid_if_self()
                fcntl.flock(lf, fcntl.LOCK_UN)
            self.destroy()
            return False

        def _on_destroy(self, _w):
            if self._hide_id:
                GLib.source_remove(self._hide_id)
                self._hide_id = 0
            with open(LOCK_FILE, "a+", encoding="utf-8") as lf:
                fcntl.flock(lf, fcntl.LOCK_EX)
                _remove_pid_if_self()
                fcntl.flock(lf, fcntl.LOCK_UN)
            Gtk.main_quit()

    win = OSDWindow()
    GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, win.apply_state)
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: (win.destroy(), False)[1])
    # Re-read state once after installing SIGUSR1 handler in case an update arrived during __init__.
    win.apply_state()
    win.show_all()
    Gtk.main()


def main():
    if "--check" in sys.argv:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "panels"))
        from base import load_theme
        t = load_theme()
        print(f"OK: bg={t['BG']} accent={t['ACCENT']} icon={pick_icon('vol', 60, False)}")
        return 0
    if len(sys.argv) < 3:
        print("Usage: osd.py <vol|mic|bri> <0..100> [0|1]", file=sys.stderr)
        return 1

    kind = sys.argv[1]
    pct = max(0, min(100, int(round(float(sys.argv[2])))))
    muted = len(sys.argv) >= 4 and sys.argv[3] in ("1", "true", "yes")
    signal.signal(signal.SIGUSR1, signal.SIG_IGN)
    write_state(kind, pct, muted)

    with open(LOCK_FILE, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        if signal_existing():
            return 0
        tmp = f"{PID_FILE}.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()}\n")
        os.replace(tmp, PID_FILE)

    _build_and_run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
