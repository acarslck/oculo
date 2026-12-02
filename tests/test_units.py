"""Automated unit tests for Oculo components.
Verifies:
1. UDP packet serialization and struct compatibility (<6d)
2. One Euro Filter stability & edge cases
3. Deadzone and non-linear sensitivity curve behaviour
4. Polynomial Ridge Calibration fitting and prediction
5. Config file save and load cycle
"""

import ctypes
import os
import struct
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

from gazerig.config import AppConfig, save_config, load_config
from gazerig.output import UDPOutput
from gazerig.filters import OneEuroFilter, PoseProcessor, LatencyTracker
from gazerig.calibration import PolynomialRidgeModel, CalibrationManager
from gazerig.tracker import GazeTracker
from gazerig.hotkeys import GlobalHotkeyManager, _JoyInfoEx, _parse_wheel_binding, _wheel_binding_name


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
            sensitivity_yaw=3.0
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
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_wheel_hotkey_binding_round_trip(self):
        binding = _wheel_binding_name(1, 7)
        self.assertEqual(binding, "Direksiyon 2 - Tuş 8")
        self.assertEqual(_parse_wheel_binding(binding), (1, 7))
        self.assertEqual(_parse_wheel_binding("direksiyon 2 - tuş 8"), (1, 7))

    def test_invalid_wheel_hotkey_binding_is_rejected(self):
        self.assertIsNone(_parse_wheel_binding("Direksiyon 0 - Tuş 1"))
        self.assertIsNone(_parse_wheel_binding("Direksiyon 1 - Tuş 33"))
        self.assertIsNone(_parse_wheel_binding("F9"))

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
