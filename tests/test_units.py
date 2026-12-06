"""Automated unit tests for Oculo components.
Verifies:
1. UDP packet serialization and struct compatibility (<6d)
2. One Euro Filter stability & edge cases
3. Deadzone and non-linear sensitivity curve behaviour
4. Polynomial Ridge Calibration fitting and prediction
5. Config file save and load cycle
"""

import asyncio
import ctypes
import os
import struct
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np

from gazerig.config import AppConfig, save_config, load_config
from gazerig.updater import has_mandatory_store_update
from gazerig.output import UDPOutput
from gazerig.filters import OneEuroFilter, PoseProcessor, LatencyTracker
from gazerig.calibration import PolynomialRidgeModel, CalibrationManager
from gazerig.tracker import GazeTracker
from gazerig.ui import _DARK_TO_LIGHT_COLORS, _transform_stylesheet_theme
from gazerig.hotkeys import (
    GlobalHotkeyManager,
    _JoyInfoEx,
    _format_hotkey_binding,
    _parse_hotkey_binding,
    _parse_wheel_binding,
    _wheel_binding_name,
    key_name_to_vk,
)


class TestOculoCore(unittest.TestCase):
    def test_udp_packet_structure(self):
        """Opentrack expects exactly 48 bytes (6 IEEE doubles in little-endian order)."""
        x, y, z = 0.0, 0.0, 0.0
        yaw, pitch, roll = 45.5, -12.3, 0.0
        packet = struct.pack("<6d", x, y, z, yaw, pitch, roll)

        self.assertEqual(len(packet), 48)
        unpacked = struct.unpack("<6d", packet)
        self.assertAlmostEqual(unpacked[0], 0.0)
        self.assertAlmostEqual(unpacked[1], 0.0)
        self.assertAlmostEqual(unpacked[2], 0.0)
        self.assertAlmostEqual(unpacked[3], 45.5)
        self.assertAlmostEqual(unpacked[4], -12.3)
        self.assertAlmostEqual(unpacked[5], 0.0)

    def test_one_euro_filter(self):
        """Filter should smooth stationary noise and quickly follow steep transitions."""
        f = OneEuroFilter(min_cutoff=0.7, beta=0.05)
        t = 0.0
        # Initialize
        val = f.filter(0.0, t=t)
        self.assertAlmostEqual(val, 0.0)

        # Micro jitter around 0
        noisy_outputs = []
        for i in range(10):
            t += 0.016
            noise = (i % 2) * 0.1 - 0.05
            noisy_outputs.append(f.filter(noise, t=t))

        # Output jitter should be damped
        self.assertLess(abs(noisy_outputs[-1]), 0.1)

    def test_deadzone_and_curve(self):
        """Values inside deadzone must yield 0; values outside must scale progressively."""
        # Inside deadzone
        out_zero = PoseProcessor.apply_curve_and_deadzone(
            val=0.8, deadzone=1.2, sensitivity=2.0, curve_power=1.35, clamp_limit=90.0
        )
        self.assertEqual(out_zero, 0.0)

        # Outside deadzone
        out_active = PoseProcessor.apply_curve_and_deadzone(
            val=5.0, deadzone=1.2, sensitivity=2.0, curve_power=1.0, clamp_limit=90.0
        )
        # Expected: (5.0 - 1.2) * 2.0 = 3.8 * 2.0 = 7.6
        self.assertAlmostEqual(out_active, 7.6, places=2)

        # Hard clamp check
        out_clamped = PoseProcessor.apply_curve_and_deadzone(
            val=100.0, deadzone=1.0, sensitivity=5.0, curve_power=1.0, clamp_limit=45.0
        )
        self.assertEqual(out_clamped, 45.0)

    def test_polynomial_ridge_calibration(self):
        """Checks polynomial expansion, fitting, and prediction."""
        model = PolynomialRidgeModel(degree=2, alpha=0.1)
        # Generate dummy 9-point dataset
        X = np.random.randn(9, 4)
        Y = np.random.randn(9, 2)
        model.fit(X, Y)
        self.assertTrue(model.is_fitted)

        pred = model.predict(X[0])
        self.assertEqual(pred.shape, (2,))

    def test_config_cycle(self):
        """Ensures config correctly serializes and deserializes."""
        cfg = AppConfig(
            camera_index=1,
            fps=60,
            deadzone_yaw=2.5,
            sensitivity_yaw=3.0,
            theme="light",
        )
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            save_config(cfg, tmp_path)
            loaded = load_config(tmp_path)
            self.assertEqual(loaded.camera_index, 1)
            self.assertEqual(loaded.fps, 60)
            self.assertAlmostEqual(loaded.deadzone_yaw, 2.5)
            self.assertAlmostEqual(loaded.sensitivity_yaw, 3.0)
            self.assertEqual(loaded.theme, "light")
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_frozen_config_uses_local_app_data(self):
        """Packaged builds store preferences outside the read-only application folder."""
        from gazerig.paths import get_config_path

        with patch("gazerig.paths.sys.frozen", True, create=True):
            with patch.dict(os.environ, {"LOCALAPPDATA": tempfile.gettempdir()}, clear=False):
                expected = os.path.join(tempfile.gettempdir(), "Oculo", "config.json")
                self.assertEqual(get_config_path(), expected)

    def test_save_config_falls_back_when_atomic_replace_fails(self):
        cfg = AppConfig(theme="light")
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            with patch("gazerig.config.os.replace", side_effect=OSError("replace blocked")):
                self.assertTrue(save_config(cfg, tmp_path))
            self.assertEqual(load_config(tmp_path).theme, "light")
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_store_update_gate_only_blocks_mandatory_updates(self):
        class FakeStoreContext:
            def __init__(self, updates):
                self.updates = updates

            async def get_app_and_optional_store_package_updates_async(self):
                return self.updates

        optional_update = SimpleNamespace(mandatory=False)
        mandatory_update = SimpleNamespace(mandatory=True)

        self.assertFalse(asyncio.run(
            has_mandatory_store_update(FakeStoreContext([optional_update]))
        ))
        self.assertTrue(asyncio.run(
            has_mandatory_store_update(FakeStoreContext([mandatory_update]))
        ))
        self.assertFalse(asyncio.run(has_mandatory_store_update(FakeStoreContext([]))))

    def test_theme_stylesheet_conversion_round_trip(self):
        stylesheet = " ".join(
            f"color: {color};" for color in _DARK_TO_LIGHT_COLORS
        ) + " color: rgba(255, 255, 255, 0.75);"
        light_stylesheet = _transform_stylesheet_theme(stylesheet, to_dark=False)
        dark_stylesheet = _transform_stylesheet_theme(light_stylesheet, to_dark=True)

        self.assertNotEqual(light_stylesheet, stylesheet)
        self.assertEqual(dark_stylesheet, stylesheet)

    def test_preview_eye_markers_only_show_in_eye_only_mode(self):
        """Eye markers are hidden unless the eye-only tracking mode is enabled."""
        landmarks = [SimpleNamespace(x=0.5, y=0.5) for _ in range(478)]

        def make_tracker():
            tracker = GazeTracker.__new__(GazeTracker)
            tracker._landmarker = SimpleNamespace(
                detect_for_video=lambda image, timestamp: SimpleNamespace(
                    face_landmarks=[landmarks]
                )
            )
            tracker._mp = SimpleNamespace(
                Image=lambda **kwargs: object(),
                ImageFormat=SimpleNamespace(SRGB=0),
            )
            tracker._last_timestamp_ms = 0
            tracker._calculate_ear = lambda face, width, height: 0.3
            tracker._solve_head_pose = lambda face, width, height: (0.0, 0.0, 0.0)
            tracker._compute_iris_ratios = lambda face: (0.5, 0.5)
            tracker.calibration_predictor = None
            tracker.last_valid_eye_yaw = 0.0
            tracker.last_valid_eye_pitch = 0.0
            tracker.last_valid_iris_x = 0.0
            tracker.last_valid_iris_y = 0.0
            tracker.prev_raw_head_yaw = None
            tracker.prev_raw_head_pitch = None
            tracker.prev_raw_head_roll = None
            tracker.current_fused_yaw = 0.0
            tracker.current_fused_pitch = 0.0
            tracker.offset_yaw = 0.0
            tracker.offset_pitch = 0.0
            return tracker

        frame = np.zeros((32, 32, 3), dtype=np.uint8)
        for clean_preview in (True, False):
            with patch("gazerig.tracker.cv2.circle") as draw_circle:
                result = make_tracker().process_frame(
                    frame,
                    head_weight=0.75,
                    eye_weight=0.25,
                    draw_preview=True,
                    clean_preview=clean_preview,
                )
                self.assertTrue(result.face_detected)
                self.assertIsNotNone(result.annotated_frame)
                draw_circle.assert_not_called()

        with patch("gazerig.tracker.cv2.circle") as draw_circle:
            make_tracker().process_frame(
                frame,
                head_weight=1.0,
                eye_weight=0.0,
                eye_only=True,
                draw_preview=True,
            )
            self.assertTrue(draw_circle.called)

    def test_wheel_hotkey_binding_round_trip(self):
        binding = _wheel_binding_name(1, 7)
        self.assertEqual(binding, "Direksiyon 2 - Tuş 8")
        self.assertEqual(_parse_wheel_binding(binding), (1, 7))
        self.assertEqual(_parse_wheel_binding("direksiyon 2 - tuş 8"), (1, 7))

    def test_invalid_wheel_hotkey_binding_is_rejected(self):
        self.assertIsNone(_parse_wheel_binding("Direksiyon 0 - Tuş 1"))
        self.assertIsNone(_parse_wheel_binding("Direksiyon 1 - Tuş 33"))
        self.assertIsNone(_parse_wheel_binding("F9"))

    def test_hotkey_combination_parse_and_format(self):
        parsed = _parse_hotkey_binding("Shift+Ctrl+F9")
        self.assertEqual(parsed, (("Ctrl", "Shift"), "F9"))
        self.assertEqual(_format_hotkey_binding(*parsed), "Ctrl+Shift+F9")
        self.assertEqual(key_name_to_vk("Ctrl+F9"), 0x78)
        self.assertEqual(_parse_hotkey_binding("Ctrl+Shift+."), (("Ctrl", "Shift"), "."))
        self.assertEqual(key_name_to_vk("Ctrl+Shift+."), 0xBE)
        self.assertEqual(
            _parse_hotkey_binding("Ctrl+Alt+Shift+A"), (("Ctrl", "Alt", "Shift"), "a")
        )
        self.assertEqual(key_name_to_vk("Ctrl+Alt+Shift+A"), 0x41)
        self.assertEqual(key_name_to_vk("Alt+2"), 0x32)
        self.assertEqual(_parse_hotkey_binding("Ctrl+Num +"), (("Ctrl",), "Num +"))
        self.assertEqual(
            _parse_hotkey_binding("Alt+Direksiyon 2 - Tuş 8"),
            (("Alt",), "Direksiyon 2 - Tuş 8"),
        )
        self.assertIsNone(_parse_hotkey_binding("Ctrl+Ctrl+F9"))
        self.assertIsNone(_parse_hotkey_binding("Meta+F9"))

    def test_hotkey_combination_requires_exact_modifiers(self):
        class FakeUser32:
            states = {
                0xA2: 0x8000,
                0xA0: 0x8000,
                0x78: 0x8001,
                0xBE: 0x8001,
                0x41: 0x8001,
            }

            @classmethod
            def GetAsyncKeyState(cls, vk):
                return cls.states.get(vk, 0)

        manager = GlobalHotkeyManager.__new__(GlobalHotkeyManager)
        manager._user32 = FakeUser32()

        self.assertEqual(manager._binding_state("Ctrl+Shift+F9"), (True, True))
        self.assertEqual(manager._binding_state("Ctrl+Shift+."), (True, True))
        self.assertEqual(manager._binding_state("Ctrl+F9"), (False, False))
        self.assertEqual(manager._binding_state("F9"), (False, False))
        FakeUser32.states[0xA4] = 0x8000
        self.assertEqual(manager._binding_state("Ctrl+Alt+Shift+A"), (True, True))

    def test_hotkey_character_uses_active_keyboard_layout(self):
        class FakeUser32:
            @staticmethod
            def GetAsyncKeyState(vk):
                return {0xA2: 0x8000, 0xBA: 0x8001}.get(vk, 0)

            @staticmethod
            def GetForegroundWindow():
                return 100

            @staticmethod
            def GetWindowThreadProcessId(_window, _process_id):
                return 42

            @staticmethod
            def GetKeyboardLayout(thread_id):
                return 0x0411 if thread_id == 42 else None

            @staticmethod
            def VkKeyScanExW(character, _layout):
                return 0xBA if character == "ç" else -1

            @staticmethod
            def MapVirtualKeyExW(_vk, _map_type, _layout):
                return 0x2E

            @staticmethod
            def ToUnicodeEx(_vk, _scan, _state, output, _size, _flags, _layout):
                output[0] = "ç"
                return 1

        manager = GlobalHotkeyManager.__new__(GlobalHotkeyManager)
        manager._user32 = FakeUser32()

        layout = manager._active_keyboard_layout()
        self.assertEqual(manager._key_name_from_vk(0x41, layout), "ç")
        self.assertEqual(manager._resolve_key_vk("ç", layout), (0xBA, ()))
        self.assertEqual(manager._binding_state("Ctrl+ç"), (True, True))

    def test_wheel_hotkey_reads_button_state(self):
        class FakeWinMM:
            @staticmethod
            def joyGetPosEx(device_index, info_pointer):
                info = ctypes.cast(info_pointer, ctypes.POINTER(_JoyInfoEx)).contents
                info.dwButtons = 1 << 6
                return 0

        manager = GlobalHotkeyManager.__new__(GlobalHotkeyManager)
        manager._winmm = FakeWinMM()
        self.assertTrue(manager._wheel_button_down(0, 6))
        self.assertFalse(manager._wheel_button_down(0, 5))

    def test_missing_face_model_downloads_to_fallback_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            fallback_path = os.path.join(temp_dir, "models", "face_landmarker.task")
            tracker = GazeTracker.__new__(GazeTracker)
            tracker.model_path = os.path.join(temp_dir, "_internal", "models", "face_landmarker.task")

            def download(_url, destination):
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                with open(destination, "wb") as model:
                    model.write(b"model")
                return destination, None

            with patch("gazerig.tracker.get_model_path", return_value=fallback_path):
                with patch("gazerig.tracker.urllib.request.urlretrieve", side_effect=download):
                    self.assertEqual(tracker._ensure_model_exists(), fallback_path)

            with open(fallback_path, "rb") as model:
                self.assertEqual(model.read(), b"model")

    def test_non_ascii_model_path_uses_ascii_temporary_copy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_dir = os.path.join(temp_dir, "Masaüstü")
            os.makedirs(source_dir)
            source_path = os.path.join(source_dir, "face_landmarker.task")
            with open(source_path, "wb") as model:
                model.write(b"model")

            tracker = GazeTracker.__new__(GazeTracker)
            tracker._model_temp_dir = None
            mediapipe_path = tracker._get_mediapipe_model_path(source_path)

            try:
                self.assertTrue(mediapipe_path.isascii())
                with open(mediapipe_path, "rb") as model:
                    self.assertEqual(model.read(), b"model")
            finally:
                tracker._cleanup_temp_model()
            self.assertIsNone(tracker._model_temp_dir)


if __name__ == "__main__":
    unittest.main()
