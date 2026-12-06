"""Configuration management for Oculo (gazerig).
Stores user preferences, camera settings, calibration, filter parameters, and UDP target.
"""

from dataclasses import dataclass, asdict
import json
import os
import sys
import tempfile
from typing import Any, Dict


@dataclass
class AppConfig:
    # Camera settings
    camera_index: int = 0
    camera_backend: str = "DSHOW"  # DSHOW, MSMF, ANY
    frame_width: int = 640
    frame_height: int = 480
    fps: int = 60

    # Output mode: FREETRACK (Direct game memory), MOUSE (Direct camera pan)
    output_mode: str = "FREETRACK"
    udp_ip: str = "127.0.0.1"
    udp_port: int = 4242

    # Tracking fusion (Rock-solid head-dominant profile: prevents eye drift & jitter)
    head_weight: float = 0.90
    eye_weight: float = 0.10
    eye_only: bool = False
    soft_return_speed: float = 0.08  # Fraction per frame to return to center when face is lost

    # Game feel & Curves (Rock-solid highway stability, smooth mirror glances)
    deadzone_yaw: float = 1.5    # 1.5 degrees deadzone locks forward road view (zero shaking)
    deadzone_pitch: float = 1.2  # 1.2 degrees deadzone prevents vertical trembling
    sensitivity_yaw: float = 0.45 # Calm and controllable steering/cabin view
    sensitivity_pitch: float = 0.40
    curve_power_yaw: float = 1.35  # Progressive acceleration for mirrors
    curve_power_pitch: float = 1.05
    clamp_yaw: float = 90.0    # Degrees limit (ETS2 cabin limit)
    clamp_pitch: float = 45.0  # Degrees limit

    # Filtering (One Euro Filter - Ultra-smooth resting stability)
    filter_min_cutoff: float = 0.10  # Hz - eliminates resting jitter by 15x
    filter_beta: float = 0.025       # Speed coefficient - zero-lag on turns
    filter_d_cutoff: float = 1.0    # Hz derivative cutoff

    # Eye Aspect Ratio (EAR) blink detection
    blink_ear_threshold: float = 0.20

    # Shortcuts
    hotkey_recenter: str = "f9"
    hotkey_toggle_tracking: str = "f10"

    # UI preferences
    preview_enabled: bool = True
    draw_landmarks: bool = True
    clean_preview: bool = True
    calibration_file: str = "calibration_profile.json"
    theme: str = "dark"

    # Privacy & Terms onboarding notice
    privacy_notice_acknowledged: bool = False
    last_seen_version: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppConfig":
        valid_keys = cls.__dataclass_fields__.keys()
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        return cls(**filtered)


from .paths import get_config_path

CONFIG_PATH = get_config_path()


def load_config(path: str = None) -> AppConfig:
    if path is None:
        path = get_config_path()
        if getattr(sys, "frozen", False):
            # Frozen builds may expose a legacy config beside the executable.
            exe_legacy_path = os.path.join(
                os.path.dirname(os.path.abspath(sys.executable)),
                "config.json",
            )
            if not os.path.exists(path):
                for candidate in (exe_legacy_path,):
                    if os.path.isfile(candidate):
                        try:
                            with open(candidate, "r", encoding="utf-8") as f:
                                data = json.load(f)
                            config = AppConfig.from_dict(data)
                            save_config(config, path)
                            return config
                        except Exception as e:
                            print(f"[Config] Error migrating config from {candidate}: {e}")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return AppConfig.from_dict(data)
        except Exception as e:
            print(f"[Config] Error loading config from {path}: {e}. Using defaults.")
    return AppConfig()


def save_config(config: AppConfig, path: str = None) -> bool:
    if path is None:
        path = get_config_path()
    parent = os.path.dirname(path)
    temp_path = None
    try:
        if parent:
            os.makedirs(parent, exist_ok=True)

        fd, temp_path = tempfile.mkstemp(
            prefix=".oculo-",
            suffix=".json",
            dir=parent or None,
            text=True,
        )
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config.to_dict(), f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.replace(temp_path, path)
            temp_path = None
            return True
        except Exception:
            # Some packaged Windows environments may block atomic replacement
            # even though direct writes to the destination are permitted.
            with open(path, "w", encoding="utf-8") as f:
                json.dump(config.to_dict(), f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            return True
    except Exception as e:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass
        print(f"[Config] Error saving config to {path}: {e}")
        return False
