"""Global Hotkey Manager for Oculo (gazerig).
Provides bulletproof in-game hotkey detection via Windows GetAsyncKeyState
which bypasses game DirectInput/exclusive fullscreen hooks and elevated process boundaries.
Supports custom key assignment, interactive key capture, and multi-threaded polling at 100 Hz.
"""

import ctypes
import re
import threading
import time
from typing import Callable, Dict, Optional, Tuple


_WHEEL_BINDING_RE = re.compile(r"^Direksiyon (\d+) - Tuş (\d+)$", re.IGNORECASE)
_JOY_RETURNBUTTONS = 0x80
_JOY_BUTTON_COUNT = 32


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
    # Navigation & System Keys
    "End": 0x23,
    "Home": 0x24,
    "Insert": 0x2D,
    "Delete": 0x2E,
    "Page Up": 0x21,
    "Page Down": 0x22,
    "Pause": 0x13,
    "Scroll Lock": 0x91,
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
    "Space": 0x20,
    "Tab": 0x09,
    "Caps Lock": 0x14,
    # Mouse Buttons
    "Mouse 3 (Orta)": 0x04,
    "Mouse 4 (Yan 1)": 0x05,
    "Mouse 5 (Yan 2)": 0x06,
}


def key_name_to_vk(key_name: str, default_vk: int = 0x78) -> int:
    """Converts a human-readable key string to Windows VK code."""
    if not key_name:
        return default_vk
    norm = key_name.strip().upper()
    for name, vk in SUPPORTED_KEYS.items():
        if name.upper() == norm:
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

        self.recenter_key_name = initial_recenter_key
        self.toggle_key_name = initial_toggle_key

        self.recenter_vk = key_name_to_vk(initial_recenter_key, 0x78)
        self.toggle_vk = key_name_to_vk(initial_toggle_key, 0x79)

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
        self.recenter_key_name = key_name
        self.recenter_vk = key_name_to_vk(key_name, 0x78)
        print(f"[Hotkeys] Recenter key bound to {self.recenter_key_name}")

    def set_toggle_key(self, key_name: str) -> None:
        """Dynamically updates the toggle tracking hotkey."""
        self.toggle_key_name = key_name
        self.toggle_vk = key_name_to_vk(key_name, 0x79)
        print(f"[Hotkeys] Toggle key bound to {self.toggle_key_name}")

    def start_capture_mode(self, callback: Callable[[str], None]) -> None:
        """Starts single-key listening to detect whatever key the user presses next."""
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
        prev_recenter_down = False
        prev_toggle_down = False

        # Flush initial key states so holding key during boot doesn't misfire
        user32.GetAsyncKeyState(self.recenter_vk)
        user32.GetAsyncKeyState(self.toggle_vk)

        while self._running:
            try:
                # 1. Interactive Key Capture mode (if user clicked 'Tuşa Basarak Ata')
                if self._capture_active:
                    detected_name = None
                    for name, vk in SUPPORTED_KEYS.items():
                        state = user32.GetAsyncKeyState(vk)
                        if bool(state & 0x8000):  # Key is actively down
                            detected_name = name
                            break

                    if detected_name is None:
                        detected_name = self._find_pressed_wheel_button()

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
                rec_wheel = _parse_wheel_binding(self.recenter_key_name)
                if rec_wheel:
                    rec_is_down = self._wheel_button_down(*rec_wheel)
                    rec_was_pressed = False
                else:
                    rec_state = user32.GetAsyncKeyState(self.recenter_vk)
                    rec_is_down = bool(rec_state & 0x8000)
                    rec_was_pressed = bool(rec_state & 0x0001)

                if (rec_is_down or rec_was_pressed) and not prev_recenter_down:
                    if self.on_recenter:
                        self.on_recenter()

                prev_recenter_down = rec_is_down

                # 3. Toggle Tracking Key Check
                tog_wheel = _parse_wheel_binding(self.toggle_key_name)
                if tog_wheel:
                    tog_is_down = self._wheel_button_down(*tog_wheel)
                    tog_was_pressed = False
                else:
                    tog_state = user32.GetAsyncKeyState(self.toggle_vk)
                    tog_is_down = bool(tog_state & 0x8000)
                    tog_was_pressed = bool(tog_state & 0x0001)

                if (tog_is_down or tog_was_pressed) and not prev_toggle_down:
                    if self.on_toggle:
                        self.on_toggle()

                prev_toggle_down = tog_is_down

            except Exception:
                pass

            time.sleep(0.010)  # 10ms (100 Hz) - instant response, zero CPU
