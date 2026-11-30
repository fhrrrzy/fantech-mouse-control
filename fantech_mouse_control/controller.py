"""Native Linux hidraw controller for Fantech YARI E (WG14E, USB 3151:5043).

Implements the RongYuan RY6601 HID Feature Report protocol (64-byte packets on
vendor-defined interface 2, usage page 0xFFFF, usage 0x02) with Bit7 checksums.
"""

from __future__ import annotations

import fcntl
import os
import select
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

VENDOR_ID = 0x3151
PRODUCT_ID_WIRED = 0x5043
PRODUCT_ID_DONGLE = 0x5045
PRODUCT_ID_BT = 0x503C
PRODUCT_ID = PRODUCT_ID_WIRED  # Backwards compatibility alias

VENDOR_HEX = "00003151"
PRODUCT_HEX_WIRED = "00005043"
PRODUCT_HEX_DONGLE = "00005045"
PRODUCT_HEX_BT = "0000503C"
SUPPORTED_PRODUCT_HEX = {
    PRODUCT_HEX_WIRED: "wired",
    PRODUCT_HEX_DONGLE: "2.4g",
    PRODUCT_HEX_BT: "bt",
}

# Bluetooth 5.0 (BLE HOGP) transport framing (Report ID 0x06, prefix 0x55)
BT_REPORT_ID = 0x06
BT_PREFIX_DATA = 0x55

# 2.4GHz Dongle raw transport opcodes
DONGLE_CMD_SELECT_DEV = 0xF6  # [0xF6, 0x05] = mouse, [0xF6, 0x0A] = keyboard
DONGLE_CMD_GET_STATUS = 0xF7  # [0xF7] -> [canRead, kbBat, mouseBat, kbOff, mouseOff, canSend]
DONGLE_CMD_NOTICE_READ = 0xFC  # [0xFC] -> arm next getFeature to return buffered reply
DONGLE_DEV_MOUSE = 0x05

REPORT_LEN = 64
MAX_DPI_STAGES = 6
MIN_DPI = 50
MAX_DPI = 12000
DPI_STEP = 50

POLLING_RATES = [125, 250, 500, 1000]
RATE_TO_CODE = {1000: 1, 500: 2, 250: 4, 125: 8}
CODE_TO_RATE = {1: 1000, 2: 500, 4: 250, 8: 125}

SLEEP_PRESETS_SEC = [60, 180, 300, 600, 900, 1800]

STAGE_COLOR_PALETTE = [
    ("#FF2A2A", "Red"),
    ("#00E676", "Green"),
    ("#2979FF", "Blue"),
    ("#FFD600", "Yellow"),
    ("#B347FF", "Purple"),
    ("#00E5FF", "Cyan"),
    ("#FF6D00", "Orange"),
    ("#FFFFFF", "White"),
]

# RongYuan RY6601 Feature Report Opcodes
CMD_SET_BUTTON = 0x00
CMD_SET_PROFILE = 0x02
CMD_SET_MACRO = 0x03
CMD_SET_DEBOUNCE = 0x04
CMD_SET_SCROLL_UP = 0x05
CMD_SET_SLEEP_24G = 0x06
CMD_SET_SLEEP_BT = 0x07
CMD_SET_REPORT_RATE = 0x08
CMD_SET_RESET = 0x0E
CMD_SET_DPI = 0x10
CMD_SET_LOD = 0x11
CMD_SET_ANGLE_SNAP = 0x12
CMD_SET_RIPPLE = 0x13
CMD_SET_MOTION_SYNC = 0x14
CMD_SET_ANGLE = 0x18

CMD_GET_BUTTONS = 0x81
CMD_GET_VERSION_ID = 0x8F
CMD_GET_DPI = 0x90
CMD_GET_ALL_PARAMS = 0x9F

PROFILE_COUNT = 4

# Physical WG14E button slots (indices 0..5 in the 64-byte button matrix)
BUTTON_SLOTS = [
    (0, "Left Click", "Primary button"),
    (1, "Right Click", "Secondary button"),
    (2, "Middle Click", "Scroll wheel press"),
    (3, "Forward", "Front thumb button"),
    (4, "Back", "Rear thumb button"),
    (5, "DPI Button", "Bottom cycle switch"),
]

