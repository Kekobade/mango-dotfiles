#!/usr/bin/env python3
"""Shared GtkLayerShell popover base for MangoWM KDE-style themed panels."""
import json
import os
import signal
import subprocess
import threading
import time

import cairo
import gi
gi.require_version("Gdk", "3.0")
gi.require_version("GLib", "2.0")
gi.require_version("GLibUnix", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, GLibUnix, Gtk, GtkLayerShell

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
THEME_STATE = os.path.join(ROOT, ".current-theme")
NOTIFY_SH = os.path.join(ROOT, "scripts", "notify.sh")
RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR", f"/tmp/mango-uid-{os.getuid()}")
PID_STATE = os.path.join(RUNTIME_DIR, "mango-panel.state")
BAR_HEIGHT = 24


def notify(title, body, icon="", timeout_ms=4000):
    args = [NOTIFY_SH, str(title), str(body)]
    if icon:
        args.extend([str(icon), str(timeout_ms)])
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def load_theme():
    defaults = {
        "BG": "#11100f",
        "BG_ALT": "#0a0908",
        "FG": "#e5e0d6",
        "MUTED": "#968f84",
        "BORDER": "#2f2d29",
        "BORDER_ACTIVE": "#e5e0d6",
        "ACCENT": "#e5e0d6",
        "ACCENT_FG": "#11100f",
        "URGENT": "#d87c70",
    }
    name = "warm-stone"
    if os.path.exists(THEME_STATE):
        name = open(THEME_STATE, "r", encoding="utf-8").read().strip() or name
    path = os.path.join(ROOT, "themes", f"{name}.env")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                defaults[k.strip()] = v.strip().strip('"')
    return defaults


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def acquire_toggle(panel_name):
    """Return True to open this panel, False if we toggled a live already-open copy off."""
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    if os.path.exists(PID_STATE):
        try:
            old_name, old_pid_s = open(PID_STATE, "r", encoding="utf-8").read().strip().split("|", 1)
            old_pid = int(old_pid_s)
            if old_pid != os.getpid():
                was_alive = False
                try:
                    os.kill(old_pid, signal.SIGTERM)
                    was_alive = True
                except ProcessLookupError:
                    was_alive = False
                if was_alive:
                    # If same panel was actually alive, toggle it off; stale PID falls through and opens.
                    if old_name == panel_name:
                        try:
                            os.remove(PID_STATE)
                        except FileNotFoundError:
                            pass
                        return False
                    # Switching panels: give the previous panel a moment to unmap cleanly.
                    for _ in range(10):
                        if not _pid_alive(old_pid):
                            break
                        time.sleep(0.02)
        except Exception:
            pass
    tmp = f"{PID_STATE}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"{panel_name}|{os.getpid()}\n")
    os.replace(tmp, PID_STATE)
    return True


def release_toggle():
    try:
        if os.path.exists(PID_STATE):
            _, pid_s = open(PID_STATE, "r", encoding="utf-8").read().strip().split("|", 1)
            if int(pid_s) == os.getpid():
                os.remove(PID_STATE)
    except Exception:
        pass


def build_css(t):
    return f"""
    * {{
        outline: none;
        box-shadow: none;
    }}
    window.mango-backdrop {{
        background-color: transparent;
        background-image: none;
        border: none;
        box-shadow: none;
    }}
    window.mango-panel {{
        background-color: {t['BG']};
        color: {t['FG']};
        border: 1px solid {t['BORDER_ACTIVE']};
        font-family: "JetBrains Mono", "FiraCode Nerd Font", monospace;
        font-size: 11px;
    }}
    .panel-root {{
        background-color: {t['BG']};
        padding: 12px 12px 14px 12px;
    }}
    .panel-header {{
        padding-bottom: 8px;
        border-bottom: 1px solid {t['BORDER']};
        margin-bottom: 10px;
    }}
    .panel-title {{
        font-size: 13px;
        font-weight: 600;
        color: {t['FG']};
    }}
    .section-label {{
        font-size: 10px;
        font-weight: 600;
        color: {t['MUTED']};
        margin-top: 8px;
        margin-bottom: 4px;
    }}
    .muted {{
        color: {t['MUTED']};
        font-size: 10px;
    }}
    .urgent {{
        color: {t['URGENT']};
        font-size: 10px;
    }}
    .badge {{
        color: {t['ACCENT_FG']};
        background-color: {t['ACCENT']};
        font-size: 9px;
        padding: 1px 5px;
    }}
    .row-card {{
        background-color: {t['BG_ALT']};
        border: 1px solid {t['BORDER']};
        padding: 7px 9px;
        margin-bottom: 4px;
    }}
    .row-card-active {{
        background-color: {t['BG_ALT']};
        border: 1px solid {t['ACCENT']};
        padding: 7px 9px;
        margin-bottom: 4px;
    }}
    button {{
        background: transparent;
        color: {t['FG']};
        border: 1px solid {t['BORDER']};
        border-radius: 0px;
        padding: 3px 9px;
        box-shadow: none;
        background-image: none;
        font-family: "JetBrains Mono", "FiraCode Nerd Font", monospace;
        font-size: 10px;
        min-height: 22px;
    }}
    button:hover {{
        border-color: {t['ACCENT']};
        color: {t['ACCENT']};
    }}
    button.accent-btn {{
        background-color: {t['ACCENT']};
        color: {t['ACCENT_FG']};
        border-color: {t['ACCENT']};
    }}
    button.accent-btn:hover {{
        opacity: 0.9;
        color: {t['ACCENT_FG']};
    }}
    button.icon-btn {{
        border: none;
        padding: 2px 6px;
        font-size: 13px;
        min-width: 24px;
    }}
    button.icon-btn:hover {{
        background-color: {t['BG_ALT']};
        color: {t['ACCENT']};
    }}
    button.danger-btn:hover {{
        border-color: {t['URGENT']};
        color: {t['URGENT']};
    }}
    entry {{
        background-color: {t['BG_ALT']};
        color: {t['FG']};
        border: 1px solid {t['BORDER']};
        border-radius: 0px;
        padding: 4px 8px;
        caret-color: {t['ACCENT']};
        box-shadow: none;
        min-height: 24px;
        font-size: 10px;
    }}
    entry:focus {{
        border-color: {t['ACCENT']};
    }}
    switch {{
        background-color: {t['BG_ALT']};
        border: 1px solid {t['BORDER']};
        border-radius: 0px;
        min-width: 38px;
        min-height: 18px;
    }}
    switch:checked {{
        background-color: {t['ACCENT']};
        border-color: {t['ACCENT']};
    }}
    scale {{
        padding: 4px 6px;
    }}
    scale trough {{
        background-color: {t['BORDER']};
        background-image: none;
        border: none;
        border-radius: 0px;
        min-height: 4px;
    }}
    scale highlight,
    scale trough highlight,
    scale contents trough highlight {{
        background-color: {t['ACCENT']};
        background-image: none;
        border: none;
        border-radius: 0px;
        min-height: 4px;
    }}
    scale slider {{
        background-color: {t['FG']};
        background-image: none;
        border: 1px solid {t['BG']};
        border-radius: 0px;
        min-width: 12px;
        min-height: 12px;
        margin: -4px 0;
        box-shadow: none;
    }}
    switch slider {{
        background-color: {t['FG']};
        background-image: none;
        border: none;
        border-radius: 0px;
        min-width: 14px;
        min-height: 14px;
        margin: 2px;
        box-shadow: none;
    }}
    switch:checked slider {{
        background-color: {t['ACCENT_FG']};
        background-image: none;
        border: none;
    }}
    calendar {{
        background-color: {t['BG_ALT']};
        color: {t['FG']};
        border: 1px solid {t['BORDER']};
        font-family: "JetBrains Mono", monospace;
        font-size: 11px;
        padding: 4px;
    }}
    calendar:selected {{
        background-color: {t['ACCENT']};
        color: {t['ACCENT_FG']};
    }}
    calendar.header {{
        background-color: {t['BG']};
        color: {t['FG']};
        border-bottom: 1px solid {t['BORDER']};
    }}
    calendar.highlight {{
        color: {t['ACCENT']};
    }}
    calendar:indeterminate {{
        color: {t['MUTED']};
    }}
    scrolledwindow, viewport, list, row {{
        background-color: transparent;
        border: none;
    }}
    scrollbar,
    scrollbar trough,
    scrollbar slider,
    scrollbar button {{
        opacity: 0;
        min-width: 0px;
        min-height: 0px;
        margin: 0px;
        padding: 0px;
        border: none;
        background: transparent;
    }}
    undershoot.top, undershoot.bottom, undershoot.left, undershoot.right,
    overshoot.top, overshoot.bottom, overshoot.left, overshoot.right {{
        background: none;
        border: none;
    }}
    separator {{
        background-color: {t['BORDER']};
        min-height: 1px;
        margin: 6px 0;
    }}
    """.encode("utf-8")


def run_bg(fn, on_done):
    def worker():
        try:
            res = fn()
        except Exception as exc:
            res = exc
        GLib.idle_add(on_done, res)
    threading.Thread(target=worker, daemon=True).start()


def make_section(text):
    lbl = Gtk.Label(label=text, xalign=0)
    lbl.get_style_context().add_class("section-label")
    return lbl


def _active_tags_key(data):
    if not isinstance(data, dict):
        return None
    out = []
    for mon in data.get("all_tags", []):
        active = tuple(sorted(t.get("index") for t in mon.get("tags", []) if t.get("is_active")))
        out.append((mon.get("monitor", ""), active))
    return tuple(out)


def _focused_client_id(data):
    if not isinstance(data, dict) or not data.get("is_focused"):
        return None
    return data.get("id")


class LayerPanel(Gtk.Window):
    def __init__(self, panel_name, title, width=370, align="right", margin_right=8):
        super().__init__(title=panel_name)
        self.theme = load_theme()
        self._closing = False
        self._ever_focused = False
        self._focus_loss_id = 0
        self._opened_at = time.monotonic()
        self._suppress_close_until = 0.0
        self._watchers = []
        self._init_client_id = None
        self._init_tags = None
        self._backdrop = None

        self.set_default_size(width, -1)
        self.set_resizable(False)
        self.get_style_context().add_class("mango-panel")

        provider = Gtk.CssProvider()
        provider.load_from_data(build_css(self.theme))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        # Transparent click-outside layer below the panel and below the top bar.
        self._backdrop = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self._backdrop.set_title(f"{panel_name}-backdrop")
        self._backdrop.set_app_paintable(True)
        visual = self._backdrop.get_screen().get_rgba_visual()
        if visual is not None:
            self._backdrop.set_visual(visual)
        self._backdrop.get_style_context().add_class("mango-backdrop")
        self._backdrop.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self._backdrop.connect("draw", self._draw_backdrop)
        self._backdrop.connect("button-press-event", self._on_backdrop_click)
        GtkLayerShell.init_for_window(self._backdrop)
        GtkLayerShell.set_namespace(self._backdrop, f"mango-backdrop-{panel_name}")
        GtkLayerShell.set_layer(self._backdrop, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_exclusive_zone(self._backdrop, -1)
        for edge in (
            GtkLayerShell.Edge.TOP,
            GtkLayerShell.Edge.BOTTOM,
            GtkLayerShell.Edge.LEFT,
            GtkLayerShell.Edge.RIGHT,
        ):
            GtkLayerShell.set_anchor(self._backdrop, edge, True)
        GtkLayerShell.set_margin(self._backdrop, GtkLayerShell.Edge.TOP, BAR_HEIGHT + 2)
        GtkLayerShell.set_keyboard_mode(self._backdrop, GtkLayerShell.KeyboardMode.NONE)

        # Native Wayland Layer-Shell popover anchored right under the 24px top bar
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, f"mango-panel-{panel_name}")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        if align == "right":
            GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.RIGHT, True)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.RIGHT, margin_right)
        elif align == "left":
            GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, 8)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, 2)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)

        self.connect("key-press-event", self._on_key)
        self.connect("focus-in-event", self._on_focus_in)
        self.connect("focus-out-event", self._on_focus_out)
        self.connect("destroy", self._on_destroy)

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.root.get_style_context().add_class("panel-root")
        self.root.set_size_request(width, -1)
        self.add(self.root)

        self.header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.header.get_style_context().add_class("panel-header")
        t_lbl = Gtk.Label(label=title, xalign=0)
        t_lbl.get_style_context().add_class("panel-title")
        self.header.pack_start(t_lbl, True, True, 0)

        btn_close = Gtk.Button(label="󰅖")
        btn_close.get_style_context().add_class("icon-btn")
        btn_close.set_tooltip_text("Close")
        btn_close.connect("clicked", lambda _b: self._close())
        self.header.pack_end(btn_close, False, False, 0)
        self.root.pack_start(self.header, False, False, 0)

    def add_header_widget(self, widget):
        self.header.pack_end(widget, False, False, 0)

    def on_cleanup(self):
        """Override in subclasses to cancel pending timers before exit."""

    def suppress_focus_close(self, seconds=0.6):
        self._suppress_close_until = max(self._suppress_close_until, time.monotonic() + seconds)
        if self._focus_loss_id:
            GLib.source_remove(self._focus_loss_id)
            self._focus_loss_id = 0

    def _in_focus_grace(self):
        now = time.monotonic()
        return (now - self._opened_at) < 0.45 or now < self._suppress_close_until

    def present_panel(self):
        self._opened_at = time.monotonic()
        if self._backdrop is not None:
            self._backdrop.show_all()
            disp = Gdk.Display.get_default()
            if disp is not None:
                disp.sync()
        self.show_all()
        self._start_watchers()

    def _draw_backdrop(self, _w, cr):
        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.restore()
        return True

    def _on_backdrop_click(self, _w, _event):
        self._close()
        return True

    def _on_focus_in(self, _w, _event):
        self._ever_focused = True
        if self._focus_loss_id:
            GLib.source_remove(self._focus_loss_id)
            self._focus_loss_id = 0
        return False

    def _on_focus_out(self, _w, _event):
        if not self._ever_focused or self._closing or self._in_focus_grace():
            return False
        if self._focus_loss_id:
            GLib.source_remove(self._focus_loss_id)
        self._focus_loss_id = GLib.timeout_add(240, self._check_focus_lost)
        return False

    def _check_focus_lost(self):
        self._focus_loss_id = 0
        if self._closing or not self._ever_focused or self._in_focus_grace():
            return False
        if not self.has_toplevel_focus():
            self._close()
        return False

    def _start_watchers(self):
        def spawn_watch(args, on_obj):
            try:
                proc = subprocess.Popen(
                    ["mmsg", "watch", *args],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
            except OSError:
                return
            self._watchers.append(proc)

            def reader():
                seen_first = False
                try:
                    for raw in proc.stdout:
                        if self._closing:
                            break
                        line = raw.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        on_obj(obj, not seen_first)
                        seen_first = True
                except Exception:
                    pass

            threading.Thread(target=reader, daemon=True).start()

        def on_focus_client(obj, is_first):
            cid = _focused_client_id(obj)
            if is_first:
                self._init_client_id = cid
                return
            if self._closing or cid is None:
                return
            # Under sloppy_focus, focus may briefly be None on map; adopt baseline instead of closing.
            if self._init_client_id is None or self._in_focus_grace():
                self._init_client_id = cid
                return
            if cid != self._init_client_id:
                GLib.idle_add(self._close)

        def on_tags(obj, is_first):
            key = _active_tags_key(obj)
            if is_first:
                self._init_tags = key
                return
            if key is not None and self._init_tags is not None and key != self._init_tags and not self._closing:
                GLib.idle_add(self._close)

        spawn_watch(["focusing-client"], on_focus_client)
        spawn_watch(["all-tags"], on_tags)

    def _stop_watchers(self):
        while self._watchers:
            proc = self._watchers.pop()
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

    def _close(self):
        if self._closing:
            return False
        self._closing = True
        self.on_cleanup()
        self._stop_watchers()
        if self._focus_loss_id:
            GLib.source_remove(self._focus_loss_id)
            self._focus_loss_id = 0
        if self._backdrop is not None:
            bd, self._backdrop = self._backdrop, None
            bd.destroy()
        self.destroy()
        return False

    def _on_key(self, _w, event):
        if Gdk.keyval_name(event.keyval) == "Escape":
            self._close()
            return True
        return False

    def _on_destroy(self, _w):
        self._closing = True
        self.on_cleanup()
        self._stop_watchers()
        if self._focus_loss_id:
            GLib.source_remove(self._focus_loss_id)
            self._focus_loss_id = 0
        if self._backdrop is not None:
            bd, self._backdrop = self._backdrop, None
            bd.destroy()
        release_toggle()
        Gtk.main_quit()


def run_panel(panel_name, factory):
    if not acquire_toggle(panel_name):
        return 0
    win = factory()
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: (win._close(), False)[1])
    win.present_panel()
    Gtk.main()
    return 0
