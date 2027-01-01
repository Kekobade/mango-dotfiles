#!/usr/bin/env python3
"""Wallpaper changer for MangoWM with two modes:
  - fixed:     uses a calm preset theme mapped in wallpapers/themes.map
  - generated: derives a calm palette directly from the wallpaper (WCAG >= 4.5:1 guaranteed)

State is saved to ~/dotfiles-mango/.current-wallpaper so it survives logout.
Never touches KDE Plasma wallpaper or settings.
"""
import argparse
import colorsys
import json
import os
import subprocess
import sys
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THEMES_DIR = os.path.join(ROOT, "themes")
MAP_FILE = os.path.join(ROOT, "wallpapers", "themes.map")
STATE_FILE = os.path.join(ROOT, ".current-wallpaper")
LOCK_STATE_FILE = os.path.join(ROOT, ".lock-wallpaper")
GEN_THEME_NAME = "generated-wallpaper"
GEN_THEME_PATH = os.path.join(THEMES_DIR, f"{GEN_THEME_NAME}.env")

sys.path.insert(0, os.path.join(ROOT, "scripts"))
import theme as theme_mod  # noqa: E402

def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))

def rgb_to_hex(rgb):
    return "#" + "".join(f"{max(0, min(255, int(round(c * 255)))):02x}" for c in rgb)

