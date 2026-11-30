# Changelog

## [2.1.0] - 2026-11-30

### Added
- **Full Tri-Mode Support — Bluetooth 5.0 (`3151:503C`):** Added BLE HOGP HID transport (Report ID `0x06`, prefix `0x55`) so DPI, Buttons, Macros, Polling Rate, Debounce, Sensor Tuning, and Sleep Timeouts all work over Bluetooth 5.0 alongside 2.4GHz Dongle (`3151:5045`) and USB-C Wired (`3151:5043`).
- Live Bluetooth battery percentage via UPower + udev rule for `0005:3151:503C.*` in `install.sh`.

## [2.0.0] - 2026-11-30

### Added
- **Multi-Profile Switching (`0x02`):** Switch between 4 onboard mouse profiles directly from the header bar.
- **Add / Remove DPI Stages & Independent X/Y DPI (`0x10`):** Add or remove stages (`1–6` stages) and toggle independent X and Y axis DPI sliders.
- **Media Keys & Custom Keyboard Shortcuts:** Added Media controls (Play/Pause, Vol+/−, Mute, Next/Prev, Calculator) plus a **Custom Shortcut Recorder** dialog to bind any key or modifier combo (`Ctrl+Shift+T`, `Alt+Tab`, `F5`, etc.) to any mouse button.
- **Macro Studio Recorder (`0x03`):** Record multi-step keystroke sequences with millisecond timing, choose playback mode (Once/N×, Toggle, Hold), upload to onboard macro slots (`Macro #1–#8`), and bind to any mouse button.
- **Scroll Wheel Debounce (`0x05`) & Sensor Angle Rotation (`0x18`):** Added `0–20 ms` scroll debounce and `-30°` to `+30°` sensor rotation controls to the Performance tab.

## [1.2.0] - 2026-11-30

### Added
- **2.4GHz StrikeSpeed Dongle Support (`3151:5045`):** Full read/write support over the RongYuan 2.4GHz wireless dongle (`0xF6` channel select, `0xF7` status poll, `0xFC` buffered reply) alongside USB-C Wired mode (`3151:5043`).
- **Live 2.4GHz Battery Percentage:** Reads real-time mouse battery percentage (`0–100%`) directly from the 2.4GHz dongle (`0xF7` byte 2) and displays it in the studio footer.
- Updated `install.sh` udev rules to cover both `3151:5043` (Wired) and `3151:5045` (2.4GHz Dongle).

## [1.1.0] - 2026-11-30

### Added
- **Buttons Tab:** Onboard button remapping for all 6 physical WG14E buttons (Left, Right, Middle, Forward, Back, DPI Button) to mouse clicks, DPI controls, system shortcuts (Copy, Paste, Cut, Show Desktop, Print Screen), or Disabled — with a Left Click safety guard.
- **Hot-Plug Detection:** Event-driven Linux `inotify` (`Gio.FileMonitor` on `/dev`) automatically detects dongle/USB-C plug and unplug with 0% idle CPU.
- **Sticky Revert & Reset Defaults Footer:** Pinned bottom action bar in the inspector pane with live `● Modified` tracking and one-click hardware revert.

### Performance
- Replaced the 25fps software Cairo timer with an event-driven offscreen `ImageSurface` cache (**78× faster repaints**: `6.14 ms` → `0.078 ms`, **0% idle CPU**), eliminating scrolling lag.
- Updated stage rows and CSS in-place instead of rebuilding widgets on every state change, and serialized HID writes with a thread lock.

## [1.0.0] - 2026-11-30

### Added
- Native GTK 4 + Libadwaita + Cairo two-pane studio UI for **Fantech YARI E (WG14E)** (`3151:5043`).
- Pure-Python Linux `hidraw` driver implementing the RongYuan RY6601 64-byte HID Feature Report protocol (`Bit7` checksum).
- Live onboard DPI stage editor (`50–12,000 DPI`), stage switcher, and per-stage LED color picker.
- Performance & PAW3311 sensor tuning: Polling Rate (`125–1000 Hz`), Lift-Off Distance (`1 mm / 2 mm`), Debounce (`0–20 ms`), Motion Sync, Angle Snapping, Ripple Control, and 2.4GHz / Bluetooth sleep timeouts.
- Bluetooth battery percentage reporting via UPower.
- Automated `install.sh` with `70-fantech-wg14e.rules` udev rule and desktop launcher.
