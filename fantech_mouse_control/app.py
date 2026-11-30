#!/usr/bin/env python3
"""Fantech Mouse Studio - Modern native GTK4 + Libadwaita app for Fantech YARI E (WG14E)."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Callable, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fantech_mouse_control.controller import (  # noqa: E402
    BUTTON_ACTIONS,
    BUTTON_SLOTS,
    DPI_STEP,
    MAX_DPI,
    MAX_DPI_STAGES,
    MIN_DPI,
    POLLING_RATES,
    PROFILE_COUNT,
    SLEEP_PRESETS_SEC,
    STAGE_COLOR_PALETTE,
    DpiStage,
    MacroStep,
    MouseState,
    Wg14eController,
    describe_button_code,
)
from fantech_mouse_control.dialogs import (  # noqa: E402
    MacroStudioDialog,
    ShortcutRecorderDialog,
)
from fantech_mouse_control.widgets import VirtualMouseWidget  # noqa: E402

APP_ID = "id.my.waterflai.FantechMouseControl"

STUDIO_CSS = """
.device-pill {
    padding: 4px 12px;
    border-radius: 999px;
    background-color: alpha(@window_fg_color, 0.07);
    font-size: 12px;
    font-weight: 600;
}
.status-dot-on {
    color: #34d399;
    font-size: 10px;
}
.status-dot-off {
    color: #f87171;
    font-size: 10px;
}
.inspector-pane {
    background-color: alpha(@card_bg_color, 0.55);
    border-right: 1px solid alpha(@borders, 0.8);
}
.inspector-footer {
    padding: 12px 16px;
    border-top: 1px solid alpha(@borders, 0.8);
    background-color: alpha(@window_bg_color, 0.65);
}
.dirty-badge {
    font-size: 11px;
    font-weight: 600;
    color: #fbbf24;
    padding: 2px 8px;
    border-radius: 999px;
    background-color: alpha(#fbbf24, 0.14);
}
.stage-card {
    border-radius: 18px;
    background-color: #111216;
    border: 1px solid alpha(@borders, 0.8);
}
.stage-footer {
    padding: 10px 16px;
    border-top: 1px solid alpha(white, 0.06);
    background-color: alpha(white, 0.02);
    border-bottom-left-radius: 18px;
    border-bottom-right-radius: 18px;
}
.section-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
    opacity: 0.62;
}
.mono-chip {
    font-family: monospace;
    font-size: 12px;
    padding: 3px 8px;
    border-radius: 6px;
    background-color: alpha(@window_fg_color, 0.08);
}
.stage-row-btn {
    border-radius: 10px;
    padding: 8px 12px;
    border: 1px solid transparent;
    background-color: alpha(@window_fg_color, 0.04);
}
.stage-row-btn:hover {
    background-color: alpha(@window_fg_color, 0.08);
}
.stage-row-btn.active-stage {
    background-color: alpha(@accent_bg_color, 0.18);
    border: 1px solid alpha(@accent_bg_color, 0.60);
}
.swatch-dot {
    min-width: 26px;
    min-height: 26px;
    padding: 0;
    border-radius: 999px;
    border: 2px solid alpha(white, 0.18);
}
.swatch-dot:hover {
    border-color: alpha(white, 0.8);
}
.swatch-dot.active-swatch {
    border: 3px solid @accent_bg_color;
}
.rate-btn {
    border-radius: 8px;
    padding: 6px 8px;
    font-weight: 600;
    font-size: 12px;
}
.rate-btn.active-rate {
    background-color: @accent_bg_color;
    color: @accent_fg_color;
}
"""


def _format_sleep(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    mins = seconds // 60
    return f"{mins} min"


class FantechMouseWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title="Fantech Mouse Studio")
        self.set_default_size(980, 660)
        self.set_size_request(820, 560)

        self._ctrl = Wg14eController()
        self._state = MouseState()
        self._baseline_state: Optional[MouseState] = None
        self._updating_ui = False
        self._dpi_debounce_id: Optional[int] = None
        self._debounce_slider_timer: Optional[int] = None
        self._scroll_debounce_timer: Optional[int] = None
        self._angle_slider_timer: Optional[int] = None

        self._stage_rows: List[tuple[Gtk.Button, Gtk.Label]] = []
        self._last_css_signature: Optional[tuple] = None
        self._swatch_buttons: List[tuple[str, Gtk.Button]] = []
        self._rate_buttons: dict[int, Gtk.Button] = {}
        self._lod_buttons: dict[int, Gtk.Button] = {}
        self._button_rows: dict[int, Adw.ComboRow] = {}
        self._hotplug_timer: Optional[int] = None
        self._dev_monitor: Optional[Gio.FileMonitor] = None

        self._dynamic_css = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, self._dynamic_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
            )

        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        toolbar_view = Adw.ToolbarView()
        self._toast_overlay.set_child(toolbar_view)

        toolbar_view.add_top_bar(self._build_header_bar())
        toolbar_view.set_content(self._build_main_body())

        self._setup_hotplug_monitor()
        self._refresh_from_hardware()

    def _setup_hotplug_monitor(self) -> None:
        """Event-driven inotify watch on /dev for hidraw plug/unplug (0% idle CPU)."""
        try:
            dev_dir = Gio.File.new_for_path("/dev")
            self._dev_monitor = dev_dir.monitor_directory(Gio.FileMonitorFlags.NONE, None)
            self._dev_monitor.connect("changed", self._on_dev_changed)
        except Exception:
            self._dev_monitor = None

    def _on_dev_changed(
        self,
        _monitor: Gio.FileMonitor,
        file: Gio.File,
        _other_file: Optional[Gio.File],
        event_type: Gio.FileMonitorEvent,
    ) -> None:
        name = file.get_basename() or ""
        if not name.startswith("hidraw"):
            return
        if event_type not in (
            Gio.FileMonitorEvent.CREATED,
            Gio.FileMonitorEvent.DELETED,
        ):
            return
        if self._hotplug_timer is not None:
            GLib.source_remove(self._hotplug_timer)
        self._hotplug_timer = GLib.timeout_add(650, self._on_hotplug_settled)

    def _on_hotplug_settled(self) -> bool:
        self._hotplug_timer = None
        was_connected = self._state.connected
        self._refresh_from_hardware(show_toast=False, notify_hotplug=was_connected)
        return False

    # ------------------------------------------------------------------
    # Header Bar
    # ------------------------------------------------------------------
    def _build_header_bar(self) -> Adw.HeaderBar:
        hb = Adw.HeaderBar()

        # Left: Device status pill + Profile selector
        left_box = Gtk.Box(spacing=8)
        pill = Gtk.Box(spacing=6)
        pill.add_css_class("device-pill")
        self._status_dot = Gtk.Label(label="●")
        self._status_dot.add_css_class("status-dot-off")
        self._device_lbl = Gtk.Label(label="Fantech YARI E WG14E")
        pill.append(self._status_dot)
        pill.append(self._device_lbl)
        left_box.append(pill)

        self._profile_dropdown = Gtk.DropDown.new_from_strings(
            [f"Profile {i + 1}" for i in range(PROFILE_COUNT)]
        )
        self._profile_dropdown.set_tooltip_text("Switch onboard mouse profile")
        self._profile_dropdown.connect("notify::selected", self._on_profile_changed)
        left_box.append(self._profile_dropdown)
        hb.pack_start(left_box)

        # Center: Mode switcher
        self._mode_stack = Gtk.Stack()
        self._mode_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._mode_stack.set_transition_duration(150)

        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self._mode_stack)
        hb.set_title_widget(switcher)

        # Right: Refresh + Menu
        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Read current settings from mouse")
        refresh_btn.connect("clicked", lambda *_: self._refresh_from_hardware(show_toast=True))
        hb.pack_end(refresh_btn)

        menu = Gio.Menu()
        menu.append("Open Official Web-Driver (qmk.top)", "win.open-web-driver")
        menu.append("Factory Reset Mouse", "win.factory-reset")

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
        hb.pack_end(menu_btn)

        act_web = Gio.SimpleAction.new("open-web-driver", None)
        act_web.connect("activate", self._on_open_web_driver)
        self.add_action(act_web)

        act_reset = Gio.SimpleAction.new("factory-reset", None)
        act_reset.connect("activate", self._on_factory_reset_clicked)
        self.add_action(act_reset)

        return hb

    # ------------------------------------------------------------------
    # Main Two-Pane Studio Layout
    # ------------------------------------------------------------------
    def _build_main_body(self) -> Gtk.Widget:
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        root.set_hexpand(True)
        root.set_vexpand(True)

        # Left Inspector Pane (scrollable body + pinned Jakob's Law action footer)
        inspector_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        inspector_col.set_size_request(365, -1)
        inspector_col.add_css_class("inspector-pane")

        inspector_scroll = Gtk.ScrolledWindow()
        inspector_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        inspector_scroll.set_vexpand(True)

        self._mode_stack.add_titled(self._build_dpi_tab(), "dpi", "DPI & Stages")
        self._mode_stack.add_titled(self._build_buttons_tab(), "buttons", "Buttons")
        self._mode_stack.add_titled(self._build_perf_tab(), "perf", "Performance")
        inspector_scroll.set_child(self._mode_stack)
        inspector_col.append(inspector_scroll)

        # Sticky Footer: Revert + Reset Defaults (Jakob's Law)
        footer_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        footer_bar.add_css_class("inspector-footer")

        status_row = Gtk.Box(spacing=6)
        self._dirty_badge = Gtk.Label(label="● Modified")
        self._dirty_badge.add_css_class("dirty-badge")
        self._dirty_badge.set_visible(False)
        status_row.append(self._dirty_badge)
        footer_bar.append(status_row)

        action_row = Gtk.Box(spacing=8)
        action_row.set_homogeneous(True)

        self._revert_btn = Gtk.Button(label="Revert")
        self._revert_btn.set_tooltip_text("Undo changes made since last hardware sync")
        self._revert_btn.set_sensitive(False)
        self._revert_btn.connect("clicked", self._on_revert_clicked)

        self._reset_btn = Gtk.Button(label="Reset Defaults")
        self._reset_btn.set_tooltip_text("Restore Fantech WG14E factory default settings")
        self._reset_btn.connect("clicked", lambda *_: self._on_factory_reset_clicked(None, None))

        action_row.append(self._revert_btn)
        action_row.append(self._reset_btn)
        footer_bar.append(action_row)
        inspector_col.append(footer_bar)

        root.append(inspector_col)

        # Right Stage Canvas
        stage_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        stage_wrap.set_hexpand(True)
        stage_wrap.set_vexpand(True)
        stage_wrap.set_margin_top(18)
        stage_wrap.set_margin_bottom(18)
        stage_wrap.set_margin_start(18)
        stage_wrap.set_margin_end(18)

        stage_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        stage_card.add_css_class("stage-card")
        stage_card.set_hexpand(True)
        stage_card.set_vexpand(True)
        stage_card.set_overflow(Gtk.Overflow.HIDDEN)

        # Overlay for quick stage +/- buttons
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self._visualizer = VirtualMouseWidget()
        overlay.set_child(self._visualizer)

        quick_box = Gtk.Box(spacing=6)
        quick_box.set_halign(Gtk.Align.END)
        quick_box.set_valign(Gtk.Align.START)
        quick_box.set_margin_top(16)
        quick_box.set_margin_end(16)

        btn_prev = Gtk.Button(label="− Stage")
        btn_prev.add_css_class("pill")
        btn_prev.connect("clicked", lambda *_: self._step_stage(-1))
        btn_next = Gtk.Button(label="+ Stage")
        btn_next.add_css_class("pill")
        btn_next.connect("clicked", lambda *_: self._step_stage(1))
        quick_box.append(btn_prev)
        quick_box.append(btn_next)
        overlay.add_overlay(quick_box)

        stage_card.append(overlay)

        # Bottom Hardware Telemetry Footer
        footer = Gtk.Box(spacing=10)
        footer.add_css_class("stage-footer")

        self._chip_sensor = Gtk.Label(label="PAW3311 · 58g")
        self._chip_sensor.add_css_class("mono-chip")

        self._chip_fw = Gtk.Label(label="FW —")
        self._chip_fw.add_css_class("mono-chip")

        self._chip_perf = Gtk.Label(label="1000 Hz · 3ms · 1mm")
        self._chip_perf.add_css_class("mono-chip")

        spacer = Gtk.Box()
        spacer.set_hexpand(True)

        self._chip_battery = Gtk.Label(label="2.4G / USB · LED Indicator")
        self._chip_battery.add_css_class("mono-chip")
        self._chip_battery.set_tooltip_text(
            "Over 2.4G/USB: Red breathing LED = Low/Charging. Over Bluetooth: live % via UPower."
        )

        footer.append(self._chip_sensor)
        footer.append(self._chip_fw)
        footer.append(self._chip_perf)
        footer.append(spacer)
        footer.append(self._chip_battery)

        stage_card.append(footer)
        stage_wrap.append(stage_card)
        root.append(stage_wrap)

        return root

    # ------------------------------------------------------------------
    # Tab 1: DPI & Stages
    # ------------------------------------------------------------------
    def _build_dpi_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(16)
        box.set_margin_end(16)

        # Active DPI Editor
        hdr = Gtk.Box()
        lbl = Gtk.Label(label="ACTIVE STAGE DPI")
        lbl.add_css_class("section-label")
        lbl.set_xalign(0)
        lbl.set_hexpand(True)
        self._dpi_value_lbl = Gtk.Label(label="800 DPI")
        self._dpi_value_lbl.add_css_class("mono-chip")
        hdr.append(lbl)
        hdr.append(self._dpi_value_lbl)
        box.append(hdr)

        self._dpi_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, MIN_DPI, MAX_DPI, DPI_STEP
        )
        self._dpi_scale.set_draw_value(False)
        self._dpi_scale.set_value(800)
        self._dpi_scale.connect("value-changed", self._on_dpi_slider_changed)
        box.append(self._dpi_scale)

        # Independent X/Y DPI toggle + Y-axis slider
        xy_row = Gtk.Box(spacing=8)
        xy_lbl = Gtk.Label(label="Independent X / Y DPI")
        xy_lbl.set_xalign(0)
        xy_lbl.set_hexpand(True)
        xy_lbl.add_css_class("dim-label")
        self._xy_switch = Gtk.Switch()
        self._xy_switch.set_valign(Gtk.Align.CENTER)
        self._xy_switch.connect("notify::active", self._on_xy_toggled)
        xy_row.append(xy_lbl)
        xy_row.append(self._xy_switch)
        box.append(xy_row)

        self._y_dpi_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        y_hdr = Gtk.Box()
        y_lbl = Gtk.Label(label="Y-AXIS DPI")
        y_lbl.add_css_class("section-label")
        y_lbl.set_xalign(0)
        y_lbl.set_hexpand(True)
        self._dpi_y_lbl = Gtk.Label(label="800 DPI")
        self._dpi_y_lbl.add_css_class("mono-chip")
        y_hdr.append(y_lbl)
        y_hdr.append(self._dpi_y_lbl)
        self._y_dpi_box.append(y_hdr)

        self._dpi_y_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, MIN_DPI, MAX_DPI, DPI_STEP
        )
        self._dpi_y_scale.set_draw_value(False)
        self._dpi_y_scale.set_value(800)
        self._dpi_y_scale.connect("value-changed", self._on_dpi_y_slider_changed)
        self._y_dpi_box.append(self._dpi_y_scale)
        self._y_dpi_box.set_visible(False)
        box.append(self._y_dpi_box)

        # Quick DPI jump presets
        preset_row = Gtk.Box(spacing=6)
        preset_row.set_homogeneous(True)
        for val in (400, 800, 1200, 1600, 3200):
            b = Gtk.Button(label=str(val))
            b.add_css_class("flat")
            b.add_css_class("mono-chip")
            b.connect("clicked", lambda _btn, v=val: self._set_active_dpi_value(v))
            preset_row.append(b)
        box.append(preset_row)

        # Stage LED Color Swatches
        color_lbl = Gtk.Label(label="STAGE LED INDICATOR COLOR")
        color_lbl.add_css_class("section-label")
        color_lbl.set_xalign(0)
        box.append(color_lbl)

        swatch_box = Gtk.Box(spacing=8)
        swatch_box.set_halign(Gtk.Align.START)
        for s_idx, (hex_col, name) in enumerate(STAGE_COLOR_PALETTE):
            btn = Gtk.Button()
            btn.add_css_class("swatch-dot")
            btn.add_css_class(f"swatch-c-{s_idx}")
            btn.set_tooltip_text(name)
            btn.connect("clicked", lambda _b, c=hex_col: self._on_stage_color_picked(c))
            swatch_box.append(btn)
            self._swatch_buttons.append((hex_col.upper(), btn))
        box.append(swatch_box)

        # All DPI Stages List + Add/Remove Controls
        stages_hdr = Gtk.Box(spacing=6)
        stages_hdr.set_margin_top(6)
        stages_lbl = Gtk.Label(label="ONBOARD DPI STAGES")
        stages_lbl.add_css_class("section-label")
        stages_lbl.set_xalign(0)
        stages_lbl.set_hexpand(True)

        self._remove_stage_btn = Gtk.Button(icon_name="list-remove-symbolic")
        self._remove_stage_btn.add_css_class("flat")
        self._remove_stage_btn.set_tooltip_text("Remove active DPI stage")
        self._remove_stage_btn.connect("clicked", self._on_remove_stage_clicked)

        self._add_stage_btn = Gtk.Button(icon_name="list-add-symbolic")
        self._add_stage_btn.add_css_class("flat")
        self._add_stage_btn.set_tooltip_text("Add DPI stage (up to 6)")
        self._add_stage_btn.connect("clicked", self._on_add_stage_clicked)

        stages_hdr.append(stages_lbl)
        stages_hdr.append(self._remove_stage_btn)
        stages_hdr.append(self._add_stage_btn)
        box.append(stages_hdr)

        self._stages_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(self._stages_list_box)

        return box

    # ------------------------------------------------------------------
    # Tab 2: Buttons Remapping
    # ------------------------------------------------------------------
    def _build_buttons_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(16)
        box.set_margin_end(16)

        hdr_lbl = Gtk.Label(label="ONBOARD BUTTON MAPPINGS")
        hdr_lbl.add_css_class("section-label")
        hdr_lbl.set_xalign(0)
        box.append(hdr_lbl)

        group = Adw.PreferencesGroup(
            description="Changes write directly to the mouse onboard memory."
        )
        action_names = [name for name, _code in BUTTON_ACTIONS]
        for slot, title, subtitle in BUTTON_SLOTS:
            row = Adw.ComboRow(title=title, subtitle=subtitle)
            row.set_model(Gtk.StringList.new(action_names))
            row.connect("notify::selected", self._on_button_action_changed, slot)
            group.add(row)
            self._button_rows[slot] = row

        box.append(group)

        # Custom Shortcut & Macro Studio launchers
        adv_lbl = Gtk.Label(label="CUSTOM SHORTCUTS & MACROS")
        adv_lbl.add_css_class("section-label")
        adv_lbl.set_xalign(0)
        adv_lbl.set_margin_top(4)
        box.append(adv_lbl)

        adv_btns = Gtk.Box(spacing=8)
        adv_btns.set_homogeneous(True)

        shortcut_btn = Gtk.Button(label="Custom Shortcut…")
        shortcut_btn.connect("clicked", self._on_open_shortcut_dialog)

        macro_btn = Gtk.Button(label="Macro Studio…")
        macro_btn.connect("clicked", self._on_open_macro_dialog)

        adv_btns.append(shortcut_btn)
        adv_btns.append(macro_btn)
        box.append(adv_btns)

        return box

    # ------------------------------------------------------------------
    # Tab 3: Performance & Sensor
    # ------------------------------------------------------------------
    def _build_perf_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(16)
        box.set_margin_end(16)

        # Polling Rate
        rate_lbl = Gtk.Label(label="POLLING RATE (REPORT RATE)")
        rate_lbl.add_css_class("section-label")
        rate_lbl.set_xalign(0)
        box.append(rate_lbl)

        rate_box = Gtk.Box(spacing=6)
        rate_box.set_homogeneous(True)
        for hz in POLLING_RATES:
            btn = Gtk.Button(label=f"{hz} Hz")
            btn.add_css_class("rate-btn")
            btn.connect("clicked", lambda _b, r=hz: self._on_polling_rate_clicked(r))
            rate_box.append(btn)
            self._rate_buttons[hz] = btn
        box.append(rate_box)

        # Lift-Off Distance (LOD)
        lod_lbl = Gtk.Label(label="LIFT-OFF DISTANCE (LOD)")
        lod_lbl.add_css_class("section-label")
        lod_lbl.set_xalign(0)
        box.append(lod_lbl)

        lod_box = Gtk.Box(spacing=8)
        lod_box.set_homogeneous(True)
        for mm, desc in ((1, "1 mm (Low)"), (2, "2 mm (High)")):
            btn = Gtk.Button(label=desc)
            btn.add_css_class("rate-btn")
            btn.connect("clicked", lambda _b, m=mm: self._on_lod_clicked(m))
            lod_box.append(btn)
            self._lod_buttons[mm] = btn
        box.append(lod_box)

        # Debounce Time
        deb_hdr = Gtk.Box()
        deb_lbl = Gtk.Label(label="CLICK DEBOUNCE TIME")
        deb_lbl.add_css_class("section-label")
        deb_lbl.set_xalign(0)
        deb_lbl.set_hexpand(True)
        self._debounce_val_lbl = Gtk.Label(label="3 ms")
        self._debounce_val_lbl.add_css_class("mono-chip")
        deb_hdr.append(deb_lbl)
        deb_hdr.append(self._debounce_val_lbl)
        box.append(deb_hdr)

        self._debounce_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 20, 1
        )
        self._debounce_scale.set_draw_value(False)
        self._debounce_scale.set_value(3)
        self._debounce_scale.connect("value-changed", self._on_debounce_changed)
        box.append(self._debounce_scale)

        # Scroll Wheel Debounce Time
        sc_hdr = Gtk.Box()
        sc_lbl = Gtk.Label(label="SCROLL WHEEL DEBOUNCE")
        sc_lbl.add_css_class("section-label")
        sc_lbl.set_xalign(0)
        sc_lbl.set_hexpand(True)
        self._scroll_deb_lbl = Gtk.Label(label="3 ms")
        self._scroll_deb_lbl.add_css_class("mono-chip")
        sc_hdr.append(sc_lbl)
        sc_hdr.append(self._scroll_deb_lbl)
        box.append(sc_hdr)

        self._scroll_deb_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 20, 1
        )
        self._scroll_deb_scale.set_draw_value(False)
        self._scroll_deb_scale.set_value(3)
        self._scroll_deb_scale.connect("value-changed", self._on_scroll_debounce_changed)
        box.append(self._scroll_deb_scale)

        # Sensor Angle Rotation
        ang_hdr = Gtk.Box()
        ang_lbl = Gtk.Label(label="SENSOR ANGLE ROTATION")
        ang_lbl.add_css_class("section-label")
        ang_lbl.set_xalign(0)
        ang_lbl.set_hexpand(True)
        self._angle_lbl = Gtk.Label(label="0°")
        self._angle_lbl.add_css_class("mono-chip")
        ang_hdr.append(ang_lbl)
        ang_hdr.append(self._angle_lbl)
        box.append(ang_hdr)

        self._angle_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, -30, 30, 1
        )
        self._angle_scale.set_draw_value(False)
        self._angle_scale.set_value(0)
        self._angle_scale.connect("value-changed", self._on_angle_changed)
        box.append(self._angle_scale)

        # Sensor Tuning Switches
        sensor_lbl = Gtk.Label(label="PAW3311 SENSOR TUNING")
        sensor_lbl.add_css_class("section-label")
        sensor_lbl.set_xalign(0)
        box.append(sensor_lbl)

        sensor_group = Adw.PreferencesGroup()

        self._sw_motion_sync = Adw.SwitchRow(
            title="Motion Sync",
            subtitle="Sync sensor frames with USB polling",
        )
        self._sw_motion_sync.connect("notify::active", self._on_motion_sync_toggled)
        sensor_group.add(self._sw_motion_sync)

        self._sw_angle_snap = Adw.SwitchRow(
            title="Angle Snapping",
            subtitle="Smooths near-straight horizontal/vertical lines",
        )
        self._sw_angle_snap.connect("notify::active", self._on_angle_snap_toggled)
        sensor_group.add(self._sw_angle_snap)

        self._sw_ripple = Adw.SwitchRow(
            title="Ripple Control",
            subtitle="Reduces high-DPI jitter at the cost of slight smoothing",
        )
        self._sw_ripple.connect("notify::active", self._on_ripple_toggled)
        sensor_group.add(self._sw_ripple)

        box.append(sensor_group)

        # Wireless Sleep Timeouts
        sleep_lbl = Gtk.Label(label="WIRELESS POWER SAVING")
        sleep_lbl.add_css_class("section-label")
        sleep_lbl.set_xalign(0)
        box.append(sleep_lbl)

        sleep_group = Adw.PreferencesGroup()
        sleep_labels = Gtk.StringList.new([_format_sleep(s) for s in SLEEP_PRESETS_SEC])

        self._row_sleep_24g = Adw.ComboRow(title="2.4GHz Sleep Timeout")
        self._row_sleep_24g.set_model(sleep_labels)
        self._row_sleep_24g.connect("notify::selected", self._on_sleep_24g_changed)
        sleep_group.add(self._row_sleep_24g)

        sleep_labels_bt = Gtk.StringList.new([_format_sleep(s) for s in SLEEP_PRESETS_SEC])
        self._row_sleep_bt = Adw.ComboRow(title="Bluetooth Sleep Timeout")
        self._row_sleep_bt.set_model(sleep_labels_bt)
        self._row_sleep_bt.connect("notify::selected", self._on_sleep_bt_changed)
        sleep_group.add(self._row_sleep_bt)

        box.append(sleep_group)

        return box

    # ------------------------------------------------------------------
    # State Sync & Background Hardware I/O
    # ------------------------------------------------------------------
    def _run_async(self, fn: Callable[[], object], on_done: Optional[Callable[[object], None]] = None) -> None:
        def worker() -> None:
            try:
                res = fn()
            except Exception as exc:
                res = exc
            if on_done:
                GLib.idle_add(on_done, res)

        threading.Thread(target=worker, daemon=True).start()

    def _toast(self, message: str) -> None:
        self._toast_overlay.add_toast(Adw.Toast(title=message, timeout=2))

    def _refresh_from_hardware(
        self, show_toast: bool = False, notify_hotplug: Optional[bool] = None
    ) -> None:
        def done(res: object) -> None:
            if isinstance(res, Exception):
                self._state.connected = False
                self._sync_ui_from_state()
                self._toast(f"HID read failed: {res}")
                return
            assert isinstance(res, MouseState)
            self._state = res
            self._baseline_state = res.clone()
            self._sync_ui_from_state()
            if notify_hotplug is not None and notify_hotplug != res.connected:
                if res.connected:
                    self._toast(f"Connected: {res.device_name} ({res.fw_version})")
                else:
                    self._toast("Fantech WG14E disconnected")
            elif show_toast:
                if res.connected:
                    self._toast(f"Synced WG14E ({res.active_stage.x} DPI · {res.polling_rate} Hz)")
                else:
                    self._toast("Mouse not detected (plug in 2.4GHz dongle or USB cable)")

        self._run_async(self._ctrl.read_state, done)

    def _update_dirty_controls(self) -> None:
        is_dirty = (
            self._baseline_state is not None
            and self._state.settings_signature() != self._baseline_state.settings_signature()
        )
        self._revert_btn.set_sensitive(is_dirty)
        self._dirty_badge.set_visible(is_dirty)

    def _on_revert_clicked(self, _btn: Gtk.Button) -> None:
        if self._baseline_state is None:
            return
        restored = self._baseline_state.clone()
        self._state = restored
        self._sync_ui_from_state()

        def done(res: object) -> None:
            if isinstance(res, Exception) or not res:
                self._toast("Failed to revert settings on mouse")
            else:
                self._toast("Reverted to previous hardware settings")

        self._run_async(lambda: self._ctrl.apply_state(restored), done)

    def _sync_ui_from_state(self) -> None:
        self._updating_ui = True
        st = self._state
        try:
            # Connection pill
            self._status_dot.remove_css_class("status-dot-on")
            self._status_dot.remove_css_class("status-dot-off")
            if st.connected:
                self._status_dot.add_css_class("status-dot-on")
                mode_labels = {"2.4g": "2.4G", "wired": "Wired", "bt": "Bluetooth"}
                mode_tag = mode_labels.get(st.connection_mode, "Connected")
                self._device_lbl.set_label(f"WG14E · {mode_tag} · {st.fw_version}")
            else:
                self._status_dot.add_css_class("status-dot-off")
                self._device_lbl.set_label("WG14E Disconnected")

            # Profile dropdown
            if 0 <= st.current_profile < PROFILE_COUNT:
                self._profile_dropdown.set_selected(st.current_profile)

            # Active DPI controls
            active = st.active_stage
            self._dpi_scale.set_value(active.x)
            self._dpi_y_scale.set_value(active.y)
            has_split_xy = active.x != active.y
            if has_split_xy:
                self._xy_switch.set_active(True)
            show_y = self._xy_switch.get_active() or has_split_xy
            self._y_dpi_box.set_visible(show_y)
            self._dpi_value_lbl.set_label(
                f"X: {active.x:,} DPI" if show_y else f"{active.x:,} DPI"
            )
            self._dpi_y_lbl.set_label(f"Y: {active.y:,} DPI")
            self._add_stage_btn.set_sensitive(len(st.dpi_stages) < MAX_DPI_STAGES)
            self._remove_stage_btn.set_sensitive(len(st.dpi_stages) > 1)

            # Highlight active swatch
            cur_hex = active.color_hex.upper()
            for hex_col, btn in self._swatch_buttons:
                btn.remove_css_class("active-swatch")
                if hex_col == cur_hex:
                    btn.add_css_class("active-swatch")

            # Update dynamic CSS only when stage colors actually change
            css_sig = tuple(s.color_hex.upper() for s in st.dpi_stages)
            if css_sig != self._last_css_signature:
                css_rules = [
                    f".swatch-c-{i} {{ background-color: {hex_col}; }}"
                    for i, (hex_col, _name) in enumerate(STAGE_COLOR_PALETTE)
                ]
                for idx, stage in enumerate(st.dpi_stages):
                    css_rules.append(
                        f".stage-dot-{idx} {{ background-color: {stage.color_hex}; border-radius: 999px; }}"
                    )
                self._dynamic_css.load_from_string("\n".join(css_rules))
                self._last_css_signature = css_sig

            # Rebuild stage rows only if stage count changed; otherwise update in-place
            if len(self._stage_rows) != len(st.dpi_stages):
                child = self._stages_list_box.get_first_child()
                while child is not None:
                    nxt = child.get_next_sibling()
                    self._stages_list_box.remove(child)
                    child = nxt
                self._stage_rows = []

                for idx, stage in enumerate(st.dpi_stages):
                    btn = Gtk.Button()
                    btn.add_css_class("stage-row-btn")

                    row = Gtk.Box(spacing=10)
                    dot = Gtk.Box()
                    dot.set_size_request(14, 14)
                    dot.set_valign(Gtk.Align.CENTER)
                    dot.add_css_class(f"stage-dot-{idx}")

                    title = Gtk.Label(label=f"Stage {idx + 1}")
                    title.set_xalign(0)
                    title.set_hexpand(True)

                    val = Gtk.Label(label=f"{stage.x:,} DPI")
                    val.add_css_class("mono-chip")

                    row.append(dot)
                    row.append(title)
                    row.append(val)
                    btn.set_child(row)
                    btn.connect("clicked", lambda _b, i=idx: self._on_stage_selected(i))
                    self._stages_list_box.append(btn)
                    self._stage_rows.append((btn, val))

            for idx, (btn, val_lbl) in enumerate(self._stage_rows):
                stage = st.dpi_stages[idx]
                lbl_txt = (
                    f"{stage.x:,} × {stage.y:,}" if stage.x != stage.y else f"{stage.x:,} DPI"
                )
                val_lbl.set_label(lbl_txt)
                if idx == st.current_dpi_index:
                    btn.add_css_class("active-stage")
                else:
                    btn.remove_css_class("active-stage")

            # Polling rate buttons
            for hz, btn in self._rate_buttons.items():
                btn.remove_css_class("active-rate")
                if hz == st.polling_rate:
                    btn.add_css_class("active-rate")

            # LOD buttons
            for mm, btn in self._lod_buttons.items():
                btn.remove_css_class("active-rate")
                if mm == st.lod_mm:
                    btn.add_css_class("active-rate")

            # Debounce, Scroll Debounce, Sensor Angle & Sensor switches
            self._debounce_scale.set_value(st.debounce_ms)
            self._debounce_val_lbl.set_label(f"{st.debounce_ms} ms")
            self._scroll_deb_scale.set_value(st.scroll_debounce_ms)
            self._scroll_deb_lbl.set_label(f"{st.scroll_debounce_ms} ms")
            self._angle_scale.set_value(st.sensor_angle)
            self._angle_lbl.set_label(f"{st.sensor_angle:+d}°" if st.sensor_angle else "0°")
            self._sw_motion_sync.set_active(st.motion_sync)
            self._sw_angle_snap.set_active(st.angle_snapping)
            self._sw_ripple.set_active(st.ripple_control)

            # Sleep combos
            self._row_sleep_24g.set_selected(self._nearest_sleep_index(st.sleep_24g_sec))
            self._row_sleep_bt.set_selected(self._nearest_sleep_index(st.sleep_bt_sec))

            # Button mapping combos
            code_to_idx = {code: i for i, (_name, code) in enumerate(BUTTON_ACTIONS)}
            for slot, row in self._button_rows.items():
                if slot < len(st.button_codes):
                    code = st.button_codes[slot]
                    idx = code_to_idx.get(code)
                    default_sub = BUTTON_SLOTS[slot][2]
                    if idx is not None:
                        row.set_selected(idx)
                        row.set_subtitle(default_sub)
                    else:
                        row.set_subtitle(f"Active: {describe_button_code(code)}")

            # Footer telemetry chips
            self._chip_fw.set_label(f"FW {st.fw_version}")
            self._chip_perf.set_label(
                f"{st.polling_rate} Hz · {st.debounce_ms} ms · {st.lod_mm} mm LOD"
            )
            if st.battery_percent is not None:
                self._chip_battery.set_label(f"Battery {st.battery_percent}% · {st.battery_source}")
            else:
                self._chip_battery.set_label(f"{st.battery_source} · LED Indicator")

            # Visualizer
            self._visualizer.update_visual(
                connected=st.connected,
                dpi=active.x,
                stage_index=st.current_dpi_index,
                stage_count=len(st.dpi_stages),
                polling_rate=st.polling_rate,
                led_hex=active.color_hex,
            )
            self._update_dirty_controls()
        finally:
            self._updating_ui = False

    @staticmethod
    def _nearest_sleep_index(sec: int) -> int:
        best_idx = 0
        best_diff = abs(SLEEP_PRESETS_SEC[0] - sec)
        for i, preset in enumerate(SLEEP_PRESETS_SEC):
            d = abs(preset - sec)
            if d < best_diff:
                best_diff = d
                best_idx = i
        return best_idx

    # ------------------------------------------------------------------
    # User Interaction Handlers
    # ------------------------------------------------------------------
    def _step_stage(self, delta: int) -> None:
        if not self._state.dpi_stages:
            return
        new_idx = (self._state.current_dpi_index + delta) % len(self._state.dpi_stages)
        self._on_stage_selected(new_idx)

    def _on_stage_selected(self, idx: int) -> None:
        if self._updating_ui:
            return
        self._state.current_dpi_index = idx
        self._sync_ui_from_state()
        self._push_dpi_to_hardware()

    def _set_active_dpi_value(self, dpi: int) -> None:
        dpi = max(MIN_DPI, min(int(dpi), MAX_DPI))
        self._state.active_stage.x = dpi
        self._state.active_stage.y = dpi
        self._sync_ui_from_state()
        self._push_dpi_to_hardware()

    def _on_profile_changed(self, dropdown: Gtk.DropDown, _param: object) -> None:
        if self._updating_ui:
            return
        prof = dropdown.get_selected()
        if prof == self._state.current_profile:
            return

        def done(res: object) -> None:
            if isinstance(res, Exception) or not res:
                self._toast("Failed to switch onboard profile")
            else:
                self._refresh_from_hardware(show_toast=True)

        self._run_async(lambda: self._ctrl.set_profile(prof), done)

    def _on_xy_toggled(self, switch: Gtk.Switch, _param: object) -> None:
        if self._updating_ui:
            return
        split = switch.get_active()
        self._y_dpi_box.set_visible(split)
        if not split:
            self._state.active_stage.y = self._state.active_stage.x
            self._sync_ui_from_state()
            self._push_dpi_to_hardware()
        else:
            self._sync_ui_from_state()

    def _on_dpi_y_slider_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_ui:
            return
        raw = int(round(scale.get_value() / DPI_STEP) * DPI_STEP)
        dpi_y = max(MIN_DPI, min(raw, MAX_DPI))
        self._state.active_stage.y = dpi_y
        self._dpi_y_lbl.set_label(f"Y: {dpi_y:,} DPI")
        if self._dpi_debounce_id is not None:
            GLib.source_remove(self._dpi_debounce_id)
        self._dpi_debounce_id = GLib.timeout_add(160, self._flush_dpi_slider)

    def _on_add_stage_clicked(self, _btn: Gtk.Button) -> None:
        if len(self._state.dpi_stages) >= MAX_DPI_STAGES:
            return
        palette_hex = STAGE_COLOR_PALETTE[len(self._state.dpi_stages) % len(STAGE_COLOR_PALETTE)][0]
        last_dpi = self._state.dpi_stages[-1].x if self._state.dpi_stages else 800
        new_dpi = min(MAX_DPI, last_dpi + 800)
        self._state.dpi_stages.append(DpiStage(x=new_dpi, y=new_dpi, color_hex=palette_hex))
        self._state.current_dpi_index = len(self._state.dpi_stages) - 1
        self._sync_ui_from_state()
        self._push_dpi_to_hardware()

    def _on_remove_stage_clicked(self, _btn: Gtk.Button) -> None:
        if len(self._state.dpi_stages) <= 1:
            return
        idx = self._state.current_dpi_index
        self._state.dpi_stages.pop(idx)
        self._state.current_dpi_index = max(0, min(idx, len(self._state.dpi_stages) - 1))
        self._sync_ui_from_state()
        self._push_dpi_to_hardware()

    def _on_dpi_slider_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_ui:
            return
        raw = int(round(scale.get_value() / DPI_STEP) * DPI_STEP)
        dpi = max(MIN_DPI, min(raw, MAX_DPI))
        self._state.active_stage.x = dpi
        if not self._xy_switch.get_active():
            self._state.active_stage.y = dpi
        self._dpi_value_lbl.set_label(
            f"X: {dpi:,} DPI" if self._xy_switch.get_active() else f"{dpi:,} DPI"
        )
        self._visualizer.update_visual(
            connected=self._state.connected,
            dpi=dpi,
            stage_index=self._state.current_dpi_index,
            stage_count=len(self._state.dpi_stages),
            polling_rate=self._state.polling_rate,
            led_hex=self._state.active_stage.color_hex,
        )
        if self._dpi_debounce_id is not None:
            GLib.source_remove(self._dpi_debounce_id)
        self._dpi_debounce_id = GLib.timeout_add(160, self._flush_dpi_slider)

    def _flush_dpi_slider(self) -> bool:
        self._dpi_debounce_id = None
        self._sync_ui_from_state()
        self._push_dpi_to_hardware()
        return False

    def _on_stage_color_picked(self, hex_col: str) -> None:
        if self._updating_ui:
            return
        self._state.active_stage.color_hex = hex_col
        self._sync_ui_from_state()
        self._push_dpi_to_hardware()

    def _push_dpi_to_hardware(self) -> None:
        st_snapshot = self._state

        def done(res: object) -> None:
            if isinstance(res, Exception) or not res:
                self._toast("Failed to write DPI to mouse")

        self._run_async(lambda: self._ctrl.set_dpi(st_snapshot), done)

    def _on_polling_rate_clicked(self, hz: int) -> None:
        if self._updating_ui:
            return
        self._state.polling_rate = hz
        self._sync_ui_from_state()

        def done(res: object) -> None:
            if isinstance(res, Exception) or not res:
                self._toast("Failed to set polling rate")
            else:
                self._toast(f"Polling rate set to {hz} Hz")

        self._run_async(lambda: self._ctrl.set_polling_rate(hz), done)

    def _on_lod_clicked(self, mm: int) -> None:
        if self._updating_ui:
            return
        self._state.lod_mm = mm
        self._sync_ui_from_state()

        def done(res: object) -> None:
            if isinstance(res, Exception) or not res:
                self._toast("Failed to set Lift-Off Distance")
            else:
                self._toast(f"Lift-Off Distance set to {mm} mm")

        self._run_async(lambda: self._ctrl.set_lod(mm), done)

    def _on_debounce_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_ui:
            return
        ms = int(round(scale.get_value()))
        self._state.debounce_ms = ms
        self._debounce_val_lbl.set_label(f"{ms} ms")
        if self._debounce_slider_timer is not None:
            GLib.source_remove(self._debounce_slider_timer)
        self._debounce_slider_timer = GLib.timeout_add(160, self._flush_debounce)

    def _flush_debounce(self) -> bool:
        self._debounce_slider_timer = None
        ms = self._state.debounce_ms
        self._sync_ui_from_state()
        self._run_async(lambda: self._ctrl.set_debounce(ms))
        return False

    def _on_scroll_debounce_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_ui:
            return
        ms = int(round(scale.get_value()))
        self._state.scroll_debounce_ms = ms
        self._scroll_deb_lbl.set_label(f"{ms} ms")
        if self._scroll_debounce_timer is not None:
            GLib.source_remove(self._scroll_debounce_timer)
        self._scroll_debounce_timer = GLib.timeout_add(160, self._flush_scroll_debounce)

    def _flush_scroll_debounce(self) -> bool:
        self._scroll_debounce_timer = None
        ms = self._state.scroll_debounce_ms
        self._sync_ui_from_state()
        self._run_async(lambda: self._ctrl.set_scroll_debounce(ms))
        return False

    def _on_angle_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_ui:
            return
        deg = int(round(scale.get_value()))
        self._state.sensor_angle = deg
        self._angle_lbl.set_label(f"{deg:+d}°" if deg else "0°")
        if self._angle_slider_timer is not None:
            GLib.source_remove(self._angle_slider_timer)
        self._angle_slider_timer = GLib.timeout_add(160, self._flush_angle)

    def _flush_angle(self) -> bool:
        self._angle_slider_timer = None
        deg = self._state.sensor_angle
        self._sync_ui_from_state()
        self._run_async(lambda: self._ctrl.set_sensor_angle(deg))
        return False

    def _on_open_shortcut_dialog(self, _btn: Gtk.Button) -> None:
        dlg = ShortcutRecorderDialog(self._apply_custom_button_code)
        dlg.present(self)

    def _on_open_macro_dialog(self, _btn: Gtk.Button) -> None:
        dlg = MacroStudioDialog(self._apply_recorded_macro)
        dlg.present(self)

    def _apply_custom_button_code(
        self, slot: int, code: tuple[int, int, int, int]
    ) -> None:
        left_click_code = (1, 0, 240, 0)
        if slot == 0 and code != left_click_code:
            other_has_left = any(
                c == left_click_code
                for i, c in enumerate(self._state.button_codes)
                if i != slot
            )
            if not other_has_left:
                self._toast("Keep at least one button mapped to Left Click")
                return
        self._state.button_codes[slot] = code
        self._sync_ui_from_state()

        def done(res: object) -> None:
            if isinstance(res, Exception) or not res:
                self._toast("Failed to write custom shortcut")
            else:
                self._toast(f"{BUTTON_SLOTS[slot][1]} → {describe_button_code(code)}")

        self._run_async(lambda: self._ctrl.set_button(slot, code), done)

    def _apply_recorded_macro(
        self,
        slot: int,
        macro_id: int,
        mode: int,
        repeat_count: int,
        steps: List[MacroStep],
    ) -> None:
        macro_code = (9, mode, macro_id, 0)
        self._state.button_codes[slot] = macro_code
        self._sync_ui_from_state()

        def upload_and_bind() -> bool:
            ok1 = self._ctrl.set_macro(macro_id, steps, repeat_count=repeat_count)
            ok2 = self._ctrl.set_button(slot, macro_code)
            return ok1 and ok2

        def done(res: object) -> None:
            if isinstance(res, Exception) or not res:
                self._toast("Failed to upload macro to mouse")
            else:
                self._toast(f"Uploaded Macro #{macro_id + 1} → {BUTTON_SLOTS[slot][1]}")

        self._run_async(upload_and_bind, done)

    def _on_motion_sync_toggled(self, row: Adw.SwitchRow, _param: object) -> None:
        if self._updating_ui:
            return
        val = row.get_active()
        self._state.motion_sync = val
        self._update_dirty_controls()
        self._run_async(lambda: self._ctrl.set_motion_sync(val))

    def _on_angle_snap_toggled(self, row: Adw.SwitchRow, _param: object) -> None:
        if self._updating_ui:
            return
        val = row.get_active()
        self._state.angle_snapping = val
        self._update_dirty_controls()
        self._run_async(lambda: self._ctrl.set_angle_snapping(val))

    def _on_ripple_toggled(self, row: Adw.SwitchRow, _param: object) -> None:
        if self._updating_ui:
            return
        val = row.get_active()
        self._state.ripple_control = val
        self._update_dirty_controls()
        self._run_async(lambda: self._ctrl.set_ripple_control(val))

    def _on_sleep_24g_changed(self, row: Adw.ComboRow, _param: object) -> None:
        if self._updating_ui:
            return
        sec = SLEEP_PRESETS_SEC[row.get_selected()]
        self._state.sleep_24g_sec = sec
        self._update_dirty_controls()
        self._run_async(lambda: self._ctrl.set_sleep_24g(sec))

    def _on_sleep_bt_changed(self, row: Adw.ComboRow, _param: object) -> None:
        if self._updating_ui:
            return
        sec = SLEEP_PRESETS_SEC[row.get_selected()]
        self._state.sleep_bt_sec = sec
        self._update_dirty_controls()
        self._run_async(lambda: self._ctrl.set_sleep_bt(sec))

    def _on_button_action_changed(
        self, row: Adw.ComboRow, _param: object, slot: int
    ) -> None:
        if self._updating_ui:
            return
        sel = row.get_selected()
        if sel < 0 or sel >= len(BUTTON_ACTIONS):
            return
        label, new_code = BUTTON_ACTIONS[sel]
        left_click_code = (1, 0, 240, 0)
        # Safety guard: ensure at least one button remains mapped to Left Click
        if slot == 0 and new_code != left_click_code:
            other_has_left = any(
                c == left_click_code
                for i, c in enumerate(self._state.button_codes)
                if i != slot
            )
            if not other_has_left:
                self._toast("Keep at least one button mapped to Left Click")
                self._sync_ui_from_state()
                return

        self._state.button_codes[slot] = new_code
        self._update_dirty_controls()

        def done(res: object) -> None:
            if isinstance(res, Exception) or not res:
                self._toast("Failed to update button mapping")
            else:
                self._toast(f"{BUTTON_SLOTS[slot][1]} → {label}")

        self._run_async(lambda: self._ctrl.set_button(slot, new_code), done)

    def _on_open_web_driver(self, _action: Gio.SimpleAction, _param: object) -> None:
        Gtk.UriLauncher.new("https://qmk.top/").launch(self, None, None)

    def _on_factory_reset_clicked(
        self, _action: Optional[Gio.SimpleAction], _param: Optional[object]
    ) -> None:
        dialog = Adw.AlertDialog(
            heading="Factory Reset Fantech WG14E?",
            body="This restores all onboard DPI stages, polling rate, and sensor settings to factory defaults.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("reset", "Reset")
        dialog.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def on_resp(_dlg: Adw.AlertDialog, resp: str) -> None:
            if resp == "reset":
                self._run_async(
                    self._ctrl.factory_reset,
                    lambda _r: self._refresh_from_hardware(show_toast=True),
                )

        dialog.connect("response", on_resp)
        dialog.present(self)


class FantechMouseApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID)

    def do_activate(self) -> None:
        style_mgr = Adw.StyleManager.get_default()
        style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)

        css = Gtk.CssProvider()
        css.load_from_string(STUDIO_CSS)
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        win = self.props.active_window
        if not win:
            win = FantechMouseWindow(self)
        win.present()


def main() -> int:
    app = FantechMouseApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