def rel_lum(rgb):
    def chan(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (chan(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast(c1, c2):
    l1, l2 = rel_lum(c1), rel_lum(c2)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

def adjust_lightness_for_contrast(target_rgb, bg_rgb, min_ratio, prefer_lighter):
    h, l, s = colorsys.rgb_to_hls(*target_rgb)
    step = 0.015 if prefer_lighter else -0.015
    for _ in range(80):
        cand = colorsys.hls_to_rgb(h, max(0.0, min(1.0, l)), s)
        if contrast(cand, bg_rgb) >= min_ratio:
            return cand
        l += step
        if l <= 0.0 or l >= 1.0:
            break
    return (0.95, 0.95, 0.93) if prefer_lighter else (0.06, 0.06, 0.07)

def extract_palette(image_path):
    with Image.open(image_path) as im:
        try:
            im.draft("RGB", (400, 240))
        except Exception:
            pass
        im = im.convert("RGB")
        im.thumbnail((200, 120))
        quant = im.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
        palette = quant.getpalette()
        counts = sorted(quant.getcolors() or [], reverse=True)
        total = float(sum(cnt for cnt, _ in counts)) or 1.0
        weighted = []
        for cnt, idx in counts:
            r, g, b = palette[idx * 3: idx * 3 + 3]
            weighted.append((cnt / total, (r / 255.0, g / 255.0, b / 255.0)))

    if not weighted:
        weighted = [(1.0, (0.08, 0.08, 0.09))]

    dom = weighted[0][1]
    dh, dl, ds = colorsys.rgb_to_hls(*dom)
    mean_lum = sum(frac * rel_lum(c) for frac, c in weighted)
    is_dark = rel_lum(dom) < 0.50 and mean_lum < 0.56

    # Calm low-glare background anchored to dominant hue
    calm_s = min(ds, 0.14) if is_dark else min(ds, 0.10)
    bg_l = min(max(dl, 0.07), 0.13) if is_dark else min(max(dl, 0.94), 0.985)
    bg = colorsys.hls_to_rgb(dh, bg_l, calm_s)
    bg_alt = colorsys.hls_to_rgb(dh, max(0.04, bg_l - 0.04) if is_dark else max(0.88, bg_l - 0.05), calm_s)
    border = colorsys.hls_to_rgb(dh, 0.24 if is_dark else 0.80, calm_s)

    # Weight accent candidates by visible area and saturation so tiny color specks don't hijack the theme.
    chromatic = []
    for frac, c in weighted:
        ch, cl, cs = colorsys.rgb_to_hls(*c)
        if cs >= 0.08:
            mid_pref = max(0.25, 1.0 - abs(cl - 0.50) * 1.4)
            score = cs * (frac ** 0.45) * mid_pref
            chromatic.append((score, c, ch, cs))
    if chromatic:
        _, accent_src, ah, asat = max(chromatic, key=lambda x: x[0])
        acc_s = min(max(asat, 0.20), 0.48)
    else:
        ah, acc_s = dh, 0.08 if is_dark else 0.12

    accent = adjust_lightness_for_contrast(
        colorsys.hls_to_rgb(ah, 0.68 if is_dark else 0.38, acc_s),
        bg,
        4.8,
        prefer_lighter=is_dark,
    )
    fg = adjust_lightness_for_contrast(
        colorsys.hls_to_rgb(dh, 0.90 if is_dark else 0.10, min(calm_s, 0.08)),
        bg,
        10.0,
        prefer_lighter=is_dark,
    )
    muted = adjust_lightness_for_contrast(
        colorsys.hls_to_rgb(dh, 0.66 if is_dark else 0.36, min(calm_s, 0.08)),
        bg,
        5.0,
        prefer_lighter=is_dark,
    )
    accent_fg = adjust_lightness_for_contrast(
        bg if contrast(bg, accent) >= 4.5 else fg,
        accent,
        4.8,
        prefer_lighter=not is_dark,
    )
    urgent = adjust_lightness_for_contrast(
        (0.88, 0.45, 0.45) if is_dark else (0.65, 0.18, 0.18),
        bg,
        4.8,
        prefer_lighter=is_dark,
    )

    return {
        "BG": rgb_to_hex(bg),
        "BG_ALT": rgb_to_hex(bg_alt),
        "FG": rgb_to_hex(fg),
        "MUTED": rgb_to_hex(muted),
        "BORDER": rgb_to_hex(border),
        "BORDER_ACTIVE": rgb_to_hex(accent),
        "ACCENT": rgb_to_hex(accent),
        "ACCENT_FG": rgb_to_hex(accent_fg),
        "URGENT": rgb_to_hex(urgent),
    }

def load_map():
    mapping = {}
    if os.path.exists(MAP_FILE):
        with open(MAP_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                mapping[k.strip()] = v.strip()
    return mapping

def set_swaybg(image_path):
    """Smooth zero-flash swap: start new swaybg first, then stop old ones."""
    if not os.environ.get("WAYLAND_DISPLAY"):
        return False
    if subprocess.run(["which", "swaybg"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        return False
    old_pids = []
    try:
        out = subprocess.check_output(["pgrep", "-x", "swaybg"], text=True, stderr=subprocess.DEVNULL)
        old_pids = [int(x) for x in out.split() if x.isdigit()]
    except Exception:
        pass
    proc = subprocess.Popen(
        ["swaybg", "-i", image_path, "-m", "fill"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    if old_pids:
        import time
        time.sleep(0.25)
        for pid in old_pids:
            if pid != proc.pid:
                try:
                    os.kill(pid, 15)
                except ProcessLookupError:
                    pass
    return True


def apply_wallpaper(image_path, mode="fixed", reload_apps=False, apply_bg=True, target="home"):
    abs_path = os.path.abspath(os.path.expanduser(image_path))
    if not os.path.isfile(abs_path):
        raise FileNotFoundError(f"Wallpaper not found: {abs_path}")

    if target == "lock":
        with open(LOCK_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"wallpaper": abs_path}, f, indent=2)
        cur = open(os.path.join(ROOT, ".current-theme"), "r", encoding="utf-8").read().strip() if os.path.exists(os.path.join(ROOT, ".current-theme")) else "warm-stone"
        theme_mod.write_lock_configs(cur, theme_mod.load_theme(cur))
        print(f"Lock screen wallpaper: {abs_path}")
        return

    if mode == "generated":
        pal = extract_palette(abs_path)
        os.makedirs(THEMES_DIR, exist_ok=True)
        with open(GEN_THEME_PATH, "w", encoding="utf-8") as f:
            f.write(f"# Auto-generated from {os.path.basename(abs_path)}\n")
            f.write(f'NAME="{GEN_THEME_NAME}"\n')
            f.write(f'LABEL="Generated ({os.path.basename(abs_path)})"\n')
            for k, v in pal.items():
                f.write(f'{k}="{v}"\n')
        chosen_theme = GEN_THEME_NAME
    elif mode == "fixed":
        mapping = load_map()
        chosen_theme = mapping.get(os.path.basename(abs_path), "small-web")
    else:
        raise ValueError(f"Unsupported mode: {mode}")

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"wallpaper": abs_path, "mode": mode, "theme": chosen_theme}, f, indent=2)

    theme_mod.apply_theme(chosen_theme, reload_apps=reload_apps)

    bg_applied = set_swaybg(abs_path) if apply_bg else False
    print(f"Wallpaper: {abs_path} | target=home | mode={mode} | theme={chosen_theme} | swaybg={'started' if bg_applied else 'skipped'}")


def main():
    p = argparse.ArgumentParser(description="Calm MangoWM wallpaper changer (home & lock)")
    p.add_argument("action", choices=["set", "restore", "status", "reset-lock"], help="Action to run")
    p.add_argument("image", nargs="?", help="Path to wallpaper image (for 'set')")
    p.add_argument("--mode", choices=["fixed", "generated"], default="fixed")
    p.add_argument("--target", choices=["home", "lock"], default="home")
    p.add_argument("--reload", action="store_true")
    p.add_argument("--no-bg", action="store_true", help="Update theme/state only without launching swaybg")
    args = p.parse_args()

    if args.action == "reset-lock":
        if os.path.exists(LOCK_STATE_FILE):
            os.remove(LOCK_STATE_FILE)
        cur = open(os.path.join(ROOT, ".current-theme"), "r", encoding="utf-8").read().strip() if os.path.exists(os.path.join(ROOT, ".current-theme")) else "warm-stone"
        theme_mod.write_lock_configs(cur, theme_mod.load_theme(cur))
        print("Lock screen wallpaper reset to follow home screen.")
        return 0
    if args.action == "status":
        home_s = open(STATE_FILE, "r", encoding="utf-8").read().strip() if os.path.exists(STATE_FILE) else "{}"
        lock_s = open(LOCK_STATE_FILE, "r", encoding="utf-8").read().strip() if os.path.exists(LOCK_STATE_FILE) else '"same as home"'
        print(f"home: {home_s}\nlock: {lock_s}")
        return 0
    if args.action == "restore":
        if not os.path.exists(STATE_FILE):
            print("No saved wallpaper state to restore.")
            return 0
        state = json.load(open(STATE_FILE, "r", encoding="utf-8"))
        apply_wallpaper(state["wallpaper"], mode=state.get("mode", "fixed"), reload_apps=args.reload, apply_bg=not args.no_bg, target="home")
        return 0
    if not args.image:
        p.error("'set' requires an image path")
    apply_wallpaper(args.image, mode=args.mode, reload_apps=args.reload, apply_bg=not args.no_bg, target=args.target)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
