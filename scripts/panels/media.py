#!/usr/bin/env python3
"""Metrolist-style MPRIS media popup panel (LayerShell + GTK3, fully theme-matched).

Uses a single playerctl metadata query per poll with non-overlapping threads,
atomic album-art caching, and change-only widget updates to prevent stalls/flicker.
"""
import hashlib
import json
import os
import subprocess
import sys
import threading
import urllib.parse
import urllib.request

from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import GLib, Gtk, GtkLayerShell, LayerPanel, run_bg, run_panel

import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

ART_CACHE = os.path.expanduser("~/.cache/mango-media-art")
ART_SIZE = 92
MAX_ART_BYTES = 5 * 1024 * 1024
BROWSERS = {
    "brave", "chromium", "chrome", "google-chrome", "firefox",
    "librewolf", "zen", "helium", "opera", "vivaldi", "edge",
}
META_FMT = (
    "{{playerInstance}}\t{{playerName}}\t{{status}}\t{{xesam:title}}\t"
    "{{xesam:artist}}\t{{xesam:album}}\t{{mpris:length}}\t{{position}}\t"
    "{{volume}}\t{{mpris:artUrl}}"
)


def _pctl(player, *args, timeout=1.2):
    cmd = ["playerctl"]
    if player:
        cmd.extend(["-p", player])
    cmd.extend(args)
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return res.stdout.strip(), res.returncode == 0
    except Exception:
        return "", False


def _to_float(val, default=0.0):
    try:
        return float(val) if val else default
    except (ValueError, TypeError):
        return default


def _rank_player(name, status):
    if status == "Playing":
        rank = 0
    elif status == "Paused":
        rank = 2
    else:
        rank = 4
    if name.lower() in BROWSERS:
        rank += 1
    return rank


def fetch_media(pinned_player=None, include_modes=False, prev_modes=None):
    raw, ok = _pctl(None, "-a", "metadata", "--format", META_FMT)
    if not ok or not raw:
        return {"players": [], "player": "", "status": "Stopped"}

    entries = {}
    players = []
    for line in raw.replace("\r", "").splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        while len(parts) < 10:
            parts.append("")
        inst, name, status, title, artist, album, len_us, pos_us, vol_s, art_url = [
            p.strip() for p in parts[:10]
        ]
        if not inst or status not in ("Playing", "Paused", "Stopped"):
            continue
        if inst not in entries:
            players.append(inst)
        entries[inst] = {
            "inst": inst,
            "name": name or inst.split(".")[0],
            "status": status,
            "title": title or "Nothing playing",
            "artist": artist,
            "album": album,
            "length_s": max(0.0, _to_float(len_us) / 1_000_000.0),
            "pos_s": max(0.0, _to_float(pos_us) / 1_000_000.0),
            "has_vol": vol_s != "",
            "vol": max(0, min(100, int(round(_to_float(vol_s, 1.0) * 100)))),
            "art_url": art_url,
        }

    if not players:
        return {"players": [], "player": "", "status": "Stopped"}

    if pinned_player and pinned_player in entries:
        player = pinned_player
    else:
        player = min(players, key=lambda p: _rank_player(entries[p]["name"], entries[p]["status"]))

    info = entries[player]
    if include_modes or prev_modes is None or prev_modes.get("player") != player:
        shuf_raw, ok_shuf = _pctl(player, "shuffle", timeout=0.8)
        loop_raw, ok_loop = _pctl(player, "loop", timeout=0.8)
        has_shuffle = ok_shuf and shuf_raw in ("On", "Off")
        shuffle = shuf_raw == "On"
        has_loop = ok_loop and loop_raw in ("None", "Track", "Playlist")
        loop = loop_raw if ok_loop else "None"
    else:
        has_shuffle = prev_modes.get("has_shuffle", False)
        shuffle = prev_modes.get("shuffle", False)
        has_loop = prev_modes.get("has_loop", False)
        loop = prev_modes.get("loop", "None")

    return {
        "players": players,
        "player": player,
        "status": info["status"],
        "title": info["title"],
        "artist": info["artist"],
        "album": info["album"],
        "length_s": info["length_s"],
        "pos_s": info["pos_s"],
        "art_url": info["art_url"],
        "has_vol": info["has_vol"],
        "vol": info["vol"],
        "has_shuffle": has_shuffle,
        "shuffle": shuffle,
        "has_loop": has_loop,
        "loop": loop,
    }


