"""Automatic Game Integration module for Oculo (gazerig).
Ensures zero-configuration head tracking for ETS2, ATS, and TrackIR-compatible simulators.

Performs two automatic tasks on startup:
1. Windows Registry:
   Registers 'HKCU\\Software\\NaturalPoint\\NATURALPOINT\\NPClientLocation' -> Path to Oculo's 'drivers/' folder.
   This allows any TrackIR-aware 64-bit/32-bit game on Windows to discover the client DLL automatically.
2. Direct Steam Game Deployment:
   Reads Steam's library configuration (libraryfolders.vdf) to locate game installations across all drives.
   Deploys NPClient64.dll directly into 'Euro Truck Simulator 2/bin/win_x64' and 'American Truck Simulator/bin/win_x64'.
"""

import os
import shutil
import sys
from typing import Dict, List, Tuple
from .paths import get_drivers_dir


def register_trackir_registry(drivers_dir: str) -> bool:
    """Registers NaturalPoint TrackIR (both with space and without) and FreeTrack locations in Windows Registry.
    Automatically resets and fixes any stale or broken third-party paths.
    """
    if sys.platform != "win32":
        return False

    success = False
    try:
        import winreg
        norm_dir = os.path.normpath(drivers_dir)
        backslash_path = norm_dir + "\\"
        forwardslash_path = norm_dir.replace("\\", "/") + "/"

        # All known registry keys where games (including ETS2, ATS, Assetto Corsa) look for NPClient
        registry_targets = [
            (winreg.HKEY_CURRENT_USER, r"Software\NaturalPoint\NATURALPOINT\NPClient Location", backslash_path),
            (winreg.HKEY_CURRENT_USER, r"Software\NaturalPoint\NATURALPOINT\NPClientLocation", backslash_path),
            (winreg.HKEY_CURRENT_USER, r"Software\Freetrack\FreetrackClient", forwardslash_path),
        ]

        for root_key, subkey, path_val in registry_targets:
            try:
                with winreg.CreateKeyEx(root_key, subkey, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.SetValueEx(key, "Path", 0, winreg.REG_SZ, path_val)
            except Exception as e:
                print(f"[Integration] Warning writing {subkey}: {e}")

        print(f"[Integration] TrackIR Registry verified & reset to: {backslash_path}")
        success = True
    except Exception as e:
        print(f"[Integration] Notice: Could not write TrackIR registry: {e}")

    return success


def find_steam_libraries() -> List[str]:
    """Discovers all Steam library paths across all drives on Windows."""
    libraries = []
    if sys.platform != "win32":
        return libraries

    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
            steam_path = os.path.normpath(steam_path)
            if os.path.isdir(steam_path) and steam_path not in libraries:
                libraries.append(steam_path)

            vdf_path = os.path.join(steam_path, "steamapps", "libraryfolders.vdf")
            if os.path.exists(vdf_path):
                with open(vdf_path, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        if '"path"' in line.lower():
                            parts = line.strip().split('"')
                            if len(parts) >= 4:
                                lib = os.path.normpath(parts[3])
                                if os.path.isdir(lib) and lib not in libraries:
                                    libraries.append(lib)
    except Exception:
        pass

    # Common fallback paths
    common_fallbacks = [
        r"C:\Program Files (x86)\Steam",
        r"C:\Program Files\Steam",
        r"D:\SteamLibrary",
        r"E:\SteamLibrary",
        r"F:\SteamLibrary",
    ]
    for p in common_fallbacks:
        if os.path.isdir(p) and p not in libraries:
            libraries.append(p)

    return libraries


def auto_integrate_games() -> Dict[str, any]:
    """Scans and automatically copies NPClient64.dll into detected simulator directories.
    Returns status dictionary detailing integration results.
    """
    drivers_dir = get_drivers_dir()
    src_dll64 = os.path.join(drivers_dir, "NPClient64.dll")
    src_dll32 = os.path.join(drivers_dir, "NPClient.dll")

    results = {
        "registry_updated": False,
        "integrated_games": [],
        "libraries_checked": 0
    }

    # 1. Register Windows Registry key
    if os.path.exists(src_dll64):
        results["registry_updated"] = register_trackir_registry(drivers_dir)

    # 2. Search Steam installations
    libraries = find_steam_libraries()
    results["libraries_checked"] = len(libraries)

    target_games = [
        {
            "name": "Euro Truck Simulator 2",
            "x64_rel": os.path.join("steamapps", "common", "Euro Truck Simulator 2", "bin", "win_x64"),
            "x86_rel": os.path.join("steamapps", "common", "Euro Truck Simulator 2", "bin", "win_x86")
        },
        {
            "name": "American Truck Simulator",
            "x64_rel": os.path.join("steamapps", "common", "American Truck Simulator", "bin", "win_x64"),
            "x86_rel": os.path.join("steamapps", "common", "American Truck Simulator", "bin", "win_x86")
        }
    ]

    for lib in libraries:
        for game in target_games:
            game_name = game["name"]
            x64_dir = os.path.join(lib, game["x64_rel"])

            if os.path.isdir(x64_dir):
                dest64 = os.path.join(x64_dir, "NPClient64.dll")
                installed_now = False

                if os.path.exists(src_dll64):
                    try:
                        # Copy if missing or different
                        if not os.path.exists(dest64) or os.path.getsize(dest64) != os.path.getsize(src_dll64):
                            shutil.copy2(src_dll64, dest64)
                            installed_now = True
                            print(f"[AutoIntegration] {game_name}: NPClient64.dll successfully deployed to {x64_dir}")
                        else:
                            print(f"[AutoIntegration] {game_name}: NPClient64.dll is already verified in {x64_dir}")

                        results["integrated_games"].append({
                            "game": game_name,
                            "path": x64_dir,
                            "status": "Installed" if installed_now else "Verified"
                        })
                    except Exception as e:
                        print(f"[AutoIntegration] Could not copy DLL to {x64_dir}: {e}")

                # Optional 32-bit check
                x86_dir = os.path.join(lib, game["x86_rel"])
                if os.path.isdir(x86_dir) and os.path.exists(src_dll32):
                    dest32 = os.path.join(x86_dir, "NPClient.dll")
                    try:
                        if not os.path.exists(dest32) or os.path.getsize(dest32) != os.path.getsize(src_dll32):
                            shutil.copy2(src_dll32, dest32)
                    except Exception:
                        pass

    return results
