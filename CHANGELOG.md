# Changelog

## [1.0.0] - 2026-11-30

### Added
- Native GTK 4 + Libadwaita + Cairo two-pane studio UI for **Fantech YARI E (WG14E)** (`3151:5043`).
- Pure-Python Linux `hidraw` driver implementing the RongYuan RY6601 64-byte HID Feature Report protocol (`Bit7` checksum).
- Live onboard DPI stage editor (`50–12,000 DPI`), stage switcher, and per-stage LED color picker.
- Performance & PAW3311 sensor tuning: Polling Rate (`125–1000 Hz`), Lift-Off Distance (`1 mm / 2 mm`), Debounce (`0–20 ms`), Motion Sync, Angle Snapping, Ripple Control, and 2.4GHz / Bluetooth sleep timeouts.
- Bluetooth battery percentage reporting via UPower.
- Automated `install.sh` with `70-fantech-wg14e.rules` udev rule and desktop launcher.
