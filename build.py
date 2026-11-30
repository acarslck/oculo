"""Build script for creating standalone Oculo executable distribution.
Bundles Python, PySide6, OpenCV, MediaPipe, AI model, drivers, and assets.
"""

import argparse
import os
import shutil
import subprocess
import sys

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
        ("config.json", "."),
    ]

    datas_args = []
    for src, dst in add_data:
        src_path = os.path.join(base_dir, src)
        if os.path.exists(src_path):
            datas_args.extend(["--add-data", f"{src_path};{dst}"])
        else:
            print(f"[Warning] Asset path missing: {src_path}")

    icon_path = os.path.join(base_dir, "assests", "images", "oculo_icon.ico")
    icon_arg = ["--icon", icon_path] if os.path.exists(icon_path) else []

    # Hidden imports and full collection of mediapipe (crucial for native C++ graphs and delegates)
    package_collections = [
        "--collect-all", "mediapipe",
        "--copy-metadata", "mediapipe",
        "--collect-all", "pygrabber",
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
        "--hidden-import", "pynput.keyboard._win32",
        "--hidden-import", "pynput.mouse._win32",
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--name", "Oculo",
        "--windowed",              # No black console window for end users
        "--noconfirm",
        "--clean",
        "--onedir",                # Faster startup and reliable for large AI models
    ] + icon_arg + datas_args + package_collections + hidden_imports + [os.path.join(base_dir, "run.py")]

    print("\nRunning PyInstaller...")
    print("Command:", " ".join(cmd))
    res = subprocess.run(cmd)

    if res.returncode == 0:
        # Also copy drivers, models, config.json and assets directly to dist/Oculo root
        # so they are easily accessible and user-editable
        print("\nDeploying root resources to distribution folder...")
        for folder in ["drivers", "models", "assests"]:
            src_f = os.path.join(base_dir, folder)
            dst_f = os.path.join(output_app_dir, folder)
            if os.path.exists(src_f):
                os.makedirs(dst_f, exist_ok=True)
                for item in os.listdir(src_f):
                    s = os.path.join(src_f, item)
                    d = os.path.join(dst_f, item)
                    if os.path.isfile(s):
                        shutil.copy2(s, d)
                    elif os.path.isdir(s):
                        if os.path.exists(d):
                            shutil.rmtree(d)
                        shutil.copytree(s, d)

        # Copy config.json to root
        cfg_src = os.path.join(base_dir, "config.json")
        cfg_dst = os.path.join(output_app_dir, "config.json")
        if os.path.exists(cfg_src):
            shutil.copy2(cfg_src, cfg_dst)

        print("\n==================================================")
        print(" [SUCCESS] Build completed successfully!")
        print(f" Output folder: {output_app_dir}")
        print(" Run: dist\\Oculo\\Oculo.exe")
        print("==================================================")
    else:
        print("\n[ERROR] Build failed with return code:", res.returncode)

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
