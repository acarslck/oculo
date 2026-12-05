"""Global Hotkey Manager for Oculo (gazerig).
Provides in-game hotkey detection via Windows GetAsyncKeyState
which bypasses game DirectInput/exclusive fullscreen hooks and elevated process boundaries.
Supports key combinations, wheel buttons, interactive capture, and 100 Hz polling.
"""

import ctypes
import re
import threading
import time
from typing import Callable, Dict, Optional, Tuple


_WHEEL_BINDING_RE = re.compile(r"^Direksiyon (\d+) - Tuş (\d+)$", re.IGNORECASE)
_JOY_RETURNBUTTONS = 0x80
_JOY_BUTTON_COUNT = 32
_MAPVK_VK_TO_VSC = 0
_TU_NO_STATE_CHANGE = 0x4


class _JoyInfoEx(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("dwXpos", ctypes.c_uint32),
        ("dwYpos", ctypes.c_uint32),
        ("dwZpos", ctypes.c_uint32),
        ("dwRpos", ctypes.c_uint32),
        ("dwUpos", ctypes.c_uint32),
        ("dwVpos", ctypes.c_uint32),
        ("dwButtons", ctypes.c_uint32),
        ("dwButtonNumber", ctypes.c_uint32),
        ("dwPOV", ctypes.c_uint32),
        ("dwReserved1", ctypes.c_uint32),
        ("dwReserved2", ctypes.c_uint32),
    ]


def _parse_wheel_binding(binding: str) -> Optional[Tuple[int, int]]:
    """Returns the zero-based joystick and button indexes for a wheel binding."""
    match = _WHEEL_BINDING_RE.fullmatch(binding.strip())
    if not match:
        return None
    device_index, button_index = int(match.group(1)) - 1, int(match.group(2)) - 1
    if device_index < 0 or button_index < 0 or button_index >= _JOY_BUTTON_COUNT:
        return None
    return device_index, button_index


def _wheel_binding_name(device_index: int, button_index: int) -> str:
    return f"Direksiyon {device_index + 1} - Tuş {button_index + 1}"


# Comprehensive mapping of user-friendly key names to Windows Virtual Key (VK) codes
SUPPORTED_KEYS: Dict[str, int] = {
    # Function Keys
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "F5": 0x74,
    "F6": 0x75,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
    "F13": 0x7C,
    "F14": 0x7D,
    "F15": 0x7E,
    "F16": 0x7F,
    "F17": 0x80,
    "F18": 0x81,
    "F19": 0x82,
    "F20": 0x83,
    "F21": 0x84,
    "F22": 0x85,
    "F23": 0x86,
    "F24": 0x87,
    # Navigation & System Keys
    "Esc": 0x1B,
    "Enter": 0x0D,
    "Backspace": 0x08,
    "End": 0x23,
    "Home": 0x24,
    "Insert": 0x2D,
    "Delete": 0x2E,
    "Left": 0x25,
    "Up": 0x26,
    "Right": 0x27,
    "Down": 0x28,
    "Page Up": 0x21,
    "Page Down": 0x22,
    "Pause": 0x13,
    "Scroll Lock": 0x91,
    "Print Screen": 0x2C,
    "Num Lock": 0x90,
    # Numeric Keypad
    "Num 0": 0x60,
    "Num 1": 0x61,
    "Num 2": 0x62,
    "Num 3": 0x63,
    "Num 4": 0x64,
    "Num 5": 0x65,
    "Num 6": 0x66,
    "Num 7": 0x67,
    "Num 8": 0x68,
    "Num 9": 0x69,
    "Num *": 0x6A,
    "Num +": 0x6B,
    "Num -": 0x6D,
    "Num .": 0x6E,
    "Num /": 0x6F,
    # Common Keyboard Keys
    "C": 0x43,
    "X": 0x58,
    "Z": 0x5A,
    "V": 0x56,
    "B": 0x42,
    "R": 0x52,
    "T": 0x54,
    ".": 0xBE,
    "Space": 0x20,
    "Tab": 0x09,
    "Caps Lock": 0x14,
    # Mouse Buttons
    "Mouse 3 (Orta)": 0x04,
    "Mouse 4 (Yan 1)": 0x05,
    "Mouse 5 (Yan 2)": 0x06,
}

SUPPORTED_KEYS.update({str(number): 0x30 + number for number in range(10)})
SUPPORTED_KEYS.update({
    chr(code): code for code in range(ord("A"), ord("Z") + 1)
})
SUPPORTED_KEYS.update({
    ";": 0xBA,
    "=": 0xBB,
    ",": 0xBC,
    "-": 0xBD,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
    "OEM 8": 0xDF,
    "OEM 102": 0xE2,
})

