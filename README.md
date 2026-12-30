# mango-dotfiles

Minimal **MangoWM** dotfiles for Fedora (keeps KDE Plasma intact).

![desktop](screenshots/desktop.png)

![wallpaper picker](screenshots/wallpaper-picker.png)

![capture overlay](screenshots/capture-overlay.png)

| Settings | Display & Focus | Calendar |
|---|---|---|
| ![settings](screenshots/settings-panel.png) | ![display](screenshots/display-panel.png) | ![calendar](screenshots/calendar-panel.png) |

## Install (Fedora 45)

```bash
sudo dnf install mango mango-contrib jetbrains-mono-fonts foot waybar fuzzel mako \
  swaylock gtklock swayidle swaybg grim slurp swappy wf-recorder ffmpeg wl-clipboard \
  cliphist brightnessctl playerctl wlsunset xdg-desktop-portal-wlr rofi btop pavucontrol \
  qt6ct python3-gobject python3-cairo python3-pillow gtk3 gtk-layer-shell
```

```bash
git clone https://github.com/kekobade/mango-dotfiles.git ~/dotfiles-mango
cd ~/dotfiles-mango
./apply-configs.sh
```

Drop wallpapers into `~/Pictures/Wallpapers/`, choose **Mango** at login, and press `Super+Shift+P`.

## Key Shortcuts

| Shortcut | Action |
|---|---|
| `Super+Space` / `Alt+Space` / `Alt+F1` | App launcher |
| `Super+Enter` / `Alt+T` | Terminal (`foot`) |
| `Super+Q` / `Alt+Q` / `Alt+F4` | Close window |
| `Super+1..9` / `Super+Ctrl+Arrows` | Switch desktop |
| `Super+N` | Cycle layout |
| `Super+Shift+W` | Writing mode |
| `Super+L` | Lock screen |
| `Super+V` | Clipboard history |
| `Print` / `Super+Shift+S` | Screenshot & record overlay |
| `Super+Alt+R` | Toggle recording |
| `Super+Shift+P` | Home wallpaper picker |
| `Super+,` / `Super+Shift+T` | Settings |
| `Super+Alt+A / B / W / L` | Audio / Bluetooth / Wi-Fi / Display |
| `Super+/` | Keybinding sheet |
| `Super+Shift+R` / `Super+Shift+E` | Reload / Exit |

## MangoCapture

https://github.com/Kekobade/mangocapture

## Uninstall

```bash
cd ~/dotfiles-mango
./uninstall.sh
```

## License

MIT — see [LICENSE](LICENSE).
