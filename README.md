<div align="center">

# Fantech Mouse Studio

**A modern native GTK 4 + Libadwaita studio app for the Fantech YARI E (WG14E) gaming mouse on Linux.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![GTK 4 + Libadwaita](https://img.shields.io/badge/UI-GTK4%20%2B%20Libadwaita-4A86CF?logo=gnome&logoColor=white)](https://gnome.pages.gitlab.gnome.org/libadwaita/)
[![CI](https://github.com/fhrrrzy/fantech-mouse-control/actions/workflows/ci.yml/badge.svg)](https://github.com/fhrrrzy/fantech-mouse-control/actions/workflows/ci.yml)
[![Platform: Linux](https://img.shields.io/badge/Platform-Linux-FCC624?logo=linux&logoColor=black)](#requirements)

</div>

---

The **Fantech YARI E (WG14E)** wireless gaming mouse (`3151:5043`, PixArt PAW3311 sensor, RongYuan RY6601 controller) relies on a browser-based WebHID configurator (`qmk.top`) and is not yet supported by `libratbag` / `Piper`.

**Fantech Mouse Studio** talks directly to the mouse over Linux `/dev/hidraw*` Feature Reports (zero Electron overhead, zero external Python dependencies) and provides a fast, native GNOME/Ubuntu desktop studio UI.

## Screenshots

### DPI & Onboard Stages
![DPI & Stages Studio](docs/screenshots/studio-dpi.png)

### Onboard Button Remapping
![Buttons Remapping Studio](docs/screenshots/studio-buttons.png)

### Performance & PAW3311 Sensor Tuning
![Performance & Sensor Studio](docs/screenshots/studio-performance.png)

## Features

- **Two-Pane Native Studio Layout:** Left inspector paired with a live top-down **Cairo Virtual WG14E Mouse**, header **Multi-Profile Switcher (`Profile 1–4`)**, instant `− / + Stage` controls, live **2.4GHz Battery %**, and a pinned **Revert / Reset Defaults** footer.
- **Full Onboard DPI & LED Control:** Add or remove stages (`1–6` stages), adjust `50–12,000 DPI` (step `50`), enable **Independent X/Y DPI**, and customize each stage's hardware LED color directly in onboard memory.
- **Onboard Button Remapping, Custom Shortcuts & Macro Studio:** Remap all 6 physical buttons to mouse clicks, DPI controls, **Media Keys** (Play/Pause, Volume, Mute, Next/Prev), **Custom Keyboard Combos** (press any shortcut), or multi-step **Recorded Macros** (`Macro #1–#8`) with a Left Click safety guard.
- **Performance & PAW3311 Sensor Tuning:**
  - Polling Rate: `125 / 250 / 500 / 1000 Hz`
  - Lift-Off Distance (LOD): `1 mm / 2 mm`
  - Click Debounce (`0–20 ms`), **Scroll Wheel Debounce** (`0–20 ms`), and **Sensor Angle Rotation** (`-30°..+30°`)
  - Sensor Toggles: **Motion Sync**, **Angle Snapping**, **Ripple Control**
  - Wireless Power Saving: Independent `2.4GHz` and `Bluetooth` sleep timeouts
- **Zero-Lag Native Rendering & Hot-Plug:** Built with GTK 4, Libadwaita, and Cairo — event-driven offscreen surface caching (`0.078 ms/repaint`, `0%` idle CPU) and automatic `inotify` USB/dongle hot-plug detection.

## Hardware Compatibility

Targets the RongYuan RY6601 HID Feature Report protocol (`3151:5043`, Usage Page `0xFFFF`, Usage `0x02`):

| Mouse Model | Connection & ID | Live Battery | DPI & LED | Polling / Debounce / LOD | Buttons, Macros & Sensor |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Fantech YARI E (`WG14E`)** | **2.4GHz Dongle** (`3151:5045`) | Yes (`0–100%`) | Yes | Yes | Yes |
| **Fantech YARI E (`WG14E`)** | **Bluetooth 5.0** (`3151:503C`) | Yes (`UPower`) | Yes | Yes | Yes |
| **Fantech YARI E (`WG14E`)** | **USB-C Wired** (`3151:5043`) | LED / Wired | Yes | Yes | Yes |

> Have another Fantech or RongYuan (`3151:*`) mouse? Open a [Hardware Support issue](.github/ISSUE_TEMPLATE/hardware_support.md) with your `lsusb` and `hidraw` report descriptor!

## Requirements

- **Linux** (Ubuntu 22.04+ / Fedora / Arch with GTK 4 & Libadwaita)
- **Python 3.10+** with PyGObject (`python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `python3-cairo`)

On Ubuntu / Debian:
```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cairo
```

## Installation

```bash
git clone https://github.com/fhrrrzy/fantech-mouse-control.git
cd fantech-mouse-control
./install.sh
```

`install.sh` will:
1. Install `/etc/udev/rules.d/70-fantech-wg14e.rules` (so your user can talk to `/dev/hidraw*` without `sudo`).
2. Install the CLI launcher at `/usr/local/bin/fantech-mouse-gui`.
3. Install the desktop entry **Fantech Mouse Studio** into Ubuntu Activities.

Run it from your app launcher or via terminal:
```bash
fantech-mouse-gui
```

## Development & Tests

```bash
python3 -m unittest discover -s tests -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on adding new devices, protocol opcodes, or UI improvements.

## License

MIT — see [LICENSE](LICENSE).
