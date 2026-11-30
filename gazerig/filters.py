"""Filters and mathematical helpers for smooth, low-latency gaze tracking.
Includes:
- 1 Euro Filter (cascaded adaptive low-pass filter)
- Deadzone & Non-linear sensitivity curves
- Latency & FPS profiling metrics (average, p95)
"""

import math
import time
from collections import deque
from typing import Optional, Tuple
import numpy as np


class LowPassFilter:
    def __init__(self, alpha: float = 0.5) -> None:
        self.alpha = alpha
        self.hat_x_prev: Optional[float] = None

    def reset(self) -> None:
        self.hat_x_prev = None

    def filter(self, x: float, alpha: Optional[float] = None) -> float:
        if alpha is not None:
            self.alpha = alpha
        if self.hat_x_prev is None:
            self.hat_x_prev = x
            return x
        hat_x = self.alpha * x + (1.0 - self.alpha) * self.hat_x_prev
        self.hat_x_prev = hat_x
        return hat_x


class OneEuroFilter:
    """1 Euro Filter designed by Casiez, Roussel and Vogel (CHI 2012).
    Reduces jitter when velocity is low and minimizes lag when velocity is high.
    """
    def __init__(
        self,
        min_cutoff: float = 0.7,
        beta: float = 0.05,
        d_cutoff: float = 1.0
    ) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff

        self.x_filter = LowPassFilter()
        self.dx_filter = LowPassFilter()
        self.x_prev: Optional[float] = None
        self.t_prev: Optional[float] = None

    def set_parameters(self, min_cutoff: float, beta: float, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = max(0.01, min_cutoff)
        self.beta = max(0.0, beta)
        self.d_cutoff = max(0.01, d_cutoff)

    def reset(self) -> None:
        self.x_filter.reset()
        self.dx_filter.reset()
        self.x_prev = None
        self.t_prev = None

    def _alpha(self, cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def filter(self, x: float, t: Optional[float] = None) -> float:
        if t is None:
            t = time.perf_counter()

        if self.t_prev is None or self.x_prev is None:
            self.t_prev = t
            self.x_prev = x
            return self.x_filter.filter(x, alpha=1.0)

        dt = t - self.t_prev
        self.t_prev = t

        # Guard against zero or negative delta time
        if dt <= 1e-5:
            dt = 1e-4

        # Estimate rate of change
        dx = (x - self.x_prev) / dt
        self.x_prev = x

        # Filter rate of change
        a_d = self._alpha(self.d_cutoff, dt)
        edx = self.dx_filter.filter(dx, alpha=a_d)

        # Compute adaptive cutoff frequency
        cutoff = self.min_cutoff + self.beta * abs(edx)

        # Filter signal
        a = self._alpha(cutoff, dt)
        return self.x_filter.filter(x, alpha=a)


class PoseProcessor:
    """Applies deadzones, non-linear sensitivity curves, clamping and filtering."""

    def __init__(
        self,
        deadzone_yaw: float = 0.0,
        deadzone_pitch: float = 1.2,
        sensitivity_yaw: float = 0.50,
        sensitivity_pitch: float = 0.50,
        curve_yaw: float = 1.40,
        curve_pitch: float = 1.05,
        clamp_yaw: float = 90.0,
        clamp_pitch: float = 45.0,
        filter_min_cutoff: float = 0.20,
        filter_beta: float = 0.042
    ) -> None:
        self.deadzone_yaw = deadzone_yaw
        self.deadzone_pitch = deadzone_pitch
        self.sensitivity_yaw = sensitivity_yaw
        self.sensitivity_pitch = sensitivity_pitch
        self.curve_yaw = curve_yaw
        self.curve_pitch = curve_pitch
        self.clamp_yaw = clamp_yaw
        self.clamp_pitch = clamp_pitch

        self.yaw_filter = OneEuroFilter(min_cutoff=filter_min_cutoff, beta=filter_beta)
        self.pitch_filter = OneEuroFilter(min_cutoff=filter_min_cutoff, beta=filter_beta)

    def reset_filters(self) -> None:
        self.yaw_filter.reset()
        self.pitch_filter.reset()

    @staticmethod
    def apply_curve_and_deadzone(
        val: float,
        deadzone: float,
        sensitivity: float,
        curve_power: float,
        clamp_limit: float
    ) -> float:
        """Computes deadzone, exponential sensitivity curve, and hard clamp.
        Within deadzone: 0.0
        Outside deadzone: sign(val) * ((|val| - deadzone) * sensitivity) ^ curve_power
        """
        abs_val = abs(val)
        if abs_val <= deadzone:
            return 0.0

        effective = abs_val - deadzone
        # Apply sensitivity multiplier and non-linear exponent
        scaled = effective * sensitivity
        if curve_power != 1.0 and scaled > 0.0:
            # Maintain progressive feel
            scaled = (scaled ** curve_power) / (max(1.0, sensitivity) ** (curve_power - 1.0))

        # Reapply sign
        signed_out = math.copysign(scaled, val)

        # Clamp
        return max(-clamp_limit, min(clamp_limit, signed_out))

    def process(
        self,
        raw_yaw: float,
        raw_pitch: float,
        timestamp: Optional[float] = None
    ) -> Tuple[float, float]:
        """Filters then shapes raw yaw and pitch degrees."""
        # 1. 1 Euro Filter reduces jitter directly on raw gaze/head signal
        f_yaw = self.yaw_filter.filter(raw_yaw, timestamp)
        f_pitch = self.pitch_filter.filter(raw_pitch, timestamp)

        # 2. Deadzone, non-linear sensitivity curve and clamp
        out_yaw = self.apply_curve_and_deadzone(
            f_yaw,
            self.deadzone_yaw,
            self.sensitivity_yaw,
            self.curve_yaw,
            self.clamp_yaw
        )
        out_pitch = self.apply_curve_and_deadzone(
            f_pitch,
            self.deadzone_pitch,
            self.sensitivity_pitch,
            self.curve_pitch,
            self.clamp_pitch
        )
        return out_yaw, out_pitch


class LatencyTracker:
    """Sliding-window latency and FPS calculator for real-time diagnostics."""
    def __init__(self, window_size: int = 120) -> None:
        self.window_size = window_size
        self._latencies: deque = deque(maxlen=window_size)
        self._frame_times: deque = deque(maxlen=window_size)

    def record_frame(self, latency_ms: float, timestamp: Optional[float] = None) -> None:
        if timestamp is None:
            timestamp = time.perf_counter()
        self._latencies.append(latency_ms)
        self._frame_times.append(timestamp)

    def get_metrics(self) -> Tuple[float, float, float]:
        """Returns (avg_latency_ms, p95_latency_ms, current_fps)."""
        if not self._latencies:
            return 0.0, 0.0, 0.0

        arr = np.array(self._latencies)
        avg_lat = float(np.mean(arr))
        p95_lat = float(np.percentile(arr, 95))

        # Calculate FPS based on frame timestamps
        fps = 0.0
        if len(self._frame_times) >= 2:
            dt = self._frame_times[-1] - self._frame_times[0]
            if dt > 0:
                fps = (len(self._frame_times) - 1) / dt

        return avg_lat, p95_lat, fps
