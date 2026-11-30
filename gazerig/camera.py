"""Camera capture module for Oculo (gazerig).
Designed strictly for ultra-low latency:
- Threaded background capture with zero queuing (always stores ONLY the latest frame)
- Windows DirectShow (CAP_DSHOW) or Media Foundation (CAP_MSMF)
- FourCC MJPG format request for high FPS (60 FPS capable webcams)
- Hardware buffer size set to 1
- High-precision timestamping (time.perf_counter) for accurate end-to-end latency measurement
"""

import threading
import time
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np


class CameraCapture:
    def __init__(
        self,
        camera_index: int = 0,
        backend: str = "DSHOW",
        width: int = 640,
        height: int = 480,
        fps: int = 60
    ) -> None:
        self.camera_index = camera_index
        self.backend_str = backend.upper()
        self.width = width
        self.height = height
        self.fps = fps

        self._cap: Optional[cv2.VideoCapture] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._lock = threading.Lock()

        # Latest frame storage (Atomic overwrite, zero queue)
        self._latest_frame: Optional[np.ndarray] = None
        self._latest_timestamp: float = 0.0
        self._frame_id: int = 0
        self._actual_fps: float = 0.0
        self._actual_width: int = width
        self._actual_height: int = height

    def _get_backend_flag(self) -> int:
        if self.backend_str == "DSHOW":
            return cv2.CAP_DSHOW
        elif self.backend_str == "MSMF":
            return cv2.CAP_MSMF
        return cv2.CAP_ANY

    def start(self) -> bool:
        if self._running:
            return True

        backend_flag = self._get_backend_flag()
        print(f"[Camera] Opening camera {self.camera_index} with backend {self.backend_str}...")
        self._cap = cv2.VideoCapture(self.camera_index, backend_flag)

        if not self._cap.isOpened():
            print(f"[Camera] Failed to open camera {self.camera_index} with {self.backend_str}. Trying default...")
            self._cap = cv2.VideoCapture(self.camera_index, cv2.CAP_ANY)
            if not self._cap.isOpened():
                print(f"[Camera] Error: Could not open camera {self.camera_index}.")
                return False

        # Request MJPG FourCC for high frame rate support without USB 2.0 bandwidth bottlenecks
        try:
            fourcc = cv2.VideoWriter_fourcc(*"MJPG")
            self._cap.set(cv2.CAP_PROP_FOURCC, fourcc)
        except Exception as e:
            print(f"[Camera] Notice: Could not set MJPG FourCC: {e}")

        # Set resolution, frame rate and minimize internal hardware buffer size
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self._cap.set(cv2.CAP_PROP_FPS, self.fps)
        try:
            self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass

        self._actual_width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH) or self.width)
        self._actual_height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or self.height)
        self._actual_fps = float(self._cap.get(cv2.CAP_PROP_FPS) or self.fps)
        print(f"[Camera] Camera ready: {self._actual_width}x{self._actual_height} @ {self._actual_fps:.1f} FPS")

        self._running = True
        self._thread = threading.Thread(target=self._capture_loop, name="CameraCaptureThread", daemon=True)
        self._thread.start()
        return True

    def _capture_loop(self) -> None:
        """Dedicated high-priority loop grabbing frames as fast as the camera hardware delivers."""
        while self._running and self._cap is not None:
            ret, frame = self._cap.read()
            capture_ts = time.perf_counter()

            if not ret or frame is None:
                time.sleep(0.005)
                continue

            with self._lock:
                self._latest_frame = frame
                self._latest_timestamp = capture_ts
                self._frame_id += 1

    def get_latest_frame(self, last_seen_id: int = -1) -> Tuple[Optional[np.ndarray], float, int]:
        """Returns the latest captured frame and its capture timestamp.
        If no new frame has arrived since last_seen_id, returns (None, timestamp, last_seen_id).
        Zero copy: the caller should avoid mutating the returned array if not needed.
        """
        with self._lock:
            if self._frame_id == last_seen_id or self._latest_frame is None:
                return None, self._latest_timestamp, self._frame_id
            return self._latest_frame, self._latest_timestamp, self._frame_id

    def is_running(self) -> bool:
        return self._running

    def get_dimensions(self) -> Tuple[int, int]:
        return self._actual_width, self._actual_height

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

        if self._cap:
            self._cap.release()
            self._cap = None

        with self._lock:
            self._latest_frame = None

    @staticmethod
    def list_cameras(max_tested: int = 8, active_index: Optional[int] = None) -> List[Dict[str, any]]:
        """Enumerates connected camera devices on Windows with detailed hardware names.
        Detects webcams, smartphones (Phone Link, DroidCam, Iriun, Camo, etc.), and virtual cameras.
        Does not disrupt active camera capture streams.
        """
        cameras = []
        device_names = []

        # 1. Primary method: Windows DirectShow enumeration (exact 1:1 match with CAP_DSHOW indices)
        try:
            from pygrabber.dshow_graph import FilterGraph
            device_names = FilterGraph().get_input_devices()
        except Exception as e:
            # Fallback if pygrabber fails
            pass

        # 2. Secondary method: Windows PnP / CIM query if DirectShow enumeration had no results
        if not device_names:
            try:
                import subprocess
                cmd = "Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPClass -in @('Camera', 'Image') } | Select-Object -ExpandProperty Caption"
                res = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=2)
                if res.returncode == 0:
                    lines = [ln.strip() for ln in res.stdout.strip().splitlines() if ln.strip()]
                    if lines:
                        device_names = lines
            except Exception:
                pass

        if device_names:
            phone_keywords = [
                "phone", "s25", "s24", "s23", "s22", "s21", "galaxy", "iphone", 
                "droidcam", "iriun", "camo", "epoccam", "ivcam", "telefon", "android"
            ]
            virtual_keywords = [
                "virtual", "animaze", "obs-camera", "obs virtual", "splitcam", 
                "manycam", "snap camera", "vysor", "streamlabs"
            ]

            for idx, raw_name in enumerate(device_names):
                lower_name = raw_name.lower()
                if any(k in lower_name for k in phone_keywords):
                    tag = "📱 [Telefon]"
                    cam_type = "phone"
                elif any(k in lower_name for k in virtual_keywords):
                    tag = "🎭 [Sanal]"
                    cam_type = "virtual"
                else:
                    tag = "📷 [Webcam]"
                    cam_type = "webcam"

                active_indicator = " (Aktif)" if (active_index is not None and idx == active_index) else ""
                display_label = f"{tag} {raw_name}{active_indicator}"

                cameras.append({
                    "index": idx,
                    "name": display_label,
                    "raw_name": raw_name,
                    "type": cam_type
                })
            return cameras

        # 3. Tertiary fallback: Quick hardware probe (safe if active_index is respected)
        for i in range(max_tested):
            if active_index is not None and i == active_index:
                cameras.append({"index": i, "name": f"📷 Kamera {i} (Aktif)", "raw_name": f"Kamera {i}", "type": "webcam"})
                continue
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if cap.isOpened():
                cameras.append({"index": i, "name": f"📷 Kamera {i}", "raw_name": f"Kamera {i}", "type": "webcam"})
                cap.release()

        if not cameras:
            cameras.append({"index": 0, "name": "📷 Kamera 0 (Varsayılan)", "raw_name": "Kamera 0", "type": "webcam"})

        return cameras
