"""Build the standalone app and package it as an unsigned MSIX."""

import argparse
import glob
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

from gazerig import __version__
from gazerig.icons import render_svg_icon_png


BASE_DIR = Path(__file__).resolve().parent
DIST_DIR = BASE_DIR / "dist" / "Oculo"
PACKAGE_DIR = BASE_DIR / "MSIXPackage"
MANIFEST_PATH = BASE_DIR / "AppxManifest.xml"
ICON_PATH = BASE_DIR / "assests" / "images" / "oculo_icon_1080.svg"


def _package_version() -> str:
    parts = __version__.split(".")
    if len(parts) > 4 or not all(part.isdecimal() for part in parts):
        raise ValueError(f"MSIX requires a numeric version, got {__version__!r}")
    parts.extend(["0"] * (4 - len(parts)))
    if any(int(part) > 65535 for part in parts):
        raise ValueError(f"MSIX version components must not exceed 65535: {__version__!r}")
    return ".".join(parts)


def _find_makeappx() -> str:
    makeappx = shutil.which("makeappx.exe")
    if makeappx:
        return makeappx

    program_files = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    pattern = os.path.join(
        program_files, "Windows Kits", "10", "bin", "*", "x64", "makeappx.exe"
    )
    candidates = glob.glob(pattern)
    if not candidates:
        raise FileNotFoundError(
            "MakeAppx.exe not found. Install the Windows 10/11 SDK and run this again."
        )

    def sdk_version(path: str) -> tuple:
        version = Path(path).parents[1].name
        return tuple(int(part) for part in version.split(".") if part.isdecimal())

    return max(candidates, key=sdk_version)


def _ensure_app_is_closed() -> None:
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Oculo.exe", "/NH"],
        capture_output=True,
        text=True,
        check=True,
    )
    if "Oculo.exe" in result.stdout:
        raise RuntimeError("Close Oculo before building the MSIX.")


def _generate_package_icons(assets_dir: Path) -> None:
    if not ICON_PATH.is_file():
        raise FileNotFoundError(f"Application icon not found: {ICON_PATH}")

    from io import BytesIO
    from PIL import Image

    with Image.open(BytesIO(render_svg_icon_png(str(ICON_PATH), 1080))) as image:
        icon = image.convert("RGBA")
    resampling = Image.Resampling.LANCZOS
    assets_dir.mkdir(parents=True, exist_ok=True)
    for filename, size in (
        ("Square44x44Logo.png", 44),
        ("Square71x71Logo.png", 71),
        ("Square150x150Logo.png", 150),
        ("StoreLogo.png", 50),
    ):
        icon.resize((size, size), resampling).save(assets_dir / filename)

    wide_logo = Image.new("RGBA", (310, 150), (0, 0, 0, 0))
    wide_icon = icon.resize((150, 150), resampling)
    wide_logo.alpha_composite(wide_icon, (80, 0))
    wide_logo.save(assets_dir / "Wide310x150Logo.png")

    splash_screen = Image.new("RGBA", (620, 300), (0, 0, 0, 0))
    splash_icon = icon.resize((300, 300), resampling)
    splash_screen.alpha_composite(splash_icon, (160, 0))
    splash_screen.save(assets_dir / "SplashScreen.png")


def _prepare_package(version: str) -> None:
    exe_path = DIST_DIR / "Oculo.exe"
    if not exe_path.is_file():
        raise FileNotFoundError(f"Built application not found: {exe_path}")
    if not MANIFEST_PATH.is_file():
        raise FileNotFoundError(f"MSIX manifest not found: {MANIFEST_PATH}")
    if PACKAGE_DIR.exists():
        shutil.rmtree(PACKAGE_DIR)
    shutil.copytree(DIST_DIR, PACKAGE_DIR)
    _generate_package_icons(PACKAGE_DIR / "Assets")

    namespace = "http://schemas.microsoft.com/appx/manifest/foundation/windows10"
    ET.register_namespace("", namespace)
    ET.register_namespace("uap", "http://schemas.microsoft.com/appx/manifest/uap/windows10")
    ET.register_namespace(
        "rescap",
        "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
    )
    tree = ET.parse(MANIFEST_PATH)
    identity = tree.getroot().find(f"{{{namespace}}}Identity")
    if identity is None:
        raise ValueError(f"MSIX manifest has no Identity element: {MANIFEST_PATH}")
    identity.set("Version", version)
    tree.write(PACKAGE_DIR / "AppxManifest.xml", encoding="utf-8", xml_declaration=True)


def _validate_package(package_path: Path) -> None:
    required_files = {"[Content_Types].xml", "AppxBlockMap.xml", "AppxManifest.xml"}
    try:
        with zipfile.ZipFile(package_path) as package:
            missing_files = required_files.difference(package.namelist())
            if missing_files:
                raise RuntimeError(
                    f"MSIX package is missing required files: {', '.join(sorted(missing_files))}"
                )
            corrupt_file = package.testzip()
            if corrupt_file:
                raise RuntimeError(f"MSIX package contains a corrupt file: {corrupt_file}")
    except (OSError, zipfile.BadZipFile, zlib.error) as exc:
        raise RuntimeError(f"MSIX package validation failed: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Oculo and package it as an MSIX.")
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Package the existing dist\\Oculo build without rebuilding it.",
    )
    args = parser.parse_args()

    try:
        if not args.skip_build:
            _ensure_app_is_closed()
            subprocess.run(
                [sys.executable, str(BASE_DIR / "build.py")],
                cwd=BASE_DIR,
                check=True,
            )

        version = _package_version()
        _prepare_package(version)
        output_path = BASE_DIR / f"Oculo-v{__version__}-x64.msix"
        with tempfile.NamedTemporaryFile(
            prefix=f".{output_path.stem}.",
            suffix=".msix",
            dir=BASE_DIR,
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
        try:
            result = subprocess.run(
                [
                    _find_makeappx(),
                    "pack",
                    "/d",
                    str(PACKAGE_DIR),
                    "/p",
                    str(temp_path),
                    "/o",
                ],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
            )
            if result.returncode:
                details = result.stderr or result.stdout
                raise RuntimeError(
                    f"MakeAppx failed with exit code {result.returncode}.\n{details}"
                )
            _validate_package(temp_path)
            os.replace(temp_path, output_path)
        finally:
            if temp_path.exists():
                temp_path.unlink()
    except (FileNotFoundError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"[ERROR] MSIX build failed: {exc}", file=sys.stderr)
        return getattr(exc, "returncode", 1) or 1

    print(f"[SUCCESS] MSIX created: {output_path}")
    print("The package is unsigned; signing is required for sideload installation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
