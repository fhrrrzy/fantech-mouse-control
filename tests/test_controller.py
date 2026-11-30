"""Unit tests for Fantech YARI E (WG14E) HID protocol encoding and decoding."""

import unittest

from fantech_mouse_control.controller import (
    CMD_GET_ALL_PARAMS,
    CMD_GET_DPI,
    CMD_GET_VERSION_ID,
    CMD_SET_BUTTON,
    CMD_SET_DPI,
    CMD_SET_MACRO,
    DpiStage,
    MacroStep,
    MouseState,
    build_macro_packets,
    build_set_button_packet,
    build_set_dpi_packet,
    describe_button_code,
    encode_bit7,
    encode_macro_buffer,
    parse_all_params,
    parse_buttons_response,
    parse_dpi_response,
    parse_version_id,
)


class TestWg14eProtocol(unittest.TestCase):
    def test_encode_bit7_checksum(self) -> None:
        pkt = encode_bit7([0x8F])
        self.assertEqual(len(pkt), 64)
        self.assertEqual(pkt[0], 0x8F)
        self.assertEqual(pkt[7], (255 - 0x8F) & 0xFF)

    def test_parse_version_id_live_sample(self) -> None:
        sample = bytes.fromhex("8f 4d 0c 00 00 02 01 06" + " 00" * 56)
        dev_id, fw = parse_version_id(sample)
        self.assertEqual(dev_id, 3149)
        self.assertEqual(fw, "v1.02")

    def test_parse_all_params_live_sample(self) -> None:
        sample = bytes.fromhex(
            "9f 00 00 00 00 00 00 60"
            " 00 03 03 58 02 58 02 04"
            " 01 01 01 01 04 01 01 01"
            " 01 01 01 01 00 00 00 00"
            + " 00" * 32
        )
        st = MouseState()
        parse_all_params(sample, st)
        self.assertEqual(st.current_profile, 0)
        self.assertEqual(st.debounce_ms, 3)
        self.assertEqual(st.sleep_24g_sec, 600)
        self.assertEqual(st.sleep_bt_sec, 600)
        self.assertEqual(st.polling_rate, 250)
        self.assertEqual(st.lod_mm, 1)
        self.assertTrue(st.angle_snapping)
        self.assertTrue(st.ripple_control)
        self.assertTrue(st.motion_sync)

    def test_parse_and_build_dpi_roundtrip(self) -> None:
        sample = bytes.fromhex(
            "90 00 01 05 00 00 00 6f"
            " 90 01 20 03 b0 04 40 06 80 0c 00 00 00 00 00 00"
            " 90 01 20 03 b0 04 40 06 80 0c 00 00 00 00 00 00"
            " ff 00 00 00 ff 00 00 00 ff ff ff 00 00 ff ff 00"
            " 00 00 00 00 00 00 00 00"
        )
        st = MouseState()
        parse_dpi_response(sample, st)
        self.assertEqual(st.current_dpi_index, 1)
        self.assertEqual([s.x for s in st.dpi_stages], [400, 800, 1200, 1600, 3200])
        self.assertEqual(st.dpi_stages[0].color_hex, "#FF0000")
        self.assertEqual(st.dpi_stages[1].color_hex, "#00FF00")

        pkt = build_set_dpi_packet(0, 1, st.dpi_stages)
        self.assertEqual(pkt[0], CMD_SET_DPI)
        self.assertEqual(pkt[2], 1)
        self.assertEqual(pkt[3], 5)
        self.assertEqual(pkt[8] | (pkt[9] << 8), 400)
        self.assertEqual(pkt[10] | (pkt[11] << 8), 800)
        self.assertEqual(pkt[7], (255 - (sum(pkt[:7]) & 0xFF)) & 0xFF)

    def test_parse_and_build_buttons(self) -> None:
        sample = bytes.fromhex(
            "01 00 f0 00 01 00 f1 00 01 00 f2 00 01 00 f4 00 01 00 f3 00 14 00 00 00"
            + " 00" * 40
        )
        st = MouseState()
        parse_buttons_response(sample, st)
        self.assertEqual(st.button_codes[0], (1, 0, 240, 0))
        self.assertEqual(st.button_codes[3], (1, 0, 244, 0))
        self.assertEqual(st.button_codes[5], (20, 0, 0, 0))

        pkt = build_set_button_packet(3, (0, 0, 224, 6))
        self.assertEqual(pkt[0], CMD_SET_BUTTON)
        self.assertEqual(pkt[1], 3)
        self.assertEqual(tuple(pkt[8:12]), (0, 0, 224, 6))
        self.assertEqual(pkt[7], (255 - (sum(pkt[:7]) & 0xFF)) & 0xFF)

    def test_macro_encoding_and_packets(self) -> None:
        steps = [
            MacroStep(hid_code=4, is_down=True, delay_ms=20),
            MacroStep(hid_code=4, is_down=False, delay_ms=250),
        ]
        buf = encode_macro_buffer(steps, repeat_count=3)
        self.assertEqual(len(buf), 256)
        self.assertEqual(buf[0] | (buf[1] << 8), 3)
        # First step: delay <= 127, down -> delay + 128
        self.assertEqual(buf[2], 4)
        self.assertEqual(buf[3], 148)
        # Second step: delay > 127, up -> 0, then uint16 LE 250
        self.assertEqual(buf[4], 4)
        self.assertEqual(buf[5], 0)
        self.assertEqual(buf[6] | (buf[7] << 8), 250)

        pkts = build_macro_packets(2, buf)
        self.assertEqual(len(pkts), 1)
        self.assertEqual(pkts[0][0], CMD_SET_MACRO)
        self.assertEqual(pkts[0][1], 2)
        self.assertEqual(pkts[0][4], 1)  # last chunk
        self.assertEqual(pkts[0][7], (255 - (sum(pkts[0][:7]) & 0xFF)) & 0xFF)

    def test_describe_button_code(self) -> None:
        self.assertEqual(describe_button_code((3, 0, 205, 0)), "Play / Pause")
        self.assertEqual(describe_button_code((0, 224, 225, 23)), "Ctrl+Shift+T")
        self.assertEqual(describe_button_code((9, 0, 0, 0)), "Macro #1 (Once/N×)")


if __name__ == "__main__":
    unittest.main()
