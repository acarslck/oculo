"""Gaze and Head Pose Tracker using MediaPipe Face Landmarker with refined iris landmarks.
Performs:
- Precise Iris tracking (landmarks 468 & 473)
- Normalized iris horizontal & vertical ratio extraction
- Eye Aspect Ratio (EAR) blink detection with position hold
- 3D Head Pose estimation via cv2.solvePnP
- Weighted fusion of Head Pose and Eye Gaze
- Zero-drift Soft Return to center when face is not visible
- Re-centering offset support (F9 shortcut)
- Minimal-overhead visualization for the preview window
"""

import math
import os
import shutil
import sys
import tempfile
import time
import traceback
import urllib.request
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np

from .paths import get_model_path, get_base_dir

# Landmark Indices for MediaPipe Face Mesh / Landmarker (478 total points)
# Viewer Left / Subject Right Eye:
LEFT_EYE_OUTER = 33
LEFT_EYE_INNER = 133
LEFT_EYE_TOP = 159
LEFT_EYE_BOTTOM = 145
LEFT_IRIS = 468

# Viewer Right / Subject Left Eye:
RIGHT_EYE_INNER = 362
RIGHT_EYE_OUTER = 263
RIGHT_EYE_TOP = 386
RIGHT_EYE_BOTTOM = 374
RIGHT_IRIS = 473

# 3D Canonical Head Model points (in mm) matching OpenCV coordinate convention (+X right, +Y down, +Z away)
# 10 well-distributed 3D facial anchors prevent gimbal flips and angle ambiguity at high head angles
MODEL_POINTS_3D = np.array([
    (0.0, 0.0, 0.0),             # Nose tip (landmark 1)
    (0.0, 110.0, -30.0),         # Chin (landmark 152)
    (-65.0, -70.0, -50.0),       # Left eye outer corner (landmark 33)
    (65.0, -70.0, -50.0),        # Right eye outer corner (landmark 263)
    (-40.0, 55.0, -30.0),        # Left mouth corner (landmark 61)
    (40.0, 55.0, -30.0),         # Right mouth corner (landmark 291)
    (0.0, -135.0, -45.0),        # Forehead top center (landmark 10)
    (0.0, -50.0, -35.0),         # Glabella / eye bridge (landmark 168)
    (-85.0, -25.0, -80.0),       # Left outer cheek / temple (landmark 234)
    (85.0, -25.0, -80.0)         # Right outer cheek / temple (landmark 454)
], dtype=np.float64)

LANDMARK_INDICES_PNP = [1, 152, 33, 263, 61, 291, 10, 168, 234, 454]

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task"
MODEL_PATH = get_model_path()


class TrackerResult:
    def __init__(self) -> None:
        self.face_detected: bool = False
        self.is_blinking: bool = False
        self.head_yaw: float = 0.0
        self.head_pitch: float = 0.0
        self.head_roll: float = 0.0
        self.iris_norm_x: float = 0.0
        self.iris_norm_y: float = 0.0
        self.eye_yaw: float = 0.0
        self.eye_pitch: float = 0.0
        self.final_yaw: float = 0.0
        self.final_pitch: float = 0.0
        self.ear: float = 0.30
        self.annotated_frame: Optional[np.ndarray] = None