# Verified 4-byte RongYuan keycodes (Mouse, DPI, Media, Shortcuts)
BUTTON_ACTIONS: List[Tuple[str, Tuple[int, int, int, int]]] = [
    ("Left Click", (1, 0, 240, 0)),
    ("Right Click", (1, 0, 241, 0)),
    ("Middle Click", (1, 0, 242, 0)),
    ("Forward", (1, 0, 244, 0)),
    ("Back", (1, 0, 243, 0)),
    ("DPI Cycle", (20, 0, 0, 0)),
    ("DPI +", (20, 0, 1, 0)),
    ("DPI −", (20, 0, 2, 0)),
    ("Play / Pause", (3, 0, 205, 0)),
    ("Volume Up", (3, 0, 233, 0)),
    ("Volume Down", (3, 0, 234, 0)),
    ("Mute", (3, 0, 226, 0)),
    ("Next Track", (3, 0, 181, 0)),
    ("Previous Track", (3, 0, 182, 0)),
    ("Copy (Ctrl+C)", (0, 0, 224, 6)),
    ("Paste (Ctrl+V)", (0, 0, 224, 25)),
    ("Cut (Ctrl+X)", (0, 0, 224, 27)),
    ("Show Desktop (Super+D)", (0, 0, 227, 7)),
    ("Print Screen", (0, 0, 70, 0)),
    ("Calculator", (3, 0, 146, 1)),
    ("Disabled", (0, 0, 0, 0)),
]

DEFAULT_BUTTON_CODES: List[Tuple[int, int, int, int]] = [
    (1, 0, 240, 0),
    (1, 0, 241, 0),
    (1, 0, 242, 0),
    (1, 0, 244, 0),
    (1, 0, 243, 0),
    (20, 0, 0, 0),
]

# Standard USB HID Keyboard Usage IDs for custom shortcuts & macro recording
HID_MOD_CTRL = 224
HID_MOD_SHIFT = 225
HID_MOD_ALT = 226
HID_MOD_SUPER = 227

HID_KEY_NAME_TO_CODE = {
    **{chr(ord("A") + i): 4 + i for i in range(26)},
    "1": 30, "2": 31, "3": 32, "4": 33, "5": 34,
    "6": 35, "7": 36, "8": 37, "9": 38, "0": 39,
    "Return": 40, "Escape": 41, "BackSpace": 42, "Tab": 43, "space": 44,
    "minus": 45, "equal": 46, "bracketleft": 47, "bracketright": 48,
    "backslash": 49, "semicolon": 51, "apostrophe": 52, "grave": 53,
    "comma": 54, "period": 55, "slash": 56,
    **{f"F{i}": 57 + i for i in range(1, 13)},
    "Print": 70, "Insert": 73, "Home": 74, "Page_Up": 75,
    "Delete": 76, "End": 77, "Page_Down": 78,
    "Right": 79, "Left": 80, "Down": 81, "Up": 82,
}
HID_CODE_TO_NAME = {v: k for k, v in HID_KEY_NAME_TO_CODE.items()}
HID_CODE_TO_NAME.update({
    HID_MOD_CTRL: "Ctrl",
    HID_MOD_SHIFT: "Shift",
    HID_MOD_ALT: "Alt",
    HID_MOD_SUPER: "Super",
    240: "Left Click",
    241: "Right Click",
    242: "Middle Click",
    243: "Back",
    244: "Forward",
})


def describe_button_code(code: Tuple[int, int, int, int]) -> str:
    """Human-readable label for any 4-byte RongYuan button code."""
    for name, c in BUTTON_ACTIONS:
        if c == code:
            return name
    if code[0] == 9:
        modes = {0: "Once/N×", 1: "Toggle", 2: "Hold"}
        return f"Macro #{code[2] + 1} ({modes.get(code[1], 'Run')})"
    if code[0] == 0:
        parts = [HID_CODE_TO_NAME.get(b, f"0x{b:02X}") for b in code[1:] if b != 0]
        if parts:
            return "+".join(parts)
    return f"Custom ({code[0]:02X} {code[1]:02X} {code[2]:02X} {code[3]:02X})"


