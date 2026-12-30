#!/usr/bin/env bash
# menu-wifi.sh — Reliable minimal fuzzel Wi-Fi menu using nmcli + fuzzel-open.sh.
# Handles spaces, colons, parentheses in SSIDs, saved connections, and error messages.
set -euo pipefail

FUZZEL="$HOME/dotfiles-mango/scripts/fuzzel-open.sh"

notify() {
  "$HOME/dotfiles-mango/scripts/notify.sh" "Wi-Fi" "$1"
}

if [ "${1:-}" = "--status" ]; then
  nmcli radio wifi
  nmcli -t -f IN-USE,SIGNAL,SECURITY,SSID device wifi list | head -n 10
  exit 0
fi

# Pass action mode via Python for exact SSID parsing (no sed/IFS bugs)
python3 - "$FUZZEL" <<'PY'
import os
import re
import subprocess
import sys
import time

fuzzel = sys.argv[1]

def notify(msg):
    subprocess.run([os.path.expanduser("~/dotfiles-mango/scripts/notify.sh"), "Wi-Fi", msg], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def unescape_nm(s):
    return re.sub(r'\\(.)', r'\1', s)

def split_nm_row(line, cols=4):
    # Split on unescaped colons only
    parts = re.split(r'(?<!\\):', line, maxsplit=cols - 1)
    while len(parts) < cols:
        parts.append("")
    return [unescape_nm(p) for p in parts]

def run_fuzzel(lines, prompt, extra=None):
    cmd = [fuzzel, "--dmenu", f"--prompt={prompt}"]
    if extra:
        cmd.extend(extra)
    res = subprocess.run(cmd, input="\n".join(lines), text=True, capture_output=True)
    return res.stdout.rstrip("\n") if res.returncode == 0 else ""

def get_saved_wifi():
    out = subprocess.check_output(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"], text=True, stderr=subprocess.DEVNULL)
    saved = set()
    for line in out.splitlines():
        name, ctype = split_nm_row(line, 2)
        if ctype == "802-11-wireless" and name:
            saved.add(name)
    return saved

def show_menu():
    radio = subprocess.check_output(["nmcli", "radio", "wifi"], text=True).strip()
    if radio != "enabled":
        choice = run_fuzzel(["Turn Wi-Fi ON"], "wifi > ", ["--lines=2", "--width=36"])
        if choice == "Turn Wi-Fi ON":
            subprocess.run(["nmcli", "radio", "wifi", "on"], check=False)
            notify("Turned on")
        return

    saved = get_saved_wifi()
    out = subprocess.check_output(
        ["nmcli", "-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list"],
        text=True,
        stderr=subprocess.DEVNULL,
    )
    nets = []
    seen = set()
    for line in out.splitlines():
        inuse, sig, sec, ssid = split_nm_row(line, 4)
        if not ssid or ssid in seen:
            continue
        seen.add(ssid)
        nets.append((inuse == "*", int(sig) if sig.isdigit() else 0, sec or "open", ssid))
    nets.sort(key=lambda x: (not x[0], -x[1], x[3].lower()))

    # Build lookup map label -> (kind, ssid, sec)
    labels = ["Turn Wi-Fi OFF", "Rescan networks"]
    lookup = {}
    for active, sig, sec, ssid in nets:
        tag = "connected" if active else ("saved" if ssid in saved else sec)
        mark = "*" if active else " "
        label = f"{mark} {ssid}  [{sig}% · {tag}]"
        labels.append(label)
        lookup[label] = (active, ssid, sec, ssid in saved)

    choice = run_fuzzel(labels, "wifi > ", [f"--lines={min(max(len(labels), 4), 14)}", "--width=54"])
    if not choice:
        return

    if choice == "Turn Wi-Fi OFF":
        subprocess.run(["nmcli", "radio", "wifi", "off"], check=False)
        notify("Turned off")
        return

    if choice == "Rescan networks":
        notify("Scanning...")
        subprocess.run(["nmcli", "device", "wifi", "rescan"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.8)
        show_menu()
        return

    info = lookup.get(choice)
    if not info:
        return
    active, ssid, sec, is_saved = info

    if active:
        res = subprocess.run(["nmcli", "connection", "down", ssid], capture_output=True, text=True)
        notify(f"Disconnected: {ssid}" if res.returncode == 0 else f"Failed: {res.stderr.strip() or res.stdout.strip()}")
        return

    if is_saved:
        res = subprocess.run(["nmcli", "connection", "up", ssid], capture_output=True, text=True)
        if res.returncode == 0:
            notify(f"Connected: {ssid}")
            return

    if sec == "open":
        res = subprocess.run(["nmcli", "device", "wifi", "connect", ssid], capture_output=True, text=True)
        notify(f"Connected: {ssid}" if res.returncode == 0 else f"Failed: {res.stderr.strip() or res.stdout.strip()}")
        return

    pw = run_fuzzel([], f"pass ({ssid}) > ", ["--password=*", "--lines=0", "--width=46"])
    if not pw:
        return
    res = subprocess.run(["nmcli", "device", "wifi", "connect", ssid, "password", pw], capture_output=True, text=True)
    if res.returncode == 0:
        notify(f"Connected: {ssid}")
    else:
        err = (res.stderr.strip() or res.stdout.strip() or "unknown error").splitlines()[0]
        notify(f"Failed ({ssid}): {err}")

show_menu()
PY
