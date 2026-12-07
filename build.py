"""Build script for creating standalone Oculo executable distribution.
Bundles Python, PySide6, OpenCV, MediaPipe, AI model, drivers, and assets.
"""

import argparse
import os
import shutil
import subprocess
import sys

from gazerig.icons import render_svg_icon_png


def _write_version_file(base_dir: str, build_dir: str) -> str:
    """Generates a Windows PE version resource file so Oculo.exe carries proper BYAcar metadata."""
    from gazerig import __version__, __author__, __app_name__
    parts = [int(p) for p in __version__.split(".")[:3]]
    while len(parts) < 4:
        parts.append(0)
    ver_tuple = tuple(parts[:4])
    os.makedirs(build_dir, exist_ok=True)
    ver_path = os.path.join(build_dir, "version_info.txt")
    content = f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={ver_tuple},
    prodvers={ver_tuple},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', '{__author__}'),
        StringStruct('FileDescription', '{__app_name__} - ETS2/ATS Gaze & Head Tracker'),
        StringStruct('FileVersion', '{__version__}'),
        StringStruct('InternalName', '{__app_name__}'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 {__author__}'),
        StringStruct('OriginalFilename', 'Oculo.exe'),
        StringStruct('ProductName', '{__app_name__}'),
        StringStruct('ProductVersion', '{__version__}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    with open(ver_path, "w", encoding="utf-8") as f:
        f.write(content)
    return ver_path


def _create_windows_icon(source_path: str, output_path: str) -> str:
    """Create the Windows ICO from the canonical SVG application icon."""
    from io import BytesIO
    from PIL import Image

    image = Image.open(BytesIO(render_svg_icon_png(source_path, 1080)))
    image.save(
        output_path,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return output_path


def build():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    dist_dir = os.path.join(base_dir, "dist")
    build_dir = os.path.join(base_dir, "build")
    output_app_dir = os.path.join(dist_dir, "Oculo")

    print("==================================================")
    print("        OCULO - Building Standalone EXE           ")
    print("==================================================")

    # Terminate any running Oculo.exe before cleaning/building
    try:
        subprocess.run(["powershell", "-Command", "Get-Process | Where-Object { $_.Name -like '*Oculo*' } | Stop-Process -Force"], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "Oculo.exe"], capture_output=True)
    except Exception:
        pass

    # Assets & models to include in bundle
    add_data = [
        ("models/face_landmarker.task", "models"),
        ("drivers/NPClient64.dll", "drivers"),
        ("drivers/NPClient.dll", "drivers"),
        ("assests/images", "assests/images"),
    ]

    model_path = os.path.join(base_dir, "models", "face_landmarker.task")
    if not os.path.isfile(model_path) or os.path.getsize(model_path) == 0:
        raise FileNotFoundError(
            f"Required MediaPipe model is missing or empty: {model_path}"
        )

    datas_args = []
    for src, dst in add_data:
        src_path = os.path.join(base_dir, src)
        if os.path.exists(src_path):
            datas_args.extend(["--add-data", f"{src_path};{dst}"])
        else:
            print(f"[Warning] Asset path missing: {src_path}")

    # Hidden imports and full collection of mediapipe (crucial for native C++ graphs and delegates)
    package_collections = [
        "--collect-all", "mediapipe",
        "--copy-metadata", "mediapipe",
        "--collect-all", "pygrabber",
        "--collect-data", "certifi",
    ]

    hidden_imports = [
        "--hidden-import", "mediapipe",
        "--hidden-import", "mediapipe.tasks",
        "--hidden-import", "mediapipe.tasks.python",
        "--hidden-import", "mediapipe.tasks.python.vision",
        "--hidden-import", "pygrabber",
        "--hidden-import", "pygrabber.dshow_graph",
        "--hidden-import", "comtypes",
        "--hidden-import", "comtypes.client",
        "--hidden-import", "certifi",
    ]

    # Safely exclude unused third-party and unused Qt6 modules
    # NOTE: Do NOT exclude stdlib modules like unittest/pydoc/doctest because pyparsing/matplotlib (via mediapipe) import them.
    excludes = [
        "tkinter",
        "pynput", "sklearn", "scipy",
        "PySide6.QtNetwork",
        "PySide6.QtSql", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtMultimedia",
        "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtBluetooth",
        "PySide6.QtPositioning", "PySide6.QtSensors", "PySide6.QtSerialPort",
        "PySide6.QtWebSockets", "PySide6.QtPdf", "PySide6.QtPrintSupport", "PySide6.QtTest",
    ]
    exclude_args = []
    for mod in excludes:
        exclude_args.extend(["--exclude-module", mod])

    version_file = _write_version_file(base_dir, build_dir)
    icon_path = _create_windows_icon(
        os.path.join(base_dir, "assests", "images", "oculo_icon_1080.svg"),
        os.path.join(build_dir, "oculo_icon.ico"),
    )
    manifest_path = os.path.join(base_dir, "Oculo.manifest")

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--name", "Oculo",
        "--windowed",              # No black console window for end users
        "--noconfirm",
        "--clean",
        "--onedir",                # Faster startup and reliable for large AI models
        "--noupx",                 # Avoid UPX compression (major Windows Defender false-positive trigger)
        "--version-file", version_file,
        "--manifest", manifest_path,
        "--optimize", "1",
    ] + ["--icon", icon_path] + datas_args + package_collections + hidden_imports + exclude_args + [os.path.join(base_dir, "run.py")]

    print("\nRunning PyInstaller...")
    print("Command:", " ".join(cmd))
    res = subprocess.run(cmd)

    if res.returncode == 0:
        bundled_model_paths = [
            os.path.join(output_app_dir, "models", "face_landmarker.task"),
            os.path.join(output_app_dir, "_internal", "models", "face_landmarker.task"),
        ]
        if not any(os.path.isfile(path) and os.path.getsize(path) > 0 for path in bundled_model_paths):
            raise FileNotFoundError(
                "Build completed but face_landmarker.task was not included in the output."
            )

        # Remove unused heavy Qt binaries/translations safely
        internal_dir = os.path.join(output_app_dir, "_internal")
        for rel_remove in [
            os.path.join("PySide6", "opengl32sw.dll"),
            os.path.join("PySide6", "translations"),
        ]:
            target_rm = os.path.join(internal_dir, rel_remove)
            if os.path.isfile(target_rm):
                os.remove(target_rm)
            elif os.path.isdir(target_rm):
                shutil.rmtree(target_rm, ignore_errors=True)

        # Ship application defaults rather than the developer's local preferences.
        from gazerig.config import AppConfig

        cfg_dst = os.path.join(output_app_dir, "config.json")
        import json
        with open(cfg_dst, "w", encoding="utf-8") as f:
            json.dump(AppConfig().to_dict(), f, indent=2, ensure_ascii=False)

        print("\n==================================================")
        print(" [SUCCESS] Build completed successfully!")
        print(f" Output folder: {output_app_dir}")
        print(" Run: dist\\Oculo\\Oculo.exe")
        print("==================================================")
    else:
        print("\n[ERROR] Build failed with return code:", res.returncode)
        raise SystemExit(res.returncode)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Oculo Standalone EXE Builder")
    parser.add_argument(
        "--bump",
        nargs="?",
        const="patch",
        choices=["patch", "minor", "major"],
        help="Derleme öncesinde versiyon numarasını otomatik artırır (patch/minor/major)",
    )
    args = parser.parse_args()
    if args.bump:
        from bump_version import bump_version
        bump_version(part=args.bump)
    build()
