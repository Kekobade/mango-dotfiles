#!/usr/bin/env python3
"""Check WCAG contrast ratios for all theme .env files in ~/dotfiles-mango/themes."""
import glob
import os
import sys

def hex_to_rgb(h):
    h = h.strip().lstrip("#")
    return tuple(int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))

def rel_lum(rgb):
    def chan(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (chan(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast(c1, c2):
    l1, l2 = rel_lum(hex_to_rgb(c1)), rel_lum(hex_to_rgb(c2))
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)

def load_env(path):
    data = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip().strip('"')
    return data

def main():
    themes_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    files = sorted(glob.glob(os.path.join(themes_dir, "themes", "*.env")))
    if not files:
        print("No theme .env files found.", file=sys.stderr)
        return 1

    ok = True
    pairs = [("FG", "BG"), ("MUTED", "BG"), ("FG", "BG_ALT"), ("ACCENT", "BG"), ("ACCENT_FG", "ACCENT"), ("URGENT", "BG")]
    for path in files:
        t = load_env(path)
        name = t.get("NAME", os.path.basename(path))
        row_ok = True
        details = []
        for a, b in pairs:
            ratio = contrast(t[a], t[b])
            mark = "ok" if ratio >= 4.5 else "LOW"
            if ratio < 4.5:
                row_ok = False
                ok = False
            details.append(f"{a}/{b}={ratio:.2f}({mark})")
        status = "PASS" if row_ok else "FAIL"
        print(f"[{status}] {name:17s} " + "  ".join(details))
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
