#!/usr/bin/env python3
"""Print dwl-style layout symbol for the active MangoWM monitor."""
import json
import os
import subprocess
import sys

SYMBOLS = {
    "T": "[]=",
    "S": "|||",
    "M": "[M]",
    "G": "+++",
    "K": "[D]",
    "CT": "[T]",
    "RT": "=[]",
    "VS": "===",
    "VT": "TTT",
    "VG": "###",
    "VK": "[V]",
    "DW": "[\\]",
    "F": "###",
    "VF": "###",
}

def extract_symbol(line):
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None
    mons = data.get("monitors") or ([data] if "layout_symbol" in data else [])
    for m in mons:
        if m.get("active"):
            sym = m.get("layout_symbol", "")
            return SYMBOLS.get(sym, f"[{sym}]" if sym else "[]=")
    if mons:
        sym = mons[0].get("layout_symbol", "")
        return SYMBOLS.get(sym, f"[{sym}]" if sym else "[]=")
    return None

def main():
    if "--dry-run" in sys.argv:
        sample = '{"monitors":[{"name":"WL-1","active":true,"layout_symbol":"T"}]}'
        print(extract_symbol(sample))
        return 0

    sig = os.environ.get("MANGO_INSTANCE_SIGNATURE")
    if not sig:
        print("[]=", flush=True)
        return 0

    # Print initial symbol, then stream updates from mmsg watch
    try:
        init = subprocess.run(["mmsg", "get", "all-monitors"], capture_output=True, text=True, timeout=2)
        sym = extract_symbol(init.stdout) if init.returncode == 0 else None
        if sym:
            print(sym, flush=True)
        proc = subprocess.Popen(["mmsg", "watch", "all-monitors"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        assert proc.stdout is not None
        last = sym
        for line in proc.stdout:
            cur = extract_symbol(line)
            if cur and cur != last:
                print(cur, flush=True)
                last = cur
    except Exception:
        print("[]=", flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