_MODIFIER_ORDER = ("Ctrl", "Alt", "Shift")
_MODIFIER_ALIASES = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
}
_MODIFIER_VKS = {
    "Ctrl": (0x11, 0xA2, 0xA3),
    "Alt": (0x12, 0xA4, 0xA5),
    "Shift": (0x10, 0xA0, 0xA1),
}


def _parse_modifiers(value: str) -> Optional[Tuple[str, ...]]:
    if not value.strip():
        return ()

    modifiers = set()
    for part in value.split("+"):
        modifier = _MODIFIER_ALIASES.get(part.strip().casefold())
        if modifier is None or modifier in modifiers:
            return None
        modifiers.add(modifier)
    return tuple(name for name in _MODIFIER_ORDER if name in modifiers)


def _parse_hotkey_binding(binding: str) -> Optional[Tuple[Tuple[str, ...], str]]:
    """Returns normalized modifiers and the main key or wheel button."""
    value = binding.strip()
    if _parse_wheel_binding(value):
        return (), value
    if len(value) == 1:
        return (), _canonical_character(value)
    for key_name in SUPPORTED_KEYS:
        if value.casefold() == key_name.casefold():
            return (), _canonical_character(key_name)

        suffix = "+" + key_name
        if value.casefold().endswith(suffix.casefold()):
            modifiers = _parse_modifiers(value[:-len(suffix)])
            if modifiers is not None and modifiers:
                return modifiers, _canonical_character(key_name)

    if value.endswith("++"):
        modifiers = _parse_modifiers(value[:-2])
        if modifiers is not None and modifiers:
            return modifiers, "+"

    separator = value.rfind("+")
    if separator >= 0:
        wheel_name = value[separator + 1:].strip()
        if _parse_wheel_binding(wheel_name):
            modifiers = _parse_modifiers(value[:separator])
            if modifiers is not None and modifiers:
                return modifiers, wheel_name
        if len(wheel_name) == 1:
            modifiers = _parse_modifiers(value[:separator])
            if modifiers is not None and modifiers:
                return modifiers, _canonical_character(wheel_name)

    return None


def _canonical_character(value: str) -> str:
    normalized = value.casefold()
    return normalized if len(normalized) == 1 else value


def _is_character_vk(vk: int) -> bool:
    return (
        0x30 <= vk <= 0x39
        or 0x41 <= vk <= 0x5A
        or 0x60 <= vk <= 0x6F
        or 0xBA <= vk <= 0xC0
        or 0xDB <= vk <= 0xE2
    )


def _format_hotkey_binding(modifiers: Tuple[str, ...], key_name: str) -> str:
    return "+".join((*modifiers, key_name))


def key_name_to_vk(key_name: str, default_vk: int = 0x78) -> int:
    """Converts a human-readable key string to Windows VK code."""
    parsed = _parse_hotkey_binding(key_name)
    if parsed is None:
        return default_vk
    _, main_key = parsed
    for name, vk in SUPPORTED_KEYS.items():
        if name.casefold() == main_key.casefold():
            return vk
    return default_vk


def vk_to_key_name(vk_code: int, default_name: str = "F9") -> str:
    """Converts a Windows VK code to human-readable key string."""
    for name, vk in SUPPORTED_KEYS.items():
        if vk == vk_code:
            return name
    return default_name


