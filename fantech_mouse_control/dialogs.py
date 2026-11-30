"""Native Libadwaita dialogs for Custom Shortcuts and Macro Recording."""

from __future__ import annotations

import time
from typing import Callable, List, Optional, Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk  # noqa: E402

from fantech_mouse_control.controller import (  # noqa: E402
    BUTTON_SLOTS,
    HID_CODE_TO_NAME,
    HID_KEY_NAME_TO_CODE,
    HID_MOD_ALT,
    HID_MOD_CTRL,
    HID_MOD_SHIFT,
    HID_MOD_SUPER,
    MacroStep,
    describe_button_code,
)

_MODIFIER_KEYVALS = {
    Gdk.KEY_Control_L,
    Gdk.KEY_Control_R,
    Gdk.KEY_Shift_L,
    Gdk.KEY_Shift_R,
    Gdk.KEY_Alt_L,
    Gdk.KEY_Alt_R,
    Gdk.KEY_Super_L,
    Gdk.KEY_Super_R,
    Gdk.KEY_Meta_L,
    Gdk.KEY_Meta_R,
}


def gdk_keyval_to_hid(keyval: int) -> Optional[int]:
    name = Gdk.keyval_name(keyval)
    if not name:
        return None
    if len(name) == 1 and name.isalpha():
        return HID_KEY_NAME_TO_CODE.get(name.upper())
    return HID_KEY_NAME_TO_CODE.get(name)


def gdk_modifiers_to_hid(state: Gdk.ModifierType) -> List[int]:
    mods: List[int] = []
    if state & Gdk.ModifierType.CONTROL_MASK:
        mods.append(HID_MOD_CTRL)
    if state & Gdk.ModifierType.SHIFT_MASK:
        mods.append(HID_MOD_SHIFT)
    if state & Gdk.ModifierType.ALT_MASK:
        mods.append(HID_MOD_ALT)
    if state & Gdk.ModifierType.SUPER_MASK:
        mods.append(HID_MOD_SUPER)
    return mods


class ShortcutRecorderDialog(Adw.Dialog):
    """Capture any keyboard key or modifier combo and bind it to a mouse button."""

    def __init__(
        self,
        on_apply: Callable[[int, Tuple[int, int, int, int]], None],
        default_slot: int = 3,
    ) -> None:
        super().__init__(title="Custom Keyboard Shortcut")
        self.set_content_width(420)
        self.set_content_height(310)
        self._on_apply = on_apply
        self._captured_code: Optional[Tuple[int, int, int, int]] = None

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        tv.add_top_bar(hb)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        body.set_margin_top(16)
        body.set_margin_bottom(18)
        body.set_margin_start(18)
        body.set_margin_end(18)

        group = Adw.PreferencesGroup()
        self._slot_row = Adw.ComboRow(title="Target Mouse Button")
        self._slot_row.set_model(
            Gtk.StringList.new([f"{title} ({sub})" for _s, title, sub in BUTTON_SLOTS])
        )
        self._slot_row.set_selected(default_slot)
        group.add(self._slot_row)
        body.append(group)

        prompt_lbl = Gtk.Label(
            label="Press any key or combination (e.g. Ctrl+Shift+T, Alt+Tab, F5):"
        )
        prompt_lbl.set_wrap(True)
        prompt_lbl.set_xalign(0)
        prompt_lbl.add_css_class("dim-label")
        body.append(prompt_lbl)

        self._preview_lbl = Gtk.Label(label="Waiting for key press…")
        self._preview_lbl.add_css_class("mono-chip")
        self._preview_lbl.set_margin_top(4)
        self._preview_lbl.set_margin_bottom(4)
        body.append(self._preview_lbl)

        btn_row = Gtk.Box(spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        btn_row.set_vexpand(True)
        btn_row.set_valign(Gtk.Align.END)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda *_: self.close())

        self._apply_btn = Gtk.Button(label="Bind Shortcut")
        self._apply_btn.add_css_class("suggested-action")
        self._apply_btn.set_sensitive(False)
        self._apply_btn.connect("clicked", self._on_save)

        btn_row.append(cancel_btn)
        btn_row.append(self._apply_btn)
        body.append(btn_row)

        tv.set_content(body)
        self.set_child(tv)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if keyval in _MODIFIER_KEYVALS:
            return True
        hid = gdk_keyval_to_hid(keyval)
        if hid is None:
            return False

        mods = gdk_modifiers_to_hid(state)
        keys = (mods[:2] + [hid])[:3]
        while len(keys) < 3:
            keys.insert(0, 0)
        code = (0, keys[0], keys[1], keys[2])
        self._captured_code = code
        self._preview_lbl.set_label(describe_button_code(code))
        self._apply_btn.set_sensitive(True)
        return True

    def _on_save(self, _btn: Gtk.Button) -> None:
        if self._captured_code is None:
            return
        slot = self._slot_row.get_selected()
        self._on_apply(slot, self._captured_code)
        self.close()