@dataclass
class MacroStep:
    hid_code: int
    is_down: bool
    delay_ms: int = 25


def encode_macro_buffer(steps: List[MacroStep], repeat_count: int = 1) -> bytes:
    """Encode macro steps into RongYuan's 256-byte macro payload."""
    buf = bytearray(256)
    rc = max(1, min(int(repeat_count), 65535))
    buf[0] = rc & 0xFF
    buf[1] = (rc >> 8) & 0xFF
    pos = 2
    for st in steps:
        delay = max(1, min(int(st.delay_ms), 65535))
        needed = 2 if delay <= 127 else 4
        if pos + needed > 256:
            break
        buf[pos] = st.hid_code & 0xFF
        if delay <= 127:
            buf[pos + 1] = (delay + 128) if st.is_down else delay
            pos += 2
        else:
            buf[pos + 1] = 128 if st.is_down else 0
            buf[pos + 2] = delay & 0xFF
            buf[pos + 3] = (delay >> 8) & 0xFF
            pos += 4
    return bytes(buf)


def build_macro_packets(macro_id: int, macro_buf: bytes) -> List[bytes]:
    """Split a 256-byte macro buffer into 56-byte CMD_SET_MACRO (0x03) packets."""
    chunks: List[bytes] = []
    non_empty_count = 0
    for i in range(5):
        sl = macro_buf[i * 56 : (i + 1) * 56]
        if any(sl):
            non_empty_count = i + 1
    non_empty_count = max(1, non_empty_count)

    for i in range(non_empty_count):
        sl = macro_buf[i * 56 : (i + 1) * 56]
        pkt = bytearray(REPORT_LEN)
        pkt[0] = CMD_SET_MACRO
        pkt[1] = macro_id & 0xFF
        pkt[2] = i
        pkt[3] = 56
        pkt[4] = 1 if i == non_empty_count - 1 else 0
        pkt[8 : 8 + len(sl)] = sl
        chunks.append(encode_bit7(pkt))
    return chunks


def _hidiocsfeature(length: int) -> int:
    return (3 << 30) | (length << 16) | (ord("H") << 8) | 0x06


def _hidiocgfeature(length: int) -> int:
    return (3 << 30) | (length << 16) | (ord("H") << 8) | 0x07


def encode_bit7(payload: bytes | List[int]) -> bytes:
    """Pad payload to 64 bytes and compute the RongYuan Bit7 checksum at byte 7."""
    buf = bytearray(REPORT_LEN)
    n = min(len(payload), REPORT_LEN)
    buf[:n] = payload[:n]
    buf[7] = (255 - (sum(buf[:7]) & 0xFF)) & 0xFF
    return bytes(buf)


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0, 229, 255)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{r & 0xFF:02X}{g & 0xFF:02X}{b & 0xFF:02X}"


@dataclass
class DpiStage:
    x: int
    y: int
    color_hex: str = "#00E5FF"

    @property
    def rgb(self) -> Tuple[int, int, int]:
        return hex_to_rgb(self.color_hex)