class GlobalHotkeyManager:
    """Background Windows GetAsyncKeyState listener running at 100 Hz.
    Captures key strokes directly from Windows kernel hardware state,
    guaranteed to work across all 3D games (ETS2 / ATS), DirectInput, and elevated windows.
    """

    def __init__(
        self,
        on_recenter: Optional[Callable[[], None]] = None,
        on_toggle: Optional[Callable[[], None]] = None,
        initial_recenter_key: str = "F9",
        initial_toggle_key: str = "F10"
    ) -> None:
        self.on_recenter = on_recenter
        self.on_toggle = on_toggle

        recenter_binding = _parse_hotkey_binding(initial_recenter_key)
        toggle_binding = _parse_hotkey_binding(initial_toggle_key)
        self.recenter_key_name = (
            _format_hotkey_binding(*recenter_binding) if recenter_binding else "F9"
        )
        self.toggle_key_name = (
            _format_hotkey_binding(*toggle_binding) if toggle_binding else "F10"
        )

        self._running = False
        self._thread: Optional[threading.Thread] = None

        # Interactive Key Capture mode
        self._capture_callback: Optional[Callable[[str], None]] = None
        self._capture_active = False

        # Configure ctypes user32.GetAsyncKeyState signatures
        try:
            self._user32 = ctypes.windll.user32
            self._user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
            self._user32.GetAsyncKeyState.restype = ctypes.c_short
            self._user32.GetForegroundWindow.restype = ctypes.c_void_p
            self._user32.GetWindowThreadProcessId.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)
            ]
            self._user32.GetWindowThreadProcessId.restype = ctypes.c_uint32
            self._user32.GetKeyboardLayout.argtypes = [ctypes.c_uint32]
            self._user32.GetKeyboardLayout.restype = ctypes.c_void_p
            self._user32.MapVirtualKeyExW.argtypes = [
                ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p
            ]
            self._user32.MapVirtualKeyExW.restype = ctypes.c_uint
            self._user32.ToUnicodeEx.argtypes = [
                ctypes.c_uint,
                ctypes.c_uint,
                ctypes.POINTER(ctypes.c_ubyte),
                ctypes.POINTER(ctypes.c_wchar),
                ctypes.c_int,
                ctypes.c_uint,
                ctypes.c_void_p,
            ]
            self._user32.ToUnicodeEx.restype = ctypes.c_int
            self._user32.VkKeyScanExW.argtypes = [ctypes.c_wchar, ctypes.c_void_p]
            self._user32.VkKeyScanExW.restype = ctypes.c_short
        except Exception as e:
            print(f"[Hotkeys] Warning configuring user32: {e}")
            self._user32 = None

        try:
            self._winmm = ctypes.windll.winmm
            self._winmm.joyGetNumDevs.restype = ctypes.c_uint
            self._winmm.joyGetPosEx.argtypes = [ctypes.c_uint, ctypes.POINTER(_JoyInfoEx)]
            self._winmm.joyGetPosEx.restype = ctypes.c_uint
        except Exception as e:
            print(f"[Hotkeys] Warning configuring joystick input: {e}")
            self._winmm = None

    def set_recenter_key(self, key_name: str) -> None:
        """Dynamically updates the recenter hotkey."""
        parsed = _parse_hotkey_binding(key_name)
        self.recenter_key_name = _format_hotkey_binding(*parsed) if parsed else "F9"
        print(f"[Hotkeys] Recenter key bound to {self.recenter_key_name}")

    def set_toggle_key(self, key_name: str) -> None:
        """Dynamically updates the toggle tracking hotkey."""
        parsed = _parse_hotkey_binding(key_name)
        self.toggle_key_name = _format_hotkey_binding(*parsed) if parsed else "F10"
        print(f"[Hotkeys] Toggle key bound to {self.toggle_key_name}")

    def start_capture_mode(self, callback: Callable[[str], None]) -> None:
        """Starts listening for a key or key combination."""
        self._capture_callback = callback
        self._capture_active = True

    def cancel_capture_mode(self) -> None:
        """Cancels single-key listening."""
        self._capture_active = False
        self._capture_callback = None

    def _wheel_button_down(self, device_index: int, button_index: int) -> bool:
        if self._winmm is None:
            return False
        info = _JoyInfoEx()
        info.dwSize = ctypes.sizeof(_JoyInfoEx)
        info.dwFlags = _JOY_RETURNBUTTONS
        if self._winmm.joyGetPosEx(device_index, ctypes.byref(info)) != 0:
            return False
        return bool(info.dwButtons & (1 << button_index))

    def _find_pressed_wheel_button(self) -> Optional[str]:
        if self._winmm is None:
            return None
        for device_index in range(self._winmm.joyGetNumDevs()):
            info = _JoyInfoEx()
            info.dwSize = ctypes.sizeof(_JoyInfoEx)
            info.dwFlags = _JOY_RETURNBUTTONS
            if self._winmm.joyGetPosEx(device_index, ctypes.byref(info)) != 0:
                continue
            for button_index in range(_JOY_BUTTON_COUNT):
                if info.dwButtons & (1 << button_index):
                    return _wheel_binding_name(device_index, button_index)
        return None

    @staticmethod
    def _pressed_modifiers(user32) -> Tuple[str, ...]:
        return tuple(
            name for name in _MODIFIER_ORDER
            if any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in _MODIFIER_VKS[name])
        )

    def _active_keyboard_layout(self):
        user32 = self._user32
        if not hasattr(user32, "GetKeyboardLayout"):
            return None
        foreground = user32.GetForegroundWindow()
        thread_id = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        return user32.GetKeyboardLayout(thread_id)

    def _key_name_from_vk(
        self, vk: int, layout, modifiers: Tuple[str, ...] = ()
    ) -> Optional[str]:
        if _is_character_vk(vk) and layout is not None:
            scan_code = self._user32.MapVirtualKeyExW(vk, _MAPVK_VK_TO_VSC, layout)
            keyboard_state = (ctypes.c_ubyte * 256)()
            modifier_state_vks = {"Ctrl": 0x11, "Alt": 0x12, "Shift": 0x10}
            for modifier in modifiers:
                keyboard_state[modifier_state_vks[modifier]] = 0x80
            buffer = ctypes.create_unicode_buffer(8)
            count = self._user32.ToUnicodeEx(
                vk, scan_code, keyboard_state, buffer, len(buffer), _TU_NO_STATE_CHANGE, layout
            )
            if count == 1 and buffer[0].isprintable():
                return _canonical_character(buffer[0])

        for key_name, key_vk in SUPPORTED_KEYS.items():
            if key_vk == vk:
                return _canonical_character(key_name)
        return None

    def _resolve_key_vk(
        self, key_name: str, layout
    ) -> Optional[Tuple[int, Tuple[str, ...]]]:
        if len(key_name) == 1 and layout is not None:
            translated = self._user32.VkKeyScanExW(key_name, layout)
            if translated != -1:
                shift_state = (translated >> 8) & 0xFF
                required = []
                if shift_state & 1:
                    required.append("Shift")
                if shift_state & 2:
                    required.append("Ctrl")
                if shift_state & 4:
                    required.append("Alt")
                return translated & 0xFF, tuple(required)

        for name, vk in SUPPORTED_KEYS.items():
            if name.casefold() == key_name.casefold():
                return vk, ()
        return None

    def _binding_state(self, binding: str) -> Tuple[bool, bool]:
        parsed = _parse_hotkey_binding(binding)
        if parsed is None:
            return False, False

        modifiers, main_key = parsed
        pressed_modifiers = set(self._pressed_modifiers(self._user32))

        wheel_binding = _parse_wheel_binding(main_key)
        if wheel_binding:
            if pressed_modifiers != set(modifiers):
                return False, False
            return self._wheel_button_down(*wheel_binding), False

        resolved = self._resolve_key_vk(main_key, self._active_keyboard_layout())
        if resolved is None:
            return False, False
        vk, layout_modifiers = resolved
        if pressed_modifiers != set(modifiers).union(layout_modifiers):
            return False, False
        state = self._user32.GetAsyncKeyState(vk)
        return bool(state & 0x8000), bool(state & 0x0001)

    def start(self) -> None:
        """Starts the background 100 Hz hotkey poller."""
        if self._running or self._user32 is None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._worker, name="OculoGlobalHotkeys", daemon=True)
        self._thread.start()
        print("[Hotkeys] Global hotkey polling thread started (100 Hz).")

    def stop(self) -> None:
        """Stops the hotkey poller cleanly."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.2)
        self._thread = None

    def _worker(self) -> None:
        user32 = self._user32

        # Sample initial states so a key held during startup does not misfire.
        prev_recenter_down, _ = self._binding_state(self.recenter_key_name)
        prev_toggle_down, _ = self._binding_state(self.toggle_key_name)

        while self._running:
            try:
                # 1. Interactive Key Capture mode (if user clicked 'Tuşa Basarak Ata')
                if self._capture_active:
                    detected_name = None
                    modifiers = self._pressed_modifiers(user32)
                    layout = self._active_keyboard_layout()
                    for vk in dict.fromkeys(SUPPORTED_KEYS.values()):
                        state = user32.GetAsyncKeyState(vk)
                        if bool(state & 0x8000):  # Key is actively down
                            key_name = self._key_name_from_vk(vk, layout, modifiers)
                            if key_name:
                                detected_name = _format_hotkey_binding(modifiers, key_name)
                                break

                    if detected_name is None:
                        wheel_name = self._find_pressed_wheel_button()
                        if wheel_name:
                            detected_name = _format_hotkey_binding(modifiers, wheel_name)

                    if detected_name:
                        cb = self._capture_callback
                        self._capture_active = False
                        self._capture_callback = None
                        if cb:
                            cb(detected_name)
                        time.sleep(0.2)  # Debounce after assignment
                        continue

                    time.sleep(0.015)
                    continue

                # 2. Recenter Key Check
                rec_is_down, rec_was_pressed = self._binding_state(self.recenter_key_name)

                if (rec_is_down or rec_was_pressed) and not prev_recenter_down:
                    if self.on_recenter:
                        self.on_recenter()

                prev_recenter_down = rec_is_down

                # 3. Toggle Tracking Key Check
                tog_is_down, tog_was_pressed = self._binding_state(self.toggle_key_name)

                if (tog_is_down or tog_was_pressed) and not prev_toggle_down:
                    if self.on_toggle:
                        self.on_toggle()

                prev_toggle_down = tog_is_down

            except Exception:
                pass

            time.sleep(0.010)  # 10ms (100 Hz) - instant response, zero CPU