class MacroStudioDialog(Adw.Dialog):
    """Record multi-step keystroke macros and upload them to WG14E onboard memory."""

    def __init__(
        self,
        on_upload: Callable[[int, int, int, int, List[MacroStep]], None],
        default_slot: int = 3,
    ) -> None:
        super().__init__(title="Macro Studio")
        self.set_content_width(480)
        self.set_content_height(520)
        self._on_upload = on_upload
        self._recording = False
        self._last_ts: float = 0.0
        self._steps: List[MacroStep] = []

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        tv.add_top_bar(hb)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.set_margin_top(14)
        body.set_margin_bottom(16)
        body.set_margin_start(16)
        body.set_margin_end(16)

        # Target button, macro slot, repeat mode
        cfg = Adw.PreferencesGroup()

        self._btn_row = Adw.ComboRow(title="Bind to Mouse Button")
        self._btn_row.set_model(
            Gtk.StringList.new([f"{title} ({sub})" for _s, title, sub in BUTTON_SLOTS])
        )
        self._btn_row.set_selected(default_slot)
        cfg.add(self._btn_row)

        self._macro_id_row = Adw.ComboRow(title="Onboard Macro Slot")
        self._macro_id_row.set_model(
            Gtk.StringList.new([f"Macro #{i + 1}" for i in range(8)])
        )
        cfg.add(self._macro_id_row)

        self._mode_row = Adw.ComboRow(title="Playback Mode")
        self._mode_row.set_model(
            Gtk.StringList.new(["Run Once / Repeat N Times", "Toggle On / Off", "Repeat While Held"])
        )
        cfg.add(self._mode_row)

        self._repeat_row = Adw.SpinRow.new_with_range(1, 99, 1)
        self._repeat_row.set_title("Repeat Count")
        self._repeat_row.set_value(1)
        cfg.add(self._repeat_row)

        body.append(cfg)

        # Recorder toolbar
        rec_bar = Gtk.Box(spacing=8)
        self._rec_btn = Gtk.ToggleButton(label="● Start Recording")
        self._rec_btn.add_css_class("destructive-action")
        self._rec_btn.connect("toggled", self._on_record_toggled)

        clear_btn = Gtk.Button(label="Clear")
        clear_btn.connect("clicked", self._on_clear)

        self._count_lbl = Gtk.Label(label="0 events")
        self._count_lbl.add_css_class("mono-chip")
        self._count_lbl.set_hexpand(True)
        self._count_lbl.set_halign(Gtk.Align.END)

        rec_bar.append(self._rec_btn)
        rec_bar.append(clear_btn)
        rec_bar.append(self._count_lbl)
        body.append(rec_bar)

        # Recorded steps preview list
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_min_content_height(130)
        self._list_box = Gtk.ListBox()
        self._list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self._list_box.add_css_class("boxed-list")
        scroll.set_child(self._list_box)
        body.append(scroll)

        # Footer buttons
        footer = Gtk.Box(spacing=8)
        footer.set_halign(Gtk.Align.END)
        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda *_: self.close())

        self._save_btn = Gtk.Button(label="Upload & Bind Macro")
        self._save_btn.add_css_class("suggested-action")
        self._save_btn.set_sensitive(False)
        self._save_btn.connect("clicked", self._on_save)

        footer.append(cancel_btn)
        footer.append(self._save_btn)
        body.append(footer)

        tv.set_content(body)
        self.set_child(tv)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_event, True)
        key_ctrl.connect("key-released", self._on_key_event, False)
        self.add_controller(key_ctrl)

    def _on_record_toggled(self, btn: Gtk.ToggleButton) -> None:
        self._recording = btn.get_active()
        if self._recording:
            self._last_ts = time.monotonic()
            btn.set_label("■ Stop Recording")
        else:
            btn.set_label("● Start Recording")

    def _on_clear(self, _btn: Gtk.Button) -> None:
        self._steps.clear()
        self._rebuild_list()

    def _on_key_event(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
        is_down: bool,
    ) -> bool:
        if not self._recording:
            return False
        hid = gdk_keyval_to_hid(keyval)
        if hid is None:
            if keyval in (Gdk.KEY_Control_L, Gdk.KEY_Control_R):
                hid = HID_MOD_CTRL
            elif keyval in (Gdk.KEY_Shift_L, Gdk.KEY_Shift_R):
                hid = HID_MOD_SHIFT
            elif keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R):
                hid = HID_MOD_ALT
            elif keyval in (Gdk.KEY_Super_L, Gdk.KEY_Super_R):
                hid = HID_MOD_SUPER
            else:
                return False

        now = time.monotonic()
        delay_ms = max(10, min(int((now - self._last_ts) * 1000), 5000))
        self._last_ts = now

        if self._steps:
            self._steps[-1].delay_ms = delay_ms
        self._steps.append(MacroStep(hid_code=hid, is_down=is_down, delay_ms=25))
        self._rebuild_list()
        return True

    def _rebuild_list(self) -> None:
        child = self._list_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._list_box.remove(child)
            child = nxt

        for idx, st in enumerate(self._steps):
            key_name = HID_CODE_TO_NAME.get(st.hid_code, f"Key 0x{st.hid_code:02X}")
            arrow = "↓ Press" if st.is_down else "↑ Release"
            row = Adw.ActionRow(
                title=f"{idx + 1}. {key_name}  ({arrow})",
                subtitle=f"Wait {st.delay_ms} ms",
            )
            self._list_box.append(row)

        self._count_lbl.set_label(f"{len(self._steps)} events")
        self._save_btn.set_sensitive(len(self._steps) >= 2)

    def _on_save(self, _btn: Gtk.Button) -> None:
        if len(self._steps) < 2:
            return
        self._rec_btn.set_active(False)
        slot = self._btn_row.get_selected()
        macro_id = self._macro_id_row.get_selected()
        mode = self._mode_row.get_selected()
        repeat_count = int(self._repeat_row.get_value())
        self._on_upload(slot, macro_id, mode, repeat_count, list(self._steps))
        self.close()
