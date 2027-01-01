#!/usr/bin/env python3
"""Return a cached antialiased circular album-art PNG path for Waybar's image module.

Prints nothing when no media player is Playing/Paused so the Waybar pill collapses cleanly.
"""
import hashlib
import os
import subprocess
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageOps

ART_CACHE = os.path.expanduser("~/.cache/mango-media-art")
OUT_SIZE = 32  # rendered at size=16 in Waybar for crisp antialiased edges
MAX_BYTES = 5 * 1024 * 1024
BROWSERS = {
    "brave", "chromium", "chrome", "google-chrome", "firefox",
    "librewolf", "zen", "helium", "opera", "vivaldi", "edge",
}


def pick_art_url():
    try:
        raw = subprocess.check_output(
            ["playerctl", "-a", "metadata", "--format", "{{playerName}}\t{{status}}\t{{mpris:artUrl}}"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=1.5,
        )
    except Exception:
        return "", ""
    best_rank = 99
    best_status = ""
    best_url = ""
    for line in raw.replace("\r", "").splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        name, status, url = parts[0].strip().lower(), parts[1].strip(), parts[2].strip()
        if status == "Playing":
            rank = 0
        elif status == "Paused":
            rank = 2
        else:
            continue
        if name in BROWSERS:
            rank += 1
        if rank < best_rank:
            best_rank = rank
            best_status = status
            best_url = url
    return best_status, best_url


def make_circle(img):
    ss = OUT_SIZE * 4
    sq = ImageOps.fit(img.convert("RGBA"), (ss, ss), method=Image.Resampling.LANCZOS)
    mask = Image.new("L", (ss, ss), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((0, 0, ss - 1, ss - 1), fill=255)
    sq.putalpha(mask)
    return sq.resize((OUT_SIZE, OUT_SIZE), Image.Resampling.LANCZOS)


def cached_circle_path(url):
    if not url:
        return ""
    os.makedirs(ART_CACHE, exist_ok=True)
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    out_png = os.path.join(ART_CACHE, f"circle-{key}.png")
    if os.path.exists(out_png):
        return out_png

    # Reuse already-cached JPEG from media.py if present.
    jpg_hint = os.path.join(ART_CACHE, f"{key}.jpg")
    tmp_raw = f"{out_png}.{os.getpid()}.raw"
    tmp_png = f"{out_png}.{os.getpid()}.png"
    try:
        if os.path.exists(jpg_hint):
            with Image.open(jpg_hint) as im:
                make_circle(im).save(tmp_png, "PNG")
        else:
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme == "file":
                local = urllib.parse.unquote(parsed.path)
                if not os.path.isfile(local):
                    return ""
                with Image.open(local) as im:
                    make_circle(im).save(tmp_png, "PNG")
            elif parsed.scheme in ("http", "https"):
                req = urllib.request.Request(url, headers={"User-Agent": "mango-media/1.0"})
                with urllib.request.urlopen(req, timeout=2.5) as resp, open(tmp_raw, "wb") as f:
                    data = resp.read(MAX_BYTES + 1)
                    if len(data) > MAX_BYTES:
                        return ""
                    f.write(data)
                with Image.open(tmp_raw) as im:
                    make_circle(im).save(tmp_png, "PNG")
            else:
                return ""
        os.replace(tmp_png, out_png)
        return out_png
    except Exception:
        return ""
    finally:
        for p in (tmp_raw, tmp_png):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def main():
    status, url = pick_art_url()
    if not status or not url:
        return 0
    path = cached_circle_path(url)
    if path:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