def fmt_time(sec):
    sec = max(0, int(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def load_art_pixbuf(url):
    if not url:
        return None
    os.makedirs(ART_CACHE, exist_ok=True)
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    cached = os.path.join(ART_CACHE, f"{key}.jpg")
    if not os.path.exists(cached):
        parsed = urllib.parse.urlparse(url)
        tmp_raw = f"{cached}.{os.getpid()}.{threading.get_ident()}.raw"
        tmp_jpg = f"{cached}.{os.getpid()}.{threading.get_ident()}.jpg"
        try:
            if parsed.scheme == "file":
                local = urllib.parse.unquote(parsed.path)
                if not os.path.isfile(local):
                    return None
                with Image.open(local) as im:
                    ImageOps.fit(im.convert("RGB"), (ART_SIZE, ART_SIZE), method=Image.Resampling.LANCZOS).save(tmp_jpg, "JPEG", quality=88)
            elif parsed.scheme in ("http", "https"):
                req = urllib.request.Request(url, headers={"User-Agent": "mango-media/1.0"})
                with urllib.request.urlopen(req, timeout=2.5) as resp, open(tmp_raw, "wb") as f:
                    data = resp.read(MAX_ART_BYTES + 1)
                    if len(data) > MAX_ART_BYTES:
                        return None
                    f.write(data)
                with Image.open(tmp_raw) as im:
                    ImageOps.fit(im.convert("RGB"), (ART_SIZE, ART_SIZE), method=Image.Resampling.LANCZOS).save(tmp_jpg, "JPEG", quality=88)
            else:
                return None
            os.replace(tmp_jpg, cached)
        except Exception:
            return None
        finally:
            for p in (tmp_raw, tmp_jpg):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
    try:
        return GdkPixbuf.Pixbuf.new_from_file(cached)
    except Exception:
        return None


def find_player_tag(player):
    try:
        out = subprocess.check_output(["mmsg", "get", "all-clients"], text=True, timeout=1.5)
        data = json.loads(out)
        clients = data.get("clients", data if isinstance(data, list) else [])
        needle = player.lower().split(".")[0]
        for c in clients:
            appid = (c.get("appid") or "").lower()
            title = (c.get("title") or "").lower()
            if needle and (needle in appid or appid in needle or needle in title):
                tags = c.get("tags") or []
                if tags:
                    return int(tags[0])
    except Exception:
        pass
    return None


def find_media_margin_right(popup_w=364, fallback=229):
    """Find the live media+visualizer box bounds on Waybar so the popup tracks it dynamically.

    Handles bar shifts when battery/volume digits change, tray opens, or cava hides/appears.
    Reads a single 1px horizontal strip via grim (no disk write, ~50ms).
    """
    try:
        out = subprocess.check_output(
            ["mmsg", "get", "all-monitors"], text=True, stderr=subprocess.DEVNULL, timeout=0.6
        )
        mons = json.loads(out).get("all_monitors", [])
        mon_w = int(mons[0].get("width", 1920)) if mons else 1920
    except Exception:
        mon_w = 1920

    try:
        raw = subprocess.check_output(
            ["grim", "-g", f"0,2 {mon_w}x1", "-t", "ppm", "-"],
            stderr=subprocess.DEVNULL,
            timeout=0.8,
        )
        nl = 0
        idx = 0
        while nl < 3 and idx < len(raw):
            if raw[idx] == 10:
                nl += 1
            idx += 1
        px = raw[idx:]
        w = len(px) // 3
        if w < 640:
            return fallback

        def rgb(x):
            o = x * 3
            return (px[o], px[o + 1], px[o + 2])

        # Most common color in the right half of y=2 is always the empty bar background.
        counts = {}
        start_x = w // 2
        for x in range(start_x, w):
            c = rgb(x)
            counts[c] = counts.get(c, 0) + 1
        bg = max(counts, key=counts.get)

        runs = []
        in_run = False
        s = 0
        for x in range(start_x, w):
            c = rgb(x)
            diff = abs(c[0] - bg[0]) + abs(c[1] - bg[1]) + abs(c[2] - bg[2])
            if diff > 10 and not in_run:
                s = x
                in_run = True
            elif diff <= 10 and in_run:
                if x - s >= 60:
                    runs.append((s, x))
                in_run = False
        if in_run and w - s >= 60:
            runs.append((s, w))

        if not runs:
            return fallback
        left, right = runs[0][0], runs[-1][1]
        center = (left + right) / 2.0
        # Center the popup directly beneath the live media+cava boxes, clamped to screen bounds.
        margin_r = int(round(w - (center + popup_w / 2.0)))
        return max(8, min(w - popup_w - 8, margin_r))
    except Exception:
        return fallback


def launch_metrolist():
    """Launch Metrolist via desktop entry, falling back to any AppImage in ~/Applications."""
    import glob
    import shutil
    if shutil.which("gtk-launch"):
        try:
            subprocess.Popen(
                ["gtk-launch", "com.metrolist.desktop"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            pass
    for pat in ("~/Applications/*metrolist*.AppImage", "~/Applications/*Metrolist*.AppImage"):
        hits = sorted(glob.glob(os.path.expanduser(pat)))
        if hits:
            subprocess.Popen(
                [hits[0]],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
    return False


class MediaPanel(LayerPanel):
    def __init__(self):
        init_mr = find_media_margin_right(popup_w=342, fallback=18)
        super().__init__("media", "\U000f075a  Now Playing", width=316, align="right", margin_right=init_mr)
        self._last_margin_r = init_mr
        self._last_status = None
        self._realign_id = 0
        self._player = None
        self._user_pinned = False
        self._players = []
        self._state = {}
        self._art_url_loaded = None
        self._art_loading = None
        self._seeking = False
        self._busy_vol = False
        self._vol_timer = 0
        self._prev_vol = 100
        self._poll_id = 0
        self._polling = False
        self._poll_tick = 0
        self._last_len = -1.0
        self._player_btns = {}
        self._last_album = None
        self._last_title = None
        self._last_artist = None
        self._last_source = None

        self.btn_open = Gtk.Button(label="Open")
        self.btn_open.set_tooltip_text("Jump to player window")
        self.btn_open.connect("clicked", self.on_open_player)
        self.add_header_widget(self.btn_open)

        self.player_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.player_bar.set_no_show_all(True)
        self.root.pack_start(self.player_bar, False, False, 0)

        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.get_style_context().add_class("row-card")

        self.art_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.art_frame.set_size_request(ART_SIZE, ART_SIZE)
        self.art_frame.set_valign(Gtk.Align.CENTER)
        self.art_img = Gtk.Image()
        self.art_placeholder = Gtk.Label(label="\U000f075a")
        self.art_placeholder.set_size_request(ART_SIZE, ART_SIZE)
        self.art_placeholder.get_style_context().add_class("muted")
        self.art_frame.pack_start(self.art_placeholder, True, True, 0)
        self.art_frame.pack_start(self.art_img, True, True, 0)
        self.art_img.set_no_show_all(True)
        card.pack_start(self.art_frame, False, False, 0)

        meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        meta.set_valign(Gtk.Align.CENTER)
        self.title_lbl = Gtk.Label(label="Loading player...", xalign=0)
        self.title_lbl.set_line_wrap(True)
        self.title_lbl.set_lines(2)
        self.title_lbl.set_max_width_chars(28)
        self.title_lbl.set_ellipsize(3)
        self.title_lbl.get_style_context().add_class("panel-title")
        meta.pack_start(self.title_lbl, False, False, 0)

        self.artist_lbl = Gtk.Label(label="", xalign=0)
        self.artist_lbl.set_ellipsize(3)
        self.artist_lbl.get_style_context().add_class("muted")
        meta.pack_start(self.artist_lbl, False, False, 0)

        self.album_lbl = Gtk.Label(label="", xalign=0)
        self.album_lbl.set_ellipsize(3)
        self.album_lbl.get_style_context().add_class("muted")
        self.album_lbl.set_no_show_all(True)
        meta.pack_start(self.album_lbl, False, False, 0)

        self.source_lbl = Gtk.Label(label="", xalign=0)
        self.source_lbl.get_style_context().add_class("muted")
        meta.pack_start(self.source_lbl, False, False, 0)
        card.pack_start(meta, True, True, 0)
        self.root.pack_start(card, False, False, 2)

        prog_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.seek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.seek.set_draw_value(False)
        self.seek.connect("button-press-event", self._on_seek_press)
        self.seek.connect("button-release-event", self._on_seek_release)
        self.seek.connect("value-changed", self._on_seek_changed)
        prog_box.pack_start(self.seek, False, False, 0)

        time_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        time_row.set_margin_start(6)
        time_row.set_margin_end(6)
        self.pos_lbl = Gtk.Label(label="00:00", xalign=0)
        self.pos_lbl.get_style_context().add_class("muted")
        self.len_lbl = Gtk.Label(label="00:00", xalign=1)
        self.len_lbl.get_style_context().add_class("muted")
        time_row.pack_start(self.pos_lbl, True, True, 0)
        time_row.pack_end(self.len_lbl, True, True, 0)
        prog_box.pack_start(time_row, False, False, 0)
        self.root.pack_start(prog_box, False, False, 2)

        ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ctrl.set_halign(Gtk.Align.CENTER)
        ctrl.set_margin_top(4)
        ctrl.set_margin_bottom(4)

        self.btn_shuf = Gtk.Button(label="\U000f049d")
        self.btn_shuf.get_style_context().add_class("icon-btn")
        self.btn_shuf.set_tooltip_text("Shuffle")
        self.btn_shuf.connect("clicked", self.on_shuffle)
        ctrl.pack_start(self.btn_shuf, False, False, 0)

        self.btn_prev = Gtk.Button(label="\U000f04ae")
        self.btn_prev.get_style_context().add_class("icon-btn")
        self.btn_prev.set_tooltip_text("Previous")
        self.btn_prev.connect("clicked", lambda _b: self._cmd("previous"))
        ctrl.pack_start(self.btn_prev, False, False, 0)

        self.btn_play = Gtk.Button(label="\U000f040a")
        self.btn_play.get_style_context().add_class("accent-btn")
        self.btn_play.set_size_request(46, 30)
        self.btn_play.set_tooltip_text("Play / Pause")
        self.btn_play.connect("clicked", lambda _b: self._cmd("play-pause"))
        ctrl.pack_start(self.btn_play, False, False, 0)

        self.btn_next = Gtk.Button(label="\U000f04ad")
        self.btn_next.get_style_context().add_class("icon-btn")
        self.btn_next.set_tooltip_text("Next")
        self.btn_next.connect("clicked", lambda _b: self._cmd("next"))
        ctrl.pack_start(self.btn_next, False, False, 0)

        self.btn_loop = Gtk.Button(label="\U000f0456")
        self.btn_loop.get_style_context().add_class("icon-btn")
        self.btn_loop.set_tooltip_text("Loop")
        self.btn_loop.connect("clicked", self.on_loop)
        ctrl.pack_start(self.btn_loop, False, False, 0)
        self.root.pack_start(ctrl, False, False, 0)

        vol_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vol_card.get_style_context().add_class("row-card")
        self.btn_mute = Gtk.Button(label="\U000f057e")
        self.btn_mute.get_style_context().add_class("icon-btn")
        self.btn_mute.set_tooltip_text("Mute player")
        self.btn_mute.connect("clicked", self.on_mute)
        vol_card.pack_start(self.btn_mute, False, False, 0)

        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.vol_scale.set_draw_value(False)
        self.vol_scale.set_value(100)
        self.vol_scale.connect("value-changed", self.on_vol_changed)
        vol_card.pack_start(self.vol_scale, True, True, 0)

        self.vol_lbl = Gtk.Label(label="100%")
        self.vol_lbl.get_style_context().add_class("muted")
        self.vol_lbl.set_width_chars(4)
        vol_card.pack_end(self.vol_lbl, False, False, 0)
        self.vol_row = vol_card
        self.root.pack_start(vol_card, False, False, 0)

        try:
            self._apply_state(fetch_media(include_modes=True))
        except Exception as exc:
            self.title_lbl.set_text(f"Error: {exc}")

        self._schedule_poll()

    def _schedule_poll(self):
        if self._closing:
            return
        if self._poll_id:
            GLib.source_remove(self._poll_id)
        delay_ms = 1000 if self._state.get("status") == "Playing" else 2000
        self._poll_id = GLib.timeout_add(delay_ms, self._poll)

    def on_cleanup(self):
        if self._poll_id:
            GLib.source_remove(self._poll_id)
            self._poll_id = 0
        if self._vol_timer:
            GLib.source_remove(self._vol_timer)
            self._vol_timer = 0
        if self._realign_id:
            GLib.source_remove(self._realign_id)
            self._realign_id = 0

    def _schedule_realign(self, delay_ms=450):
        if self._closing:
            return
        if self._realign_id:
            GLib.source_remove(self._realign_id)
        self._realign_id = GLib.timeout_add(delay_ms, self._realign_now)

    def _realign_now(self):
        self._realign_id = 0
        if self._closing:
            return False
        popup_w = self.get_allocated_width() or 342
        mr = find_media_margin_right(popup_w=popup_w, fallback=self._last_margin_r)
        if abs(mr - self._last_margin_r) >= 2:
            self._last_margin_r = mr
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.RIGHT, mr)
        return False

    def _poll(self):
        self._poll_id = 0
        if self._closing:
            return False
        if not self._polling:
            self._polling = True
            self._poll_tick += 1
            include_modes = (self._poll_tick % 5 == 0)
            target = self._player if (self._user_pinned and self._player in self._players) else None
            prev = self._state

            def work():
                return fetch_media(pinned_player=target, include_modes=include_modes, prev_modes=prev)

            def done(res):
                self._polling = False
                if self._closing:
                    return False
                self._apply_state(res)
                self._schedule_poll()
                return False

            run_bg(work, done)
        else:
            self._schedule_poll()
        return False

    def _cmd(self, *args):
        if not self._player:
            return
        self.suppress_focus_close(0.5)
        player = self._player
        include_modes = args[0] in ("shuffle", "loop")
        prev = self._state

        def act():
            _pctl(player, *args)
            return fetch_media(pinned_player=player if self._user_pinned else None, include_modes=include_modes, prev_modes=prev)

        run_bg(act, self._apply_state)

    def _switch_player(self, _btn, name):
        self.suppress_focus_close(0.5)
        self._user_pinned = True
        self._player = name
        run_bg(lambda: fetch_media(pinned_player=name, include_modes=True), self._apply_state)

    def _rebuild_player_bar(self, players):
        self.suppress_focus_close(0.5)
        for c in self.player_bar.get_children():
            self.player_bar.remove(c)
        self._player_btns.clear()
        if len(players) > 1:
            self.player_bar.set_no_show_all(False)
            for name in players:
                b = Gtk.Button(label=name.split(".")[0][:14])
                if name == self._player:
                    b.get_style_context().add_class("accent-btn")
                b.connect("clicked", self._switch_player, name)
                self.player_bar.pack_start(b, False, False, 0)
                self._player_btns[name] = b
            self.player_bar.show_all()
        else:
            self.player_bar.set_no_show_all(True)
            self.player_bar.hide()

    def _load_art_async(self, url):
        if url == self._art_url_loaded or url == self._art_loading:
            return
        if not url:
            self._art_url_loaded = ""
            if self.art_img.get_visible():
                self.art_img.hide()
            if not self.art_placeholder.get_visible():
                self.art_placeholder.show()
            return
        self._art_loading = url

        def done(pb):
            self._art_loading = None
            if self._closing or self._state.get("art_url") != url:
                return False
            if isinstance(pb, Exception) or pb is None:
                self._art_url_loaded = ""
                if self.art_img.get_visible():
                    self.art_img.hide()
                if not self.art_placeholder.get_visible():
                    self.art_placeholder.show()
                return False
            self._art_url_loaded = url
            self.art_img.set_from_pixbuf(pb)
            self.art_placeholder.hide()
            self.art_img.set_no_show_all(False)
            self.art_img.show()
            return False

        run_bg(lambda: load_art_pixbuf(url), done)

    def _set_if_changed(self, lbl, cache_attr, text):
        if getattr(self, cache_attr) != text:
            setattr(self, cache_attr, text)
            lbl.set_text(text)

    def _apply_state(self, st):
        if self._closing or isinstance(st, Exception) or not isinstance(st, dict):
            return False
        self._state = st
        players = st.get("players", [])
        self._player = st.get("player") or None

        if players != self._players:
            self._players = players
            if self._user_pinned and self._player not in players:
                self._user_pinned = False
            self._rebuild_player_bar(players)
        elif self._player_btns:
            for name, btn in self._player_btns.items():
                ctx = btn.get_style_context()
                if name == self._player:
                    ctx.add_class("accent-btn")
                else:
                    ctx.remove_class("accent-btn")

        if not self._player:
            self._set_if_changed(self.title_lbl, "_last_title", "Nothing playing")
            self._set_if_changed(self.artist_lbl, "_last_artist", "Open Metrolist or start any player.")
            if self._last_album != "":
                self._last_album = ""
                self.album_lbl.hide()
            self._set_if_changed(self.source_lbl, "_last_source", "")
            self.btn_open.set_label("Open Metrolist")
            self.btn_open.set_tooltip_text("Launch Metrolist")
            self.btn_open.get_style_context().add_class("accent-btn")
            self.btn_open.set_sensitive(True)
            for b in (self.btn_shuf, self.btn_prev, self.btn_play, self.btn_next, self.btn_loop):
                b.set_sensitive(False)
            self.seek.set_sensitive(False)
            self.vol_row.set_sensitive(False)
            self._load_art_async("")
            return False

        self.btn_open.set_label("Open")
        self.btn_open.set_tooltip_text("Jump to player window")
        self.btn_open.get_style_context().remove_class("accent-btn")
        self.btn_open.set_sensitive(True)
        self._set_if_changed(self.title_lbl, "_last_title", st["title"])
        self._set_if_changed(self.artist_lbl, "_last_artist", st["artist"] or "Unknown artist")
        album = st["album"]
        if album != self._last_album:
            self._last_album = album
            if album:
                self.album_lbl.set_text(album)
                self.album_lbl.set_no_show_all(False)
                self.album_lbl.show()
            else:
                self.album_lbl.hide()
        self._set_if_changed(self.source_lbl, "_last_source", f"{self._player.split('.')[0]} · {st['status'].lower()}")
        self._load_art_async(st["art_url"])

        playing = st["status"] == "Playing"
        if self._last_status is not None and st["status"] != self._last_status:
            self._schedule_realign(500)
        self._last_status = st["status"]
        target_play = "\U000f03e4" if playing else "\U000f040a"
        if self.btn_play.get_label() != target_play:
            self.btn_play.set_label(target_play)
        self.btn_prev.set_sensitive(True)
        self.btn_next.set_sensitive(True)
        self.btn_play.set_sensitive(True)

        self.btn_shuf.set_sensitive(st["has_shuffle"])
        sctx = self.btn_shuf.get_style_context()
        if st["has_shuffle"] and st["shuffle"]:
            sctx.add_class("accent-btn")
        else:
            sctx.remove_class("accent-btn")

        self.btn_loop.set_sensitive(st["has_loop"])
        target_loop = "\U000f0458" if st["loop"] == "Track" else "\U000f0456"
        if self.btn_loop.get_label() != target_loop:
            self.btn_loop.set_label(target_loop)
        lctx = self.btn_loop.get_style_context()
        if st["has_loop"] and st["loop"] != "None":
            lctx.add_class("accent-btn")
        else:
            lctx.remove_class("accent-btn")

        length_s = st["length_s"]
        if length_s > 0:
            self.seek.set_sensitive(True)
            if not self._seeking:
                if abs(length_s - self._last_len) > 0.5:
                    self._last_len = length_s
                    self.seek.set_range(0, length_s)
                    self.len_lbl.set_text(fmt_time(length_s))
                self.seek.set_value(min(length_s, st["pos_s"]))
                self.pos_lbl.set_text(fmt_time(st["pos_s"]))
        else:
            self._last_len = -1.0
            self.seek.set_sensitive(False)
            self.pos_lbl.set_text(fmt_time(st["pos_s"]))
            self.len_lbl.set_text("--:--")

        self.vol_row.set_sensitive(st["has_vol"])
        if st["has_vol"] and not self._vol_timer:
            self._busy_vol = True
            if abs(self.vol_scale.get_value() - st["vol"]) >= 1:
                self.vol_scale.set_value(st["vol"])
            self.vol_lbl.set_text(f"{st['vol']}%")
            self.btn_mute.set_label("\U000f075f" if st["vol"] == 0 else "\U000f057e")
            self._busy_vol = False
        return False

    def _on_seek_press(self, _w, _ev):
        self._seeking = True
        return False

    def _on_seek_changed(self, sc):
        if self._seeking:
            self.pos_lbl.set_text(fmt_time(sc.get_value()))

    def _on_seek_release(self, sc, _ev):
        val = sc.get_value()
        self._seeking = False
        if self._player:
            self._cmd("position", f"{val:.1f}")
        return False

    def on_shuffle(self, _btn):
        if self._state.get("has_shuffle"):
            self._cmd("shuffle", "Off" if self._state.get("shuffle") else "On")

    def on_loop(self, _btn):
        if self._state.get("has_loop"):
            order = {"None": "Playlist", "Playlist": "Track", "Track": "None"}
            self._cmd("loop", order.get(self._state.get("loop", "None"), "None"))

    def on_vol_changed(self, sc):
        if self._busy_vol or not self._player or not self._state.get("has_vol"):
            return
        v = int(sc.get_value())
        self.vol_lbl.set_text(f"{v}%")
        self.btn_mute.set_label("\U000f075f" if v == 0 else "\U000f057e")
        if self._vol_timer:
            GLib.source_remove(self._vol_timer)
        player = self._player

        def fire(val=v):
            self._vol_timer = 0
            threading.Thread(target=lambda: _pctl(player, "volume", f"{val / 100.0:.2f}"), daemon=True).start()
            return False

        self._vol_timer = GLib.timeout_add(45, fire)

    def on_mute(self, _btn):
        if not self._player or not self._state.get("has_vol"):
            return
        cur = int(self.vol_scale.get_value())
        if cur > 0:
            self._prev_vol = cur
            self.vol_scale.set_value(0)
        else:
            self.vol_scale.set_value(self._prev_vol or 100)

    def on_open_player(self, _btn):
        if self._player:
            tag = find_player_tag(self._player)
            if tag is not None:
                subprocess.Popen(["mmsg", "dispatch", f"view,{tag}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            launch_metrolist()
        self._close()


if __name__ == "__main__":
    if "--check" in sys.argv:
        st = fetch_media(include_modes=True)
        print(f"OK: players={st['players']} active={st['player']} status={st['status']} vol={st.get('vol')} art={bool(st.get('art_url'))}")
        raise SystemExit(0)
    raise SystemExit(run_panel("media", MediaPanel))
