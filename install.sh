#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Ensure udev rule grants user access to Fantech YARI E WG14E (Wired 5043, 2.4GHz 5045, Bluetooth 503C)
sudo tee /etc/udev/rules.d/70-fantech-wg14e.rules > /dev/null << 'EOF'
KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="3151", ATTRS{idProduct}=="5043", MODE="0660", TAG+="uaccess"
KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="3151", ATTRS{idProduct}=="5045", MODE="0660", TAG+="uaccess"
KERNEL=="hidraw*", SUBSYSTEM=="hidraw", SUBSYSTEMS=="hid", KERNELS=="0005:3151:503C.*", MODE="0660", TAG+="uaccess"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger --action=add --subsystem-match=hidraw

sudo tee /usr/local/bin/fantech-mouse-gui > /dev/null << EOF
#!/usr/bin/env bash
exec python3 "$REPO_DIR/fantech_mouse_control/app.py" "\$@"
EOF
sudo chmod +x /usr/local/bin/fantech-mouse-gui

sudo tee /usr/share/applications/fantech-mouse.desktop > /dev/null << 'EOF'
[Desktop Entry]
Name=Fantech Mouse Studio
Comment=Configure Fantech YARI E (WG14E) DPI, Polling Rate, and Sensor Settings
Exec=/usr/local/bin/fantech-mouse-gui
Icon=input-mouse
Terminal=false
Type=Application
Categories=Settings;HardwareSettings;Utility;
Keywords=mouse;fantech;wg14e;yari;dpi;polling;gaming;
StartupWMClass=id.my.waterflai.FantechMouseControl
EOF

sudo update-desktop-database /usr/share/applications
echo "Installed fantech-mouse-gui -> $REPO_DIR/fantech_mouse_control/app.py"