class GazeTracker:
    def __init__(self, model_path: Optional[str] = None) -> None:
        self.model_path = model_path if model_path else get_model_path()
        self._landmarker = None
        self._mp = None
        self._init_error = ""
        self._model_temp_dir: Optional[str] = None
        self._init_landmarker()

        # Calibration model hook (callable or None)
        self.calibration_predictor = None

        # Re-center offsets
        self.offset_yaw: float = 0.0
        self.offset_pitch: float = 0.0

        # Memory for blink hold & soft return
        self.last_valid_eye_yaw: float = 0.0
        self.last_valid_eye_pitch: float = 0.0
        self.current_fused_yaw: float = 0.0
        self.current_fused_pitch: float = 0.0

        # Memory for outlier rejection & jump suppression
        self.prev_raw_head_yaw: Optional[float] = None
        self.prev_raw_head_pitch: Optional[float] = None
        self.prev_raw_head_roll: Optional[float] = None
        self.prev_rvec: Optional[np.ndarray] = None
        self.prev_tvec: Optional[np.ndarray] = None
        self.last_valid_iris_x: float = 0.0
        self.last_valid_iris_y: float = 0.0
        self._last_timestamp_ms: int = 0

    def _ensure_model_exists(self) -> str:
        if os.path.isfile(self.model_path) and os.path.getsize(self.model_path) > 0:
            return self.model_path

        # A bundled path can be missing in incomplete/older distributions. Use the
        # application directory instead of trying to write into PyInstaller's _internal.
        fallback = get_model_path()
        if os.path.isfile(fallback) and os.path.getsize(fallback) > 0:
            self.model_path = fallback
            return self.model_path
        self.model_path = fallback

        os.makedirs(os.path.dirname(self.model_path), exist_ok=True)
        temporary_path = self.model_path + ".download"
        print(f"[Tracker] Model not found at {self.model_path}. Downloading from Google...")
        try:
            urllib.request.urlretrieve(MODEL_URL, temporary_path)
            if not os.path.isfile(temporary_path) or os.path.getsize(temporary_path) == 0:
                raise OSError("Downloaded model file is empty.")
            os.replace(temporary_path, self.model_path)
            print(f"[Tracker] Model downloaded ({os.path.getsize(self.model_path)} bytes).")
        except Exception as e:
            if os.path.exists(temporary_path):
                try:
                    os.remove(temporary_path)
                except FileNotFoundError:
                    pass
            raise RuntimeError(
                f"Face Landmarker model is missing and could not be downloaded. "
                f"Check your internet connection and place face_landmarker.task at "
                f"{self.model_path}. Download error: {e}"
            ) from e
        return self.model_path

    def _get_mediapipe_model_path(self, model_file: str) -> str:
        if model_file.isascii():
            return model_file

        temp_dir = tempfile.mkdtemp(prefix="oculo-")
        if not temp_dir.isascii():
            os.rmdir(temp_dir)
            raise RuntimeError(
                f"MediaPipe cannot load a model from a path containing non-ASCII characters, "
                f"and the temporary directory path is also non-ASCII: {temp_dir}"
            )

        try:
            temp_model = os.path.join(temp_dir, "face_landmarker.task")
            shutil.copyfile(model_file, temp_model)
            self._model_temp_dir = temp_dir
            return temp_model
        except Exception:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise

    def _cleanup_temp_model(self) -> None:
        if self._model_temp_dir:
            shutil.rmtree(self._model_temp_dir, ignore_errors=True)
            self._model_temp_dir = None

    def _init_landmarker(self) -> None:
        """Initializes modern MediaPipe FaceLandmarker with iris points."""
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import vision, BaseOptions

            model_file = self._ensure_model_exists()
            model_file = self._get_mediapipe_model_path(model_file)
            options = vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=model_file),
                running_mode=vision.RunningMode.VIDEO,
                output_face_blendshapes=False,
                output_facial_transformation_matrixes=False,
                num_faces=1,
                min_face_detection_confidence=0.30,
                min_face_presence_confidence=0.30,
                min_tracking_confidence=0.30
            )
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
            self._mp = mp
            self._init_error = ""
            print("[Tracker] MediaPipe FaceLandmarker successfully initialized (RunningMode.VIDEO).")
        except Exception as e:
            err_msg = traceback.format_exc()
            self._init_error = str(e)
            self._cleanup_temp_model()
            print(f"[Tracker] Error initializing MediaPipe FaceLandmarker:\n{err_msg}")
            try:
                log_file = os.path.join(get_base_dir(), "oculo_error.log")
                with open(log_file, "a", encoding="utf-8") as f:
                    f.write(f"\n--- MediaPipe Init Error ---\n{err_msg}\n")
            except Exception:
                pass

    def reset_center(self) -> None:
        """Sets current gaze/head pose as forward-facing zero (0, 0)."""
        self.offset_yaw = self.current_fused_yaw
        self.offset_pitch = self.current_fused_pitch
        self.prev_raw_head_yaw = None
        self.prev_raw_head_pitch = None
        self.prev_raw_head_roll = None
        self.prev_rvec = None
        self.prev_tvec = None
        print(f"[Tracker] Recentered. Offset yaw={self.offset_yaw:.2f}, pitch={self.offset_pitch:.2f}")

    @staticmethod
    def _calculate_ear(landmarks, width: int, height: int) -> float:
        """Computes Eye Aspect Ratio (EAR) for blink detection."""
        def dist(idx1: int, idx2: int) -> float:
            p1 = np.array([landmarks[idx1].x * width, landmarks[idx1].y * height])
            p2 = np.array([landmarks[idx2].x * width, landmarks[idx2].y * height])
            return float(np.linalg.norm(p1 - p2))

        # Left eye EAR
        left_h = dist(LEFT_EYE_TOP, LEFT_EYE_BOTTOM)
        left_w = dist(LEFT_EYE_OUTER, LEFT_EYE_INNER)
        left_ear = left_h / (2.0 * max(1.0, left_w))

        # Right eye EAR
        right_h = dist(RIGHT_EYE_TOP, RIGHT_EYE_BOTTOM)
        right_w = dist(RIGHT_EYE_INNER, RIGHT_EYE_OUTER)
        right_ear = right_h / (2.0 * max(1.0, right_w))

        return (left_ear + right_ear) / 2.0

    @staticmethod
    def _compute_iris_ratios(landmarks) -> Tuple[float, float]:
        """Calculates normalized horizontal and vertical iris position within eye corners.
        Applies dominant eye weighting to eliminate perspective distortion and noise when head is turned.
        """
        # Left eye (33 outer, 133 inner, 468 iris)
        l_outer = landmarks[LEFT_EYE_OUTER].x
        l_inner = landmarks[LEFT_EYE_INNER].x
        l_iris = landmarks[LEFT_IRIS].x
        l_width = max(1e-5, abs(l_inner - l_outer))
        left_ratio_x = max(0.0, min(1.0, (l_iris - min(l_outer, l_inner)) / l_width))

        l_top = landmarks[LEFT_EYE_TOP].y
        l_bot = landmarks[LEFT_EYE_BOTTOM].y
        l_iris_y = landmarks[LEFT_IRIS].y
        l_height = max(1e-5, abs(l_bot - l_top))
        left_ratio_y = max(0.0, min(1.0, (l_iris_y - min(l_top, l_bot)) / l_height))

        # Right eye (362 inner, 263 outer, 473 iris)
        r_inner = landmarks[RIGHT_EYE_INNER].x
        r_outer = landmarks[RIGHT_EYE_OUTER].x
        r_iris = landmarks[RIGHT_IRIS].x
        r_width = max(1e-5, abs(r_outer - r_inner))
        right_ratio_x = max(0.0, min(1.0, (r_iris - min(r_inner, r_outer)) / r_width))

        r_top = landmarks[RIGHT_EYE_TOP].y
        r_bot = landmarks[RIGHT_EYE_BOTTOM].y
        r_iris_y = landmarks[RIGHT_IRIS].y
        r_height = max(1e-5, abs(r_bot - r_top))
        right_ratio_y = max(0.0, min(1.0, (r_iris_y - min(r_top, r_bot)) / r_height))

        # Dynamic Eye Weighting based on apparent eye width:
        # When head is turned, the eye further from the camera gets foreshortened.
        # Prioritize the open, unobstructed eye facing the camera.
        total_w = l_width + r_width
        if total_w < 1e-5:
            return 0.0, 0.0

        ratio_l = l_width / total_w
        ratio_r = r_width / total_w

        if ratio_l > 0.65:
            # Head turned right: left eye is dominant, right eye is compressed
            avg_x = left_ratio_x
            avg_y = left_ratio_y
        elif ratio_r > 0.65:
            # Head turned left: right eye is dominant, left eye is compressed
            avg_x = right_ratio_x
            avg_y = right_ratio_y
        else:
            # Both eyes cleanly visible: weight smoothly by apparent width
            avg_x = left_ratio_x * ratio_l + right_ratio_x * ratio_r
            avg_y = left_ratio_y * ratio_l + right_ratio_y * ratio_r

        # Micro-deadband for physiological eye tremor (eliminates resting iris jitter and drift)
        raw_x = (avg_x - 0.5) * 2.5
        raw_y = (avg_y - 0.5) * 2.5

        if abs(raw_x) < 0.04:
            norm_x = 0.0
        else:
            norm_x = math.copysign((abs(raw_x) - 0.04) / 0.96, raw_x)

        if abs(raw_y) < 0.05:
            norm_y = 0.0
        else:
            norm_y = math.copysign((abs(raw_y) - 0.05) / 0.95, raw_y)

        return norm_x, norm_y

    def _solve_head_pose(self, landmarks, width: int, height: int) -> Tuple[float, float, float]:
        """Estimates head rotation (yaw, pitch, roll) in degrees using cv2.solvePnP with extrinsic warm-start."""
        image_points = np.array([
            (landmarks[idx].x * width, landmarks[idx].y * height)
            for idx in LANDMARK_INDICES_PNP
        ], dtype=np.float64)

        focal_length = width
        center = (width / 2.0, height / 2.0)
        camera_matrix = np.array([
            [focal_length, 0.0, center[0]],
            [0.0, focal_length, center[1]],
            [0.0, 0.0, 1.0]
        ], dtype=np.float64)
        dist_coeffs = np.zeros((4, 1), dtype=np.float64)

        use_guess = (self.prev_rvec is not None and self.prev_tvec is not None)
        success, rvec, tvec = cv2.solvePnP(
            MODEL_POINTS_3D,
            image_points,
            camera_matrix,
            dist_coeffs,
            rvec=self.prev_rvec.copy() if use_guess else None,
            tvec=self.prev_tvec.copy() if use_guess else None,
            useExtrinsicGuess=use_guess,
            flags=cv2.SOLVEPNP_ITERATIVE
        )

        if not success:
            return 0.0, 0.0, 0.0

        self.prev_rvec = rvec
        self.prev_tvec = tvec

        rmat, _ = cv2.Rodrigues(rvec)
        angles, _, _, _, _, _ = cv2.RQDecomp3x3(rmat)
        pitch = angles[0]
        yaw = angles[1]
        roll = angles[2]

        return float(yaw), float(pitch), float(roll)

    def process_frame(
        self,
        frame: np.ndarray,
        head_weight: float = 0.45,
        eye_weight: float = 0.55,
        eye_only: bool = False,
        blink_threshold: float = 0.20,
        soft_return_speed: float = 0.08,
        draw_preview: bool = True,
        clean_preview: bool = True
    ) -> TrackerResult:
        """Processes a single video frame for eye and head tracking."""
        res = TrackerResult()
        height, width = frame.shape[:2]

        if draw_preview:
            res.annotated_frame = frame.copy()

        if self._landmarker is None or self._mp is None:
            return res

        # Run FaceLandmarker inference with temporal tracking (RunningMode.VIDEO)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        now_ms = int(time.perf_counter() * 1000)
        timestamp_ms = max(self._last_timestamp_ms + 1, now_ms)
        self._last_timestamp_ms = timestamp_ms

        detection_result = self._landmarker.detect_for_video(mp_image, timestamp_ms)

        if not detection_result.face_landmarks:
            # Face lost: reset tracking outlier memories and smoothly return to center
            self.prev_raw_head_yaw = None
            self.prev_raw_head_pitch = None
            self.prev_raw_head_roll = None
            self.prev_rvec = None
            self.prev_tvec = None

            self.current_fused_yaw *= (1.0 - soft_return_speed)
            self.current_fused_pitch *= (1.0 - soft_return_speed)
            if abs(self.current_fused_yaw) < 0.05:
                self.current_fused_yaw = 0.0
            if abs(self.current_fused_pitch) < 0.05:
                self.current_fused_pitch = 0.0

            res.final_yaw = self.current_fused_yaw
            res.final_pitch = self.current_fused_pitch
            return res

        res.face_detected = True
        landmarks = detection_result.face_landmarks[0]

        # 1. Blink detection
        res.ear = self._calculate_ear(landmarks, width, height)
        res.is_blinking = res.ear < blink_threshold

        # 2. Head pose via solvePnP + Outlier Slew-Rate Limiting
        raw_yaw, raw_pitch, raw_roll = self._solve_head_pose(landmarks, width, height)

        if self.prev_raw_head_yaw is not None:
            # Physical limit: max 20 degrees delta per frame (prevents 1-frame camera glare/spike)
            max_step = 20.0
            d_yaw = raw_yaw - self.prev_raw_head_yaw
            d_pitch = raw_pitch - self.prev_raw_head_pitch
            if abs(d_yaw) > max_step:
                raw_yaw = self.prev_raw_head_yaw + math.copysign(max_step, d_yaw)
            if abs(d_pitch) > max_step:
                raw_pitch = self.prev_raw_head_pitch + math.copysign(max_step, d_pitch)

        self.prev_raw_head_yaw = raw_yaw
        self.prev_raw_head_pitch = raw_pitch
        self.prev_raw_head_roll = raw_roll

        res.head_yaw = raw_yaw
        res.head_pitch = raw_pitch
        res.head_roll = raw_roll

        # 3. Eye Iris tracking
        if not res.is_blinking:
            res.iris_norm_x, res.iris_norm_y = self._compute_iris_ratios(landmarks)
            self.last_valid_iris_x = res.iris_norm_x
            self.last_valid_iris_y = res.iris_norm_y

            if self.calibration_predictor is not None:
                try:
                    ey, ep = self.calibration_predictor(
                        res.iris_norm_x, res.iris_norm_y, res.head_yaw, res.head_pitch
                    )
                    res.eye_yaw = float(np.clip(ey, -35.0, 35.0))
                    res.eye_pitch = float(np.clip(ep, -25.0, 25.0))
                except Exception:
                    res.eye_yaw = float(np.clip(res.iris_norm_x * 20.0, -35.0, 35.0))
                    res.eye_pitch = float(np.clip(res.iris_norm_y * 15.0, -25.0, 25.0))
            else:
                res.eye_yaw = float(np.clip(res.iris_norm_x * 20.0, -35.0, 35.0))
                res.eye_pitch = float(np.clip(res.iris_norm_y * 15.0, -25.0, 25.0))

            self.last_valid_eye_yaw = res.eye_yaw
            self.last_valid_eye_pitch = res.eye_pitch
        else:
            # Hold last position during eye blink
            res.eye_yaw = self.last_valid_eye_yaw
            res.eye_pitch = self.last_valid_eye_pitch

        # 4. Dynamic Fusion of Head Pose and Eye Gaze
        if eye_only:
            fused_yaw = res.eye_yaw
            fused_pitch = res.eye_pitch
        else:
            # Dynamic Eye Dampening at extreme head angles:
            # When turning head towards mirrors (>14 deg), eyes naturally look towards monitor.
            # Smoothly transition to 100% head pose control beyond 24 deg to eliminate counter-gaze and iris noise.
            head_magnitude = math.sqrt(res.head_yaw * res.head_yaw + res.head_pitch * res.head_pitch)
            if head_magnitude <= 12.0:
                gaze_confidence = 1.0
            elif head_magnitude >= 24.0:
                gaze_confidence = 0.0
            else:
                # Smooth cosine transition
                t = (head_magnitude - 12.0) / 12.0
                gaze_confidence = 0.5 * (1.0 + math.cos(math.pi * t))

            eff_eye_w = eye_weight * gaze_confidence
            eff_head_w = 1.0 - eff_eye_w

            fused_yaw = eff_head_w * res.head_yaw + eff_eye_w * res.eye_yaw
            fused_pitch = eff_head_w * res.head_pitch + eff_eye_w * res.eye_pitch

        self.current_fused_yaw = fused_yaw
        self.current_fused_pitch = fused_pitch

        # 5. Apply re-center offsets
        res.final_yaw = fused_yaw - self.offset_yaw
        res.final_pitch = fused_pitch - self.offset_pitch

        # 6. Visualization on preview frame
        if draw_preview and res.annotated_frame is not None:
            draw_eye_markers = eye_only or eye_weight > 0.0
            if clean_preview:
                # Minimalist & clean: only subtle pupil dots
                if draw_eye_markers:
                    for iris_idx in [LEFT_IRIS, RIGHT_IRIS]:
                        if iris_idx < len(landmarks):
                            pt = (
                                int(landmarks[iris_idx].x * width),
                                int(landmarks[iris_idx].y * height),
                            )
                            cv2.circle(res.annotated_frame, pt, 3, (0, 255, 255), -1)
                            cv2.circle(res.annotated_frame, pt, 5, (0, 200, 200), 1)
            else:
                # Full debug overlay
                xs = [int(lm.x * width) for lm in landmarks]
                ys = [int(lm.y * height) for lm in landmarks]
                min_x, max_x = max(0, min(xs) - 10), min(width, max(xs) + 10)
                min_y, max_y = max(0, min(ys) - 10), min(height, max(ys) + 10)
                cv2.rectangle(res.annotated_frame, (min_x, min_y), (max_x, max_y), (0, 255, 120), 1)

                if draw_eye_markers:
                    for iris_idx in [LEFT_IRIS, RIGHT_IRIS]:
                        if iris_idx < len(landmarks):
                            pt = (
                                int(landmarks[iris_idx].x * width),
                                int(landmarks[iris_idx].y * height),
                            )
                            cv2.circle(res.annotated_frame, pt, 5, (0, 255, 255), -1)

                    for eye_pt_idx in [
                        LEFT_EYE_OUTER, LEFT_EYE_INNER, RIGHT_EYE_INNER, RIGHT_EYE_OUTER
                    ]:
                        if eye_pt_idx < len(landmarks):
                            pt = (
                                int(landmarks[eye_pt_idx].x * width),
                                int(landmarks[eye_pt_idx].y * height),
                            )
                            cv2.circle(res.annotated_frame, pt, 3, (0, 255, 0), -1)

        return res

    def close(self) -> None:
        if self._landmarker:
            try:
                self._landmarker.close()
            except Exception:
                pass
            self._landmarker = None
        self._cleanup_temp_model()
