# Contributing to Fantech Mouse Studio

Thank you for your interest in contributing! Pull requests, bug reports, and hardware support reports for additional Fantech / RongYuan mice are very welcome.

## Development Setup

1. Fork and clone the repository:
   ```bash
   git clone https://github.com/fhrrrzy/fantech-mouse-control.git
   cd fantech-mouse-control
   ```
2. Ensure GTK 4, Libadwaita, and PyGObject are installed (on Ubuntu/Debian):
   ```bash
   sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cairo
   ```
3. Install the udev rule so you can access `/dev/hidraw*` without root:
   ```bash
   ./install.sh
   ```
4. Run the app directly from source:
   ```bash
   python3 fantech_mouse_control/app.py
   ```

## Running Tests

Always run the compile check and unit tests before opening a PR:

```bash
python3 -m py_compile fantech_mouse_control/controller.py fantech_mouse_control/widgets.py fantech_mouse_control/app.py
python3 -m unittest discover -s tests -v
```

## Architecture Overview

- `fantech_mouse_control/controller.py` — Pure-Python Linux `hidraw` HID Feature Report driver (`ioctl` `HIDIOCSFEATURE` / `HIDIOCGFEATURE`), packet encoders/decoders, `Bit7` checksum, and UPower Bluetooth battery reader. Keep this module UI-free so it stays easily unit-testable.
- `fantech_mouse_control/widgets.py` — Custom Cairo widgets (`VirtualMouseWidget`). Cache static surfaces and pause timers on `unmap` to keep idle CPU usage at 0%.
- `fantech_mouse_control/app.py` — GTK 4 + Libadwaita window and studio layout. All HID I/O must run on background threads (`_run_async`) and update UI via `GLib.idle_add`.

## Adding Support for Another Mouse

If you have another Fantech or RongYuan (`3151:*`) mouse, please include:
1. `lsusb` output showing `VID:PID`
2. Output of `cat /sys/class/hidraw/hidraw*/device/uevent` for the mouse interfaces
3. The hex dump of `0x8F` (Device ID & FW version), `0x9F` (All params), and `0x90` (DPI table)

## Code of Conduct

Please follow our [Code of Conduct](CODE_OF_CONDUCT.md) in all interactions.