@dataclass
class MouseState:
    connected: bool = False
    connection_mode: str = "disconnected"  # "wired", "2.4g", "disconnected"
    hidraw_path: str = ""
    device_name: str = "Fantech YARI E WG14E"
    device_id: int = 0
    fw_version: str = "—"
    current_profile: int = 0
    current_dpi_index: int = 1
    dpi_stages: List[DpiStage] = field(
        default_factory=lambda: [
            DpiStage(400, 400, "#FF0000"),
            DpiStage(800, 800, "#00FF00"),
            DpiStage(1200, 1200, "#0000FF"),
            DpiStage(1600, 1600, "#FFFF00"),
            DpiStage(3200, 3200, "#00FFFF"),
        ]
    )
    polling_rate: int = 1000
    debounce_ms: int = 3
    scroll_debounce_ms: int = 3
    lod_mm: int = 1
    angle_snapping: bool = False
    ripple_control: bool = False
    motion_sync: bool = True
    sensor_angle: int = 0
    sleep_24g_sec: int = 600
    sleep_bt_sec: int = 600
    button_codes: List[Tuple[int, int, int, int]] = field(
        default_factory=lambda: list(DEFAULT_BUTTON_CODES)
    )
    battery_percent: Optional[int] = None
    battery_source: str = "2.4G / USB (LED Indicator)"

    @property
    def active_stage(self) -> DpiStage:
        if not self.dpi_stages:
            return DpiStage(800, 800, "#00FF00")
        idx = max(0, min(self.current_dpi_index, len(self.dpi_stages) - 1))
        return self.dpi_stages[idx]

    def clone(self) -> "MouseState":
        return MouseState(
            connected=self.connected,
            connection_mode=self.connection_mode,
            hidraw_path=self.hidraw_path,
            device_name=self.device_name,
            device_id=self.device_id,
            fw_version=self.fw_version,
            current_profile=self.current_profile,
            current_dpi_index=self.current_dpi_index,
            dpi_stages=[
                DpiStage(x=s.x, y=s.y, color_hex=s.color_hex) for s in self.dpi_stages
            ],
            polling_rate=self.polling_rate,
            debounce_ms=self.debounce_ms,
            scroll_debounce_ms=self.scroll_debounce_ms,
            lod_mm=self.lod_mm,
            angle_snapping=self.angle_snapping,
            ripple_control=self.ripple_control,
            motion_sync=self.motion_sync,
            sensor_angle=self.sensor_angle,
            sleep_24g_sec=self.sleep_24g_sec,
            sleep_bt_sec=self.sleep_bt_sec,
            button_codes=list(self.button_codes),
            battery_percent=self.battery_percent,
            battery_source=self.battery_source,
        )

    def settings_signature(self) -> tuple:
        """Comparable tuple of all user-editable mouse settings."""
        return (
            self.current_dpi_index,
            tuple((s.x, s.y, s.color_hex.upper()) for s in self.dpi_stages),
            self.polling_rate,
            self.debounce_ms,
            self.scroll_debounce_ms,
            self.lod_mm,
            self.angle_snapping,
            self.ripple_control,
            self.motion_sync,
            self.sensor_angle,
            self.sleep_24g_sec,
            self.sleep_bt_sec,
            tuple(self.button_codes),
        )


def find_wg14e_device() -> Tuple[Optional[str], str]:
    """Locate the vendor-defined HID feature interface for Wired (5043) or 2.4G Dongle (5045).

    Returns (hidraw_path, mode) where mode is "wired", "2.4g", or "disconnected".
    """
    hidraw_root = Path("/sys/class/hidraw")
    if not hidraw_root.exists():
        return None, "disconnected"

    fallback: Tuple[Optional[str], str] = (None, "disconnected")
    for entry in sorted(hidraw_root.iterdir()):
        uevent_path = entry / "device" / "uevent"
        if not uevent_path.exists():
            continue
        try:
            uevent = uevent_path.read_text(errors="ignore")
        except OSError:
            continue

        uevent_upper = uevent.upper()
        matched_mode: Optional[str] = None
        for prod_hex, mode in SUPPORTED_PRODUCT_HEX.items():
            if f"{VENDOR_HEX}:{prod_hex}" in uevent_upper:
                matched_mode = mode
                break
        if matched_mode is None:
            continue

        dev_path = f"/dev/{entry.name}"
        if matched_mode == "bt":
            return dev_path, "bt"
        desc_path = entry / "device" / "report_descriptor"
        try:
            desc = desc_path.read_bytes()
            if b"\x06\xff\xff\x09\x02" in desc:
                return dev_path, matched_mode
        except OSError:
            pass

        if "input2" in uevent:
            return dev_path, matched_mode
        fallback = (dev_path, matched_mode)

    return fallback


def find_wg14e_hidraw() -> Optional[str]:
    path, _mode = find_wg14e_device()
    return path


