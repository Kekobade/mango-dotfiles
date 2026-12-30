#!/usr/bin/env bash
# install-packages.sh — Safe helper to snapshot btrfs + install MangoWM & minimal tools
# from official Fedora 45 repos ONLY (0 third-party repos, 0 removals, no -y forcing flag).
#
# Never touches: /dev/nvme0n1p4, /etc/fstab, /boot, /boot/efi, personal files, or KDE packages.

set -euo pipefail

MOUNT_DIR="/mnt/btrfs-top"
MOUNTED=0

cleanup() {
  if [ "$MOUNTED" -eq 1 ]; then
    sudo umount "$MOUNT_DIR" 2>/dev/null || true
  fi
  if [ -d "$MOUNT_DIR" ]; then
    sudo rmdir "$MOUNT_DIR" 2>/dev/null || true
  fi
}
trap cleanup EXIT

echo "=== Step 1: Read-only btrfs safety snapshot (root and home) ==="
echo "Restore info (if ever needed later): boot a Fedora live USB, run"
echo "  sudo mount -o subvolid=5 /dev/nvme0n1p3 /mnt"
echo "  sudo mv /mnt/root /mnt/root-broken"
echo "  sudo btrfs subvolume snapshot /mnt/snapshots/phase3-pre-root /mnt/root"
echo "  sudo umount /mnt && reboot"
echo ""

sudo mkdir -p "$MOUNT_DIR"
sudo mount -o subvolid=5 /dev/nvme0n1p3 "$MOUNT_DIR"
MOUNTED=1
sudo mkdir -p "$MOUNT_DIR/snapshots"

if [ -e "$MOUNT_DIR/snapshots/phase3-pre-root" ]; then
  echo "Snapshot phase3-pre-root already exists; keeping it."
else
  sudo btrfs subvolume snapshot -r "$MOUNT_DIR/root" "$MOUNT_DIR/snapshots/phase3-pre-root"
fi

if [ -e "$MOUNT_DIR/snapshots/phase3-pre-home" ]; then
  echo "Snapshot phase3-pre-home already exists; keeping it."
else
  sudo btrfs subvolume snapshot -r "$MOUNT_DIR/home" "$MOUNT_DIR/snapshots/phase3-pre-home"
fi

echo "--- Current snapshots on /dev/nvme0n1p3 ---"
sudo btrfs subvolume list "$MOUNT_DIR" | grep 'snapshots/' || true

sudo umount "$MOUNT_DIR"
MOUNTED=0
sudo rmdir "$MOUNT_DIR"

echo ""
echo "=== Step 2: Install official Fedora 45 packages (no -y flag) ==="
echo "Expected: ~6 MiB download, ~14 MiB installed, remove 0 B, zero KDE packages removed."
echo "Please review the dnf summary carefully before pressing y."
echo ""

sudo dnf install \
  mango \
  mango-contrib \
  jetbrains-mono-fonts \
  foot \
  waybar \
  fuzzel \
  mako \
  swaylock \
  swaybg \
  grim \
  slurp \
  cliphist \
  brightnessctl \
  playerctl \
  wlsunset \
  xdg-desktop-portal-wlr

echo ""
echo "=== Step 3: Verify key packages ==="
rpm -q mango mango-contrib jetbrains-mono-fonts foot waybar plasma-workspace plasma-login-manager
echo ""
echo "Done! Return to the chat and reply: done"
