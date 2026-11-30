"""Custom Cairo widgets for Fantech Mouse Studio (WG14E)."""

from __future__ import annotations

import math
from typing import Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402


def hex_to_rgb01(hex_color: str) -> Tuple[float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0.0, 0.9, 1.0)
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


def _rounded_rect(
    cr: cairo.Context, x: float, y: float, w: float, h: float, r: float
) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
    cr.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()


class VirtualMouseWidget(Gtk.DrawingArea):
    """Live top-down Cairo visualizer of the Fantech YARI E (WG14E)."""

    def __init__(self) -> None:
        super().__init__()
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_content_width(420)
        self.set_content_height(380)

        self._connected = False
        self._dpi = 800
        self._stage_index = 1
        self._stage_count = 5
        self._polling_rate = 1000
        self._led_rgb: Tuple[float, float, float] = (0.0, 1.0, 0.46)
        self._phase = 0.0
        self._bg_cache: cairo.ImageSurface | None = None
        self._bg_cache_size: Tuple[int, int] = (0, 0)
        self._timer_id: int | None = None

        self.set_draw_func(self._on_draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _on_map(self, _widget: Gtk.Widget) -> None:
        if self._timer_id is None:
            self._timer_id = GLib.timeout_add(40, self._on_tick)

    def _on_unmap(self, _widget: Gtk.Widget) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

    def update_visual(
        self,
        *,
        connected: bool,
        dpi: int,
        stage_index: int,
        stage_count: int,
        polling_rate: int,
        led_hex: str,
    ) -> None:
        self._connected = connected
        self._dpi = dpi
        self._stage_index = stage_index
        self._stage_count = stage_count
        self._polling_rate = polling_rate
        self._led_rgb = hex_to_rgb01(led_hex)
        self.queue_draw()

    def _on_tick(self) -> bool:
        self._phase = (self._phase + 0.065) % (2.0 * math.pi)
        self.queue_draw()
        return True

    def _trace_mouse_body(self, cr: cairo.Context, cx: float, cy: float, s: float) -> None:
        """Trace an ergonomic right-handed silhouette inspired by the WG14E."""
        # Coordinates relative to (cx, cy) scaled by s (body height ~ 280*s, width ~ 156*s)
        top_y = cy - 138 * s
        bot_y = cy + 140 * s
        cr.new_path()
        # Top front edge (slight ergonomic slant)
        cr.move_to(cx - 48 * s, top_y + 8 * s)
        cr.curve_to(
            cx - 20 * s, top_y - 4 * s,
            cx + 22 * s, top_y - 4 * s,
            cx + 50 * s, top_y + 12 * s,
        )
        # Right side (gentle outward flare toward palm)
        cr.curve_to(
            cx + 76 * s, top_y + 38 * s,
            cx + 80 * s, cy + 18 * s,
            cx + 76 * s, cy + 78 * s,
        )
        # Bottom right curve into tail
        cr.curve_to(
            cx + 72 * s, bot_y - 12 * s,
            cx + 40 * s, bot_y + 4 * s,
            cx + 2 * s, bot_y + 2 * s,
        )
        # Bottom left curve into thumb rest
        cr.curve_to(
            cx - 42 * s, bot_y + 2 * s,
            cx - 74 * s, bot_y - 18 * s,
            cx - 76 * s, cy + 68 * s,
        )
        # Left thumb contour (subtle inward waist)
        cr.curve_to(
            cx - 78 * s, cy + 16 * s,
            cx - 66 * s, cy - 28 * s,
            cx - 70 * s, top_y + 48 * s,
        )
        # Front-left shoulder
        cr.curve_to(
            cx - 72 * s, top_y + 24 * s,
            cx - 64 * s, top_y + 12 * s,
            cx - 48 * s, top_y + 8 * s,
        )
        cr.close_path()

    def _ensure_bg_cache(self, width: int, height: int) -> cairo.ImageSurface:
        if self._bg_cache is not None and self._bg_cache_size == (width, height):
            return self._bg_cache
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, width), max(1, height))
        bcr = cairo.Context(surf)
        bg = cairo.RadialGradient(
            width * 0.5, height * 0.45, 20,
            width * 0.5, height * 0.48, max(width, height) * 0.75,
        )
        bg.add_color_stop_rgb(0.0, 0.10, 0.11, 0.14)
        bg.add_color_stop_rgb(1.0, 0.055, 0.06, 0.075)
        bcr.set_source(bg)
        bcr.paint()

        bcr.set_source_rgba(1.0, 1.0, 1.0, 0.03)
        step = 26
        for gx in range(step // 2, width, step):
            for gy in range(step // 2, height, step):
                bcr.arc(gx, gy, 1.0, 0, 2 * math.pi)
                bcr.fill()
        self._bg_cache = surf
        self._bg_cache_size = (width, height)
        return surf

    def _on_draw(
        self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int
    ) -> None:
        r, g, b = self._led_rgb
        pulse = 0.72 + 0.28 * math.sin(self._phase)

        # Cached studio background & dot grid
        cr.set_source_surface(self._ensure_bg_cache(width, height), 0, 0)
        cr.paint()

        cx = width * 0.5
        cy = height * 0.48
        scale = min(width / 340.0, height / 360.0)
        scale = max(0.65, min(scale, 1.35))

        # Ambient under-mouse glow matching active DPI color
        glow_alpha = (0.24 if self._connected else 0.08) * pulse
        ambient = cairo.RadialGradient(
            cx, cy - 20 * scale, 18 * scale,
            cx, cy, 185 * scale,
        )
        ambient.add_color_stop_rgba(0.0, r, g, b, glow_alpha)
        ambient.add_color_stop_rgba(0.55, r, g, b, glow_alpha * 0.25)
        ambient.add_color_stop_rgba(1.0, r, g, b, 0.0)
        cr.set_source(ambient)
        cr.paint()

        # Drop shadow under mouse
        cr.save()
        cr.translate(0, 10 * scale)
        self._trace_mouse_body(cr, cx, cy, scale * 1.03)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.52)
        cr.fill()
        cr.restore()

        # Left side buttons (Forward / Back) protruding slightly
        for btn_y_off in (-42, -4):
            _rounded_rect(
                cr,
                cx - 75.5 * scale,
                cy + btn_y_off * scale,
                7.5 * scale,
                30 * scale,
                3.5 * scale,
            )
            cr.set_source_rgb(0.22, 0.24, 0.28)
            cr.fill_preserve()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.14)
            cr.set_line_width(1.0)
            cr.stroke()

        # Main ergonomic mouse shell
        self._trace_mouse_body(cr, cx, cy, scale)
        shell_grad = cairo.LinearGradient(
            cx - 80 * scale, cy - 130 * scale,
            cx + 80 * scale, cy + 140 * scale,
        )
        shell_grad.add_color_stop_rgb(0.0, 0.20, 0.215, 0.25)
        shell_grad.add_color_stop_rgb(0.45, 0.15, 0.16, 0.19)
        shell_grad.add_color_stop_rgb(1.0, 0.11, 0.12, 0.145)
        cr.set_source(shell_grad)
        cr.fill_preserve()

        # Rim highlight
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.set_line_width(1.4)
        cr.stroke()

        # Center button seam + horizontal split between buttons and palm
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.55)
        cr.set_line_width(1.8 * scale)
        # Vertical seam from top to scroll well
        cr.move_to(cx, cy - 138 * scale)
        cr.line_to(cx, cy - 102 * scale)
        cr.stroke()
        # Seam below scroll well curving out to sides
        cr.move_to(cx - 67 * scale, cy - 30 * scale)
        cr.curve_to(
            cx - 28 * scale, cy - 22 * scale,
            cx + 28 * scale, cy - 22 * scale,
            cx + 71 * scale, cy - 26 * scale,
        )
        cr.stroke()

        # Scroll wheel well
        _rounded_rect(
            cr,
            cx - 12 * scale,
            cy - 104 * scale,
            24 * scale,
            54 * scale,
            11 * scale,
        )
        cr.set_source_rgb(0.07, 0.075, 0.09)
        cr.fill()

        # Scroll wheel tire with subtle treads
        _rounded_rect(
            cr,
            cx - 8.5 * scale,
            cy - 99 * scale,
            17 * scale,
            44 * scale,
            7.5 * scale,
        )
        wheel_grad = cairo.LinearGradient(cx - 9 * scale, 0, cx + 9 * scale, 0)
        wheel_grad.add_color_stop_rgb(0.0, 0.14, 0.15, 0.18)
        wheel_grad.add_color_stop_rgb(0.5, 0.27, 0.29, 0.34)
        wheel_grad.add_color_stop_rgb(1.0, 0.14, 0.15, 0.18)
        cr.set_source(wheel_grad)
        cr.fill()

        cr.set_source_rgba(0.0, 0.0, 0.0, 0.45)
        cr.set_line_width(1.2 * scale)
        for ty in range(-92, -58, 6):
            cr.move_to(cx - 6.5 * scale, cy + ty * scale)
            cr.line_to(cx + 6.5 * scale, cy + ty * scale)
            cr.stroke()

        # Glowing DPI LED Indicator right above/behind scroll wheel
        led_x = cx
        led_y = cy - 41 * scale
        led_glow = cairo.RadialGradient(
            led_x, led_y, 1.5 * scale,
            led_x, led_y, 24 * scale,
        )
        led_glow.add_color_stop_rgba(0.0, r, g, b, 0.85 * pulse)
        led_glow.add_color_stop_rgba(0.45, r, g, b, 0.30 * pulse)
        led_glow.add_color_stop_rgba(1.0, r, g, b, 0.0)
        cr.set_source(led_glow)
        cr.arc(led_x, led_y, 24 * scale, 0, 2 * math.pi)
        cr.fill()

        _rounded_rect(
            cr,
            led_x - 5.5 * scale,
            led_y - 3.2 * scale,
            11 * scale,
            6.4 * scale,
            3.0 * scale,
        )
        cr.set_source_rgba(
            min(1.0, r * 0.85 + 0.25),
            min(1.0, g * 0.85 + 0.25),
            min(1.0, b * 0.85 + 0.25),
            0.95,
        )
        cr.fill()

        # Subtle geometric emblem on palm rest
        ex, ey = cx, cy + 78 * scale
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.13)
        cr.set_line_width(1.6 * scale)
        cr.move_to(ex - 11 * scale, ey - 8 * scale)
        cr.line_to(ex + 11 * scale, ey - 8 * scale)
        cr.line_to(ex, ey + 11 * scale)
        cr.close_path()
        cr.stroke()

        # Top-right floating DPI HUD badge
        hud_text = f"{self._dpi:,} DPI"
        sub_text = f"STAGE {self._stage_index + 1}/{self._stage_count}  ·  {self._polling_rate} Hz"
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(22)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
        cr.move_to(22, 38)
        cr.show_text(hud_text)

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(11.5)
        cr.set_source_rgba(r * 0.7 + 0.3, g * 0.7 + 0.3, b * 0.7 + 0.3, 0.88)
        cr.move_to(22, 56)
        cr.show_text(sub_text)