def read_bt_battery_upower() -> Optional[int]:
    """Check UPower for a Bluetooth-connected Fantech YARI E battery percentage."""
    try:
        out = subprocess.check_output(
            ["upower", "-e"], text=True, stderr=subprocess.DEVNULL, timeout=2
        )
    except Exception:
        return None

    for line in out.splitlines():
        path = line.strip()
        if not path or "mouse" not in path.lower():
            continue
        try:
            info = subprocess.check_output(
                ["upower", "-i", path], text=True, stderr=subprocess.DEVNULL, timeout=2
            )
        except Exception:
            continue
        if "fantech" in info.lower() or "yari" in info.lower() or "wg14" in info.lower():
            for row in info.splitlines():
                if "percentage:" in row.lower():
                    val = row.split(":", 1)[1].strip().rstrip("%")
                    try:
                        return int(float(val))
                    except ValueError:
                        pass
    return None


def parse_version_id(resp: bytes) -> Tuple[int, str]:
    if len(resp) < 7 or resp[0] != CMD_GET_VERSION_ID:
        return 0, "—"
    dev_id = int.from_bytes(resp[1:5], "little")
    fw_minor = resp[5]
    fw_major = resp[6]
    return dev_id, f"v{fw_major}.{fw_minor:02d}"


def parse_all_params(resp: bytes, state: MouseState) -> None:
    if len(resp) < 28 or resp[0] != CMD_GET_ALL_PARAMS:
        return
    state.current_profile = resp[8]
    state.debounce_ms = resp[9]
    state.scroll_debounce_ms = resp[10]
    state.sleep_24g_sec = resp[11] | (resp[12] << 8)
    state.sleep_bt_sec = resp[13] | (resp[14] << 8)
    state.polling_rate = CODE_TO_RATE.get(resp[15], 1000)
    state.lod_mm = 2 if resp[16] >= 2 else 1
    state.angle_snapping = resp[17] == 1
    state.ripple_control = resp[18] == 1
    state.motion_sync = resp[19] == 1
    if len(resp) > 39:
        raw_angle = resp[39]
        state.sensor_angle = raw_angle - 256 if raw_angle > 127 else raw_angle


def parse_dpi_response(resp: bytes, state: MouseState) -> None:
    if len(resp) < 64 or resp[0] != CMD_GET_DPI:
        return
    count = max(1, min(resp[3], 8))
    cur_idx = resp[2] if resp[2] < count else 0
    stages: List[DpiStage] = []
    for i in range(count):
        x = resp[8 + i * 2] | (resp[9 + i * 2] << 8)
        y = resp[24 + i * 2] | (resp[25 + i * 2] << 8)
        r = resp[40 + i * 3]
        g = resp[41 + i * 3]
        b = resp[42 + i * 3]
        if x < MIN_DPI:
            x = 800
        if y < MIN_DPI:
            y = x
        stages.append(DpiStage(x=x, y=y, color_hex=rgb_to_hex(r, g, b)))
    state.current_dpi_index = cur_idx
    state.dpi_stages = stages


def parse_buttons_response(resp: bytes, state: MouseState) -> None:
    if len(resp) < len(BUTTON_SLOTS) * 4:
        return
    codes: List[Tuple[int, int, int, int]] = []
    for i in range(len(BUTTON_SLOTS)):
        off = i * 4
        codes.append((resp[off], resp[off + 1], resp[off + 2], resp[off + 3]))
    state.button_codes = codes


def build_set_button_packet(slot: int, code: Tuple[int, int, int, int]) -> bytes:
    buf = bytearray(REPORT_LEN)
    buf[0] = CMD_SET_BUTTON
    buf[1] = slot & 0x0F
    buf[8] = code[0] & 0xFF
    buf[9] = code[1] & 0xFF
    buf[10] = code[2] & 0xFF
    buf[11] = code[3] & 0xFF
    return encode_bit7(buf)


def build_set_dpi_packet(profile: int, active_idx: int, stages: List[DpiStage]) -> bytes:
    buf = bytearray(REPORT_LEN)
    buf[0] = CMD_SET_DPI
    buf[1] = profile & 0x07
    count = max(1, min(len(stages), 8))
    buf[2] = max(0, min(active_idx, count - 1))
    buf[3] = count
    for i in range(count):
        st = stages[i]
        x = max(MIN_DPI, min(int(st.x), MAX_DPI))
        y = max(MIN_DPI, min(int(st.y), MAX_DPI))
        buf[8 + i * 2] = x & 0xFF
        buf[9 + i * 2] = (x >> 8) & 0xFF
        buf[24 + i * 2] = y & 0xFF
        buf[25 + i * 2] = (y >> 8) & 0xFF
        r, g, b = st.rgb
        buf[40 + i * 3] = r
        buf[41 + i * 3] = g
        buf[42 + i * 3] = b
    return encode_bit7(buf)


