"""Calibration system for Oculo (gazerig).
Features:
- 9-point screen calibration protocol (3x3 grid)
- 2nd degree polynomial expansion + Ridge regression (solved via NumPy for zero overhead and clean JSON serialization)
- Save and load calibration profiles to/from JSON
- Fast real-time inference prediction hook for the tracker
"""

import json
import os
import time
from typing import Callable, List, Optional, Tuple
import numpy as np


class PolynomialRidgeModel:
    """Robust Ridge regression for gaze-to-angle mapping.
    Maps [iris_x, iris_y] -> [target_yaw, target_pitch].
    Regularized and physically clamped to prevent numerical blowup or gimbal anomalies.
    """
    def __init__(self, degree: int = 1, alpha: float = 2.0) -> None:
        self.degree = degree
        self.alpha = alpha
        self.weights: Optional[np.ndarray] = None  # Shape: (n_features, 2)
        self.is_fitted = False

    def _expand_features(self, X: np.ndarray) -> np.ndarray:
        """Expands [iris_x, iris_y] into [1, x, y] (linear) or [1, x, y, x^2, y^2, xy] (quad)."""
        n_samples = X.shape[0]
        # Only take first 2 features (iris_x, iris_y) to avoid rank-deficiency
        xy = X[:, :2]
        feats = [np.ones((n_samples, 1)), xy]

        if self.degree >= 2:
            x = xy[:, 0:1]
            y = xy[:, 1:2]
            feats.extend([x ** 2, y ** 2, x * y])

        return np.hstack(feats)

    def fit(self, X: np.ndarray, Y: np.ndarray) -> None:
        """Fits Ridge Regression: W = (X_poly^T * X_poly + alpha * I)^(-1) * X_poly^T * Y"""
        X_poly = self._expand_features(X)
        n_features = X_poly.shape[1]

        # Regularization matrix (ridge on all parameters)
        reg = self.alpha * np.eye(n_features)
        reg[0, 0] = 0.01  # Mild regularization on bias

        targets = Y[:, :2]
        try:
            A = X_poly.T @ X_poly + reg
            b = X_poly.T @ targets
            self.weights = np.linalg.solve(A, b)
            self.is_fitted = True
        except Exception:
            # Fallback to robust least-squares
            self.weights, _, _, _ = np.linalg.lstsq(X_poly, targets, rcond=1e-3)
            self.is_fitted = True

    def predict(self, x: np.ndarray) -> np.ndarray:
        if not self.is_fitted or self.weights is None:
            # Safe physical default
            iris_x = float(x[0]) if len(x) > 0 else 0.0
            iris_y = float(x[1]) if len(x) > 1 else 0.0
            return np.array([
                np.clip(iris_x * 25.0, -35.0, 35.0),
                np.clip(iris_y * 18.0, -25.0, 25.0)
            ], dtype=np.float64)

        x_in = x[:2]
        if x_in.ndim == 1:
            X = x_in.reshape(1, -1)
            X_poly = self._expand_features(X)
            pred = (X_poly @ self.weights)[0]
        else:
            X_poly = self._expand_features(x_in)
            pred = X_poly @ self.weights

        # Strict physical boundaries: eye gaze cannot rotate beyond +/- 35 deg yaw, +/- 25 deg pitch
        clipped_yaw = float(np.clip(pred[0], -35.0, 35.0))
        clipped_pitch = float(np.clip(pred[1], -25.0, 25.0))
        if np.isnan(clipped_yaw) or np.isnan(clipped_pitch):
            return np.array([x[0] * 25.0, x[1] * 18.0], dtype=np.float64)
        return np.array([clipped_yaw, clipped_pitch], dtype=np.float64)

    def to_dict(self) -> dict:
        return {
            "degree": self.degree,
            "alpha": self.alpha,
            "weights": self.weights.tolist() if self.weights is not None else None,
            "is_fitted": self.is_fitted
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PolynomialRidgeModel":
        model = cls(degree=data.get("degree", 1), alpha=data.get("alpha", 2.0))
        if data.get("weights") is not None:
            weights_arr = np.array(data["weights"], dtype=np.float64)
            # Sanity check on loaded weights (prevent loaded corrupted weights from running)
            if np.max(np.abs(weights_arr)) < 1000.0:
                model.weights = weights_arr
                model.is_fitted = data.get("is_fitted", True)
            else:
                print("[Calibration] Corrupt/extreme weights detected in profile, discarding.")
        return model


class CalibrationManager:
    """Manages 9-point calibration workflow, sample collection, fitting, and profile persistence."""

    # 9-point grid relative screen positions (x_ratio, y_ratio)
    # and estimated visual angle targets (yaw_deg, pitch_deg) for typical setup (~60 cm distance)
    CALIBRATION_POINTS = [
        # (screen_x, screen_y, target_yaw, target_pitch)
        (0.15, 0.15, -24.0, -14.0),  # Top-Left
        (0.50, 0.15,   0.0, -14.0),  # Top-Center
        (0.85, 0.15,  24.0, -14.0),  # Top-Right
        (0.15, 0.50, -24.0,   0.0),  # Mid-Left
        (0.50, 0.50,   0.0,   0.0),  # Center
        (0.85, 0.50,  24.0,   0.0),  # Mid-Right
        (0.15, 0.85, -24.0,  14.0),  # Bottom-Left
        (0.50, 0.85,   0.0,  14.0),  # Bottom-Center
        (0.85, 0.85,  24.0,  14.0)   # Bottom-Right
    ]

    def __init__(self, profile_path: str = "calibration_profile.json") -> None:
        self.profile_path = profile_path
        self.model = PolynomialRidgeModel(degree=1, alpha=2.0)
        self.samples_X: List[List[float]] = []
        self.samples_Y: List[List[float]] = []
        self.load_profile()

    def reset_collection(self) -> None:
        self.samples_X.clear()
        self.samples_Y.clear()

    def add_sample(
        self,
        iris_x: float,
        iris_y: float,
        target_yaw: float,
        target_pitch: float,
        head_yaw: float = 0.0,
        head_pitch: float = 0.0
    ) -> None:
        self.samples_X.append([float(iris_x), float(iris_y)])
        self.samples_Y.append([float(target_yaw), float(target_pitch)])

    def train_model(self) -> bool:
        if len(self.samples_X) < 9:
            print(f"[Calibration] Warning: Only {len(self.samples_X)} samples recorded. Need at least 9.")
            return False

        X = np.array(self.samples_X, dtype=np.float64)
        Y = np.array(self.samples_Y, dtype=np.float64)

        try:
            self.model.fit(X, Y)
            print("[Calibration] Model fitted successfully.")
            self.save_profile()
            return True
        except Exception as e:
            print(f"[Calibration] Error fitting model: {e}")
            return False

    def predict(self, iris_x: float, iris_y: float, head_yaw: float = 0.0, head_pitch: float = 0.0) -> Tuple[float, float]:
        if not self.model.is_fitted:
            # Fallback safe linear heuristic
            return float(np.clip(iris_x * 25.0, -35.0, 35.0)), float(np.clip(iris_y * 18.0, -25.0, 25.0))
        x = np.array([iris_x, iris_y], dtype=np.float64)
        pred = self.model.predict(x)
        return float(pred[0]), float(pred[1])

    def save_profile(self, path: Optional[str] = None) -> bool:
        save_path = path or self.profile_path
        try:
            data = {
                "timestamp": time.time(),
                "model": self.model.to_dict()
            }
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            print(f"[Calibration] Profile saved to {save_path}")
            return True
        except Exception as e:
            print(f"[Calibration] Error saving profile to {save_path}: {e}")
            return False

    def load_profile(self, path: Optional[str] = None) -> bool:
        load_path = path or self.profile_path
        if not os.path.exists(load_path):
            return False

        try:
            with open(load_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if "model" in data:
                self.model = PolynomialRidgeModel.from_dict(data["model"])
                print(f"[Calibration] Profile loaded from {load_path}")
                return True
        except Exception as e:
            print(f"[Calibration] Error loading profile from {load_path}: {e}")
        return False
