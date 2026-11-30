"""Oculo - Otomatik Versiyon Artırma Scripti (BYAcar).

Kullanım:
    python bump_version.py              # Patch sürümünü artırır (1.1.0 -> 1.1.1)
    python bump_version.py patch        # Patch sürümünü artırır (1.1.0 -> 1.1.1)
    python bump_version.py minor        # Minor sürümünü artırır (1.1.0 -> 1.2.0)
    python bump_version.py major        # Major sürümünü artırır (1.1.0 -> 2.0.0)
    python bump_version.py --set 1.2.3  # Belirli bir sürüme ayarlar
    python bump_version.py --show       # Mevcut sürümü gösterir
    python bump_version.py --dry-run    # Değişiklik yapmadan sonucu önizler
"""

import argparse
import datetime
import os
import re
import sys
from typing import Tuple

INIT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gazerig", "__init__.py")
VERSION_PATTERN = re.compile(r'^(__version__\s*=\s*["\'])(\d+)\.(\d+)\.(\d+)(["\'])', re.MULTILINE)
YEAR_PATTERN = re.compile(r'^(__release_date__\s*=\s*["\'])(\d{4})(["\'])', re.MULTILINE)


def read_current_version(init_path: str = INIT_FILE) -> Tuple[int, int, int]:
    """Reads the current semantic version tuple (major, minor, patch) from gazerig/__init__.py."""
    with open(init_path, "r", encoding="utf-8") as f:
        content = f.read()
    match = VERSION_PATTERN.search(content)
    if not match:
        raise ValueError(f"__version__ bulunamadı veya geçersiz format: {init_path}")
    return int(match.group(2)), int(match.group(3)), int(match.group(4))


def compute_next_version(current: Tuple[int, int, int], part: str) -> Tuple[int, int, int]:
    """Computes the next semantic version tuple for the given bump part."""
    major, minor, patch = current
    if part == "major":
        return major + 1, 0, 0
    if part == "minor":
        return major, minor + 1, 0
    if part == "patch":
        return major, minor, patch + 1
    raise ValueError(f"Geçersiz sürüm parçası: {part}")


def parse_explicit_version(version_str: str) -> Tuple[int, int, int]:
    """Parses and validates an explicit X.Y.Z version string."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version_str.strip())
    if not match:
        raise ValueError(f"Geçersiz sürüm formatı '{version_str}'. Beklenen format: X.Y.Z (ör. 1.2.0)")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def bump_version(part: str = "patch", explicit: str | None = None, dry_run: bool = False) -> str:
    """Updates __version__ (and __release_date__ year if needed) in gazerig/__init__.py."""
    with open(INIT_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    current = read_current_version(INIT_FILE)
    new_ver = parse_explicit_version(explicit) if explicit else compute_next_version(current, part)

    old_str = f"{current[0]}.{current[1]}.{current[2]}"
    new_str = f"{new_ver[0]}.{new_ver[1]}.{new_ver[2]}"

    if not dry_run:
        updated = VERSION_PATTERN.sub(rf"\g<1>{new_str}\g<5>", content, count=1)
        current_year = str(datetime.datetime.now().year)
        updated = YEAR_PATTERN.sub(rf"\g<1>{current_year}\g<3>", updated, count=1)
        with open(INIT_FILE, "w", encoding="utf-8") as f:
            f.write(updated)
        print(f"[Oculo] Versiyon güncellendi: v{old_str} -> v{new_str}")
    else:
        print(f"[Oculo] (Önizleme / Dry-Run) v{old_str} -> v{new_str}")

    return new_str


def main() -> int:
    parser = argparse.ArgumentParser(description="Oculo otomatik versiyon artırma aracı")
    parser.add_argument(
        "part",
        nargs="?",
        default="patch",
        choices=["patch", "minor", "major"],
        help="Artırılacak sürüm bileşeni (varsayılan: patch)",
    )
    parser.add_argument("--set", dest="explicit", help="Sürümü doğrudan X.Y.Z olarak ayarlar")
    parser.add_argument("--show", action="store_true", help="Mevcut sürümü gösterir ve çıkar")
    parser.add_argument("--dry-run", action="store_true", help="Dosyayı değiştirmeden sonucu gösterir")
    args = parser.parse_args()

    try:
        if args.show:
            cur = read_current_version()
            print(f"Mevcut Oculo sürümü: v{cur[0]}.{cur[1]}.{cur[2]}")
            return 0
        bump_version(part=args.part, explicit=args.explicit, dry_run=args.dry_run)
        return 0
    except Exception as exc:
        print(f"[Hata] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
