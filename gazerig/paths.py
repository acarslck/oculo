"""Centralized path and resource management for Oculo.
Handles dev mode and PyInstaller frozen standalone exe mode seamlessly.
"""

import os
import shutil
import sys

def get_base_dir() -> str:
    """Returns the root directory of the application.
    In dev mode: the repo root folder (containing run.py).
    In frozen exe mode: the folder containing Oculo.exe.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    # In dev mode, gazerig/ is one level below repo root
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_internal_dir() -> str:
    """Returns the internal bundle dir (_MEIPASS or _internal) if frozen, else repo root."""
    if getattr(sys, "frozen", False):
        if hasattr(sys, "_MEIPASS"):
            return sys._MEIPASS
        internal = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "_internal")
        if os.path.exists(internal):
            return internal
    return get_base_dir()


def resolve_resource(*relative_path_parts: str) -> str:
    """Resolves a resource path across possible locations (root, _internal, _MEIPASS)."""
    rel = os.path.join(*relative_path_parts)
    candidates = [
        os.path.join(get_base_dir(), rel),
        os.path.join(get_internal_dir(), rel),
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), rel)
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return candidates[0]


def get_model_path() -> str:
    """Returns path to face_landmarker.task."""
    # First check if it already exists in root, internal or dev
    existing = resolve_resource("models", "face_landmarker.task")
    if os.path.exists(existing):
        return existing
    # Fallback default location in base_dir
    target = os.path.join(get_base_dir(), "models", "face_landmarker.task")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    return target


def get_drivers_dir() -> str:
    """Returns path to drivers folder."""
    primary = os.path.join(get_base_dir(), "drivers")
    internal = os.path.join(get_internal_dir(), "drivers")
    os.makedirs(primary, exist_ok=True)
    # If primary is missing DLLs but internal has them, copy over
    for dll in ["NPClient64.dll", "NPClient.dll"]:
        src = os.path.join(internal, dll)
        dst = os.path.join(primary, dll)
        if os.path.exists(src) and not os.path.exists(dst):
            try:
                shutil.copy2(src, dst)
            except Exception:
                pass
    return primary


def get_config_path() -> str:
    """Returns a writable path to config.json."""
    if getattr(sys, "frozen", False):
        appdata = os.getenv("LOCALAPPDATA")
        if not appdata:
            appdata = os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(appdata, "Oculo", "config.json")

    # In development, keep settings beside the project root.
    return os.path.join(get_base_dir(), "config.json")