class Wg14eController:
    """Thread-safe HID feature report client for Fantech YARI E (WG14E).

    Supports both direct USB-C Wired mode (3151:5043) and the 2.4GHz StrikeSpeed
    wireless dongle (3151:5045, with live battery percentage via 0xF7).
    """

    def __init__(self, hidraw_path: Optional[str] = None, mode: Optional[str] = None):
        self._hidraw_path = hidraw_path
        self._mode = mode or "disconnected"
        self._io_lock = threading.Lock()

    def _resolve_device(self) -> Tuple[Optional[str], str]:
        path, mode = find_wg14e_device()
        self._hidraw_path = path
        self._mode = mode
        return path, mode

    def _send_feature(self, fd: int, payload: bytes) -> None:
        buf = bytearray(REPORT_LEN + 1)
        buf[0] = 0x00  # Report ID 0
        buf[1 : 1 + len(payload)] = payload[:REPORT_LEN]
        fcntl.ioctl(fd, _hidiocsfeature(REPORT_LEN + 1), buf)

    def _get_feature(self, fd: int) -> bytes:
        buf = bytearray(REPORT_LEN + 1)
        buf[0] = 0x00
        fcntl.ioctl(fd, _hidiocgfeature(REPORT_LEN + 1), buf)
        return bytes(buf[1:])

    def _dongle_get_status(self, fd: int) -> Tuple[bool, int, bool, bool]:
        """Query 2.4GHz dongle status (0xF7).

        Returns (can_read, mouse_battery_pct, mouse_online, can_send).
        """
        self._send_feature(fd, bytes([DONGLE_CMD_GET_STATUS]))
        time.sleep(0.018)
        r = self._get_feature(fd)
        can_read = r[0] == 1
        mouse_bat = r[2]
        mouse_online = r[4] == 0
        can_send = r[5] == 1
        return can_read, mouse_bat, mouse_online, can_send

    def _dongle_select_mouse(self, fd: int) -> None:
        self._send_feature(fd, bytes([DONGLE_CMD_SELECT_DEV, DONGLE_DEV_MOUSE]))
        time.sleep(0.025)

    def _dongle_wait_can_send(self, fd: int, retries: int = 8) -> bool:
        for _ in range(retries):
            _cr, _bat, _on, can_send = self._dongle_get_status(fd)
            if can_send:
                return True
            time.sleep(0.03)
        return False

    def _dongle_wait_and_read(self, fd: int, retries: int = 12) -> Optional[bytes]:
        for _ in range(retries):
            can_read, _bat, _on, _cs = self._dongle_get_status(fd)
            if can_read:
                self._send_feature(fd, bytes([DONGLE_CMD_NOTICE_READ]))
                time.sleep(0.02)
                return self._get_feature(fd)
            time.sleep(0.03)
        return None

    def _bt_drain(self, fd: int) -> None:
        while select.select([fd], [], [], 0.0)[0]:
            try:
                os.read(fd, 128)
            except BlockingIOError:
                break

    def _bt_write(self, fd: int, payload: bytes) -> None:
        pkt = bytes([BT_REPORT_ID, BT_PREFIX_DATA]) + payload[:REPORT_LEN]
        os.write(fd, pkt)

    def _bt_exchange(self, fd: int, payload: bytes, timeout: float = 0.65) -> Optional[bytes]:
        self._bt_drain(fd)
        self._bt_write(fd, payload)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rem = max(0.01, deadline - time.monotonic())
            if select.select([fd], [], [], rem)[0]:
                try:
                    data = os.read(fd, 128)
                except BlockingIOError:
                    continue
                if len(data) >= 3 and data[0] == BT_REPORT_ID and data[1] == BT_PREFIX_DATA:
                    resp = bytearray(REPORT_LEN)
                    body = data[2 : 2 + REPORT_LEN]
                    resp[: len(body)] = body
                    return bytes(resp)
        return None

    def _exchange_fd(self, fd: int, mode: str, payload: bytes, delay: float = 0.045) -> Optional[bytes]:
        if mode == "bt":
            return self._bt_exchange(fd, payload)
        if mode == "2.4g":
            if not self._dongle_wait_can_send(fd):
                return None
            self._send_feature(fd, payload)
            time.sleep(0.03)
            return self._dongle_wait_and_read(fd)
        self._send_feature(fd, payload)
        time.sleep(delay)
        return self._get_feature(fd)

    def _send_only_fd(self, fd: int, mode: str, payload: bytes, delay: float = 0.06) -> bool:
        if mode == "bt":
            self._bt_drain(fd)
            self._bt_write(fd, payload)
            time.sleep(max(delay, 0.07))
            return True
        if mode == "2.4g":
            self._dongle_select_mouse(fd)
            if not self._dongle_wait_can_send(fd):
                return False
            self._send_feature(fd, payload)
            time.sleep(max(delay, 0.06))
            return True
        self._send_feature(fd, payload)
        time.sleep(delay)
        return True

    def query(self, cmd: List[int], delay: float = 0.045) -> Optional[bytes]:
        with self._io_lock:
            path, mode = self._resolve_device()
            if not path:
                return None
            flags = os.O_RDWR | (os.O_NONBLOCK if mode == "bt" else 0)
            fd = os.open(path, flags)
            try:
                if mode == "2.4g":
                    self._dongle_select_mouse(fd)
                return self._exchange_fd(fd, mode, encode_bit7(cmd), delay=delay)
            finally:
                os.close(fd)

    def send_command(self, payload: bytes, delay: float = 0.06) -> bool:
        with self._io_lock:
            path, mode = self._resolve_device()
            if not path:
                return False
            flags = os.O_RDWR | (os.O_NONBLOCK if mode == "bt" else 0)
            fd = os.open(path, flags)
            try:
                return self._send_only_fd(fd, mode, payload, delay=delay)
            finally:
                os.close(fd)

    def read_state(self) -> MouseState:
        state = MouseState()
        bt_bat = read_bt_battery_upower()
        if bt_bat is not None:
            state.battery_percent = bt_bat
            state.battery_source = "Bluetooth"

        with self._io_lock:
            path, mode = self._resolve_device()
            if not path:
                state.connected = False
                state.connection_mode = "disconnected"
                return state

            state.hidraw_path = path
            state.connection_mode = mode
            flags = os.O_RDWR | (os.O_NONBLOCK if mode == "bt" else 0)
            fd = os.open(path, flags)
            try:
                if mode == "2.4g":
                    self._dongle_select_mouse(fd)
                    _cr, mouse_bat, mouse_online, _cs = self._dongle_get_status(fd)
                    if 0 <= mouse_bat <= 100:
                        state.battery_percent = mouse_bat
                        state.battery_source = "2.4G Wireless"
                    if not mouse_online:
                        state.connected = False
                        return state
                elif mode == "wired":
                    if state.battery_percent is None:
                        state.battery_source = "USB-C Wired"
                elif mode == "bt":
                    if state.battery_percent is None:
                        state.battery_source = "Bluetooth"

                # 1. Firmware version & device ID
                r_ver = self._exchange_fd(fd, mode, encode_bit7([CMD_GET_VERSION_ID]))
                if r_ver:
                    dev_id, fw = parse_version_id(r_ver)
                    state.device_id = dev_id
                    state.fw_version = fw

                # 2. All core parameters
                r_all = self._exchange_fd(fd, mode, encode_bit7([CMD_GET_ALL_PARAMS]))
                if r_all:
                    parse_all_params(r_all, state)

                # 3. DPI stages & colors
                r_dpi = self._exchange_fd(
                    fd, mode, encode_bit7([CMD_GET_DPI, state.current_profile])
                )
                if r_dpi:
                    parse_dpi_response(r_dpi, state)

                # 4. Onboard button mappings
                r_btn = self._exchange_fd(
                    fd, mode, encode_bit7([CMD_GET_BUTTONS, state.current_profile, 1])
                )
                if r_btn:
                    parse_buttons_response(r_btn, state)

                state.connected = True
            finally:
                os.close(fd)

        return state

    def apply_state(self, state: MouseState) -> bool:
        """Write all editable settings from a MouseState snapshot back to hardware."""
        ok = self.set_dpi(state)
        ok = self.set_polling_rate(state.polling_rate) and ok
        ok = self.set_debounce(state.debounce_ms) and ok
        ok = self.set_scroll_debounce(state.scroll_debounce_ms) and ok
        ok = self.set_lod(state.lod_mm) and ok
        ok = self.set_angle_snapping(state.angle_snapping) and ok
        ok = self.set_ripple_control(state.ripple_control) and ok
        ok = self.set_motion_sync(state.motion_sync) and ok
        ok = self.set_sensor_angle(state.sensor_angle) and ok
        ok = self.set_sleep_24g(state.sleep_24g_sec) and ok
        ok = self.set_sleep_bt(state.sleep_bt_sec) and ok
        for slot, code in enumerate(state.button_codes):
            ok = self.set_button(slot, code) and ok
        return ok

    def set_profile(self, profile_idx: int) -> bool:
        idx = max(0, min(int(profile_idx), PROFILE_COUNT - 1))
        return self.send_command(encode_bit7([CMD_SET_PROFILE, idx]), delay=0.12)

    def set_button(self, slot: int, code: Tuple[int, int, int, int]) -> bool:
        return self.send_command(build_set_button_packet(slot, code), delay=0.06)

    def set_macro(self, macro_id: int, steps: List[MacroStep], repeat_count: int = 1) -> bool:
        buf = encode_macro_buffer(steps, repeat_count=repeat_count)
        pkts = build_macro_packets(macro_id, buf)
        ok = True
        for pkt in pkts:
            ok = self.send_command(pkt, delay=0.06) and ok
        return ok

    def set_scroll_debounce(self, ms: int) -> bool:
        val = max(0, min(int(ms), 20))
        return self.send_command(encode_bit7([CMD_SET_SCROLL_UP, val]))

    def set_sensor_angle(self, degrees: int) -> bool:
        deg = max(-30, min(int(degrees), 30))
        val = deg & 0xFF
        return self.send_command(encode_bit7([CMD_SET_ANGLE, val]))

    def set_dpi(self, state: MouseState) -> bool:
        pkt = build_set_dpi_packet(
            state.current_profile, state.current_dpi_index, state.dpi_stages
        )
        return self.send_command(pkt, delay=0.07)

    def set_polling_rate(self, hz: int) -> bool:
        code = RATE_TO_CODE.get(hz)
        if code is None:
            return False
        return self.send_command(encode_bit7([CMD_SET_REPORT_RATE, code]))

    def set_debounce(self, ms: int) -> bool:
        val = max(0, min(int(ms), 30))
        return self.send_command(encode_bit7([CMD_SET_DEBOUNCE, val]))

    def set_lod(self, lod_mm: int) -> bool:
        val = 2 if lod_mm >= 2 else 1
        return self.send_command(encode_bit7([CMD_SET_LOD, val]))

    def set_angle_snapping(self, enabled: bool) -> bool:
        return self.send_command(encode_bit7([CMD_SET_ANGLE_SNAP, 1 if enabled else 0]))

    def set_ripple_control(self, enabled: bool) -> bool:
        return self.send_command(encode_bit7([CMD_SET_RIPPLE, 1 if enabled else 0]))

    def set_motion_sync(self, enabled: bool) -> bool:
        return self.send_command(encode_bit7([CMD_SET_MOTION_SYNC, 1 if enabled else 0]))

    def set_sleep_24g(self, seconds: int) -> bool:
        sec = max(10, min(int(seconds), 3600))
        return self.send_command(encode_bit7([CMD_SET_SLEEP_24G, sec & 0xFF, (sec >> 8) & 0xFF]))

    def set_sleep_bt(self, seconds: int) -> bool:
        sec = max(10, min(int(seconds), 3600))
        return self.send_command(encode_bit7([CMD_SET_SLEEP_BT, sec & 0xFF, (sec >> 8) & 0xFF]))

    def factory_reset(self) -> bool:
        return self.send_command(encode_bit7([CMD_SET_RESET]), delay=0.35)
