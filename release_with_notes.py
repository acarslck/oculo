"""Collect short release notes, publish the next version, then build its MSIX."""

import json
import os
import re
import subprocess
import sys
from datetime import datetime
from typing import List, Tuple

from bump_version import compute_next_version, read_current_version

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHANGELOG_FILE = os.path.join(BASE_DIR, "gazerig", "changelog.py")

RELEASE_TITLES = {
    "patch": "Hata Düzeltmeleri ve İyileştirmeler",
    "minor": "Yeni Özellikler ve İyileştirmeler",
    "major": "Büyük Sürüm Güncellemesi",
}

COMMIT_TYPE_LABELS = {
    "feat": "Yeni özellik",
    "fix": "Hata düzeltmesi",
    "perf": "Performans iyileştirmesi",
    "refactor": "Kod iyileştirmesi",
    "docs": "Belgelendirme",
    "test": "Test güncellemesi",
    "build": "Derleme iyileştirmesi",
    "ci": "Otomasyon iyileştirmesi",
    "chore": "Bakım güncellemesi",
    "style": "Arayüz iyileştirmesi",
}


def insert_release_note(
    source: str, version: str, title: str, highlights: List[str], year: int
) -> str:
    """Insert a release note at the top of the changelog registry."""
    version_pattern = re.compile(
        r"^[ \t]*['\"]" + re.escape(version) + r"['\"]\s*:", re.MULTILINE
    )
    if version_pattern.search(source):
        raise ValueError(f"v{version} için sürüm notu zaten mevcut.")

    marker = "CHANGELOG: Dict[str, ReleaseNote] = {"
    marker_end = source.find(marker)
    if marker_end == -1:
        raise ValueError("CHANGELOG kaydı changelog.py içinde bulunamadı.")

    newline = "\r\n" if "\r\n" in source else "\n"
    lines = [
        f"    {json.dumps(version)}: {{{newline}",
        f'        "title": {json.dumps(title, ensure_ascii=False)},{newline}',
        f'        "date": {json.dumps(str(year))},{newline}',
        f'        "highlights": [{newline}',
    ]
    lines.extend(
        f"            {json.dumps(highlight, ensure_ascii=False)},{newline}"
        for highlight in highlights
    )
    lines.extend([f"        ],{newline}", f"    }},"])
    entry = newline.join(lines)

    insert_at = marker_end + len(marker)
    return source[:insert_at] + newline + entry + source[insert_at:]


def collect_release_changes() -> Tuple[List[str], List[str]]:
    """Collect commit subjects since the current release and uncommitted file paths."""
    current = ".".join(str(component) for component in read_current_version())
    current_tag = f"v{current}"
    tag_check = subprocess.run(
        ["git", "rev-parse", "--verify", f"refs/tags/{current_tag}"],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
    )
    log_args = (
        ["git", "log", "--format=%s", f"{current_tag}..HEAD"]
        if tag_check.returncode == 0
        else ["git", "log", "-10", "--format=%s"]
    )
    commits = subprocess.run(
        log_args, cwd=BASE_DIR, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    changed = subprocess.run(
        ["git", "diff", "--name-only", "HEAD"],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return commits, list(dict.fromkeys(changed + untracked))


def _format_commit_subject(subject: str) -> str:
    subject = subject.strip()
    if re.match(r"^Oculo v\d+\.\d+\.\d+", subject, re.IGNORECASE):
        return ""
    conventional = re.match(
        r"^(feat|fix|perf|refactor|docs|test|build|ci|chore|style)"
        r"(?:\([^)]*\))?!?:\s*(.+)$",
        subject,
        re.IGNORECASE,
    )
    if conventional:
        kind = conventional.group(1).lower()
        return f"{COMMIT_TYPE_LABELS[kind]}: {conventional.group(2).strip()}"
    return subject


def _describe_changed_paths(paths: List[str]) -> List[str]:
    highlights = []
    descriptions = {
        "gazerig/ui.py": "Arayüz ve kullanıcı deneyimi güncellendi.",
        "gazerig/tracker.py": "Baş ve göz takip bileşenleri güncellendi.",
        "gazerig/config.py": "Uygulama ayarları ve tema tercihleri güncellendi.",
        "gazerig/camera.py": "Kamera yönetimi güncellendi.",
        "gazerig/output.py": "Oyun entegrasyonu ve hareket aktarımı güncellendi.",
        "gazerig/calibration.py": "Kalibrasyon sistemi güncellendi.",
    }
    for path in paths:
        normalized = path.replace("\\", "/")
        description = descriptions.get(normalized)
        if description is None and normalized.startswith("gazerig/"):
            description = "Uygulama bileşenleri güncellendi."
        elif description is None and (
            normalized.startswith("tests/")
            or normalized.endswith("_test.py")
        ):
            description = "Otomatik testler güncellendi."
        elif description is None and (
            normalized.startswith("docs/")
            or normalized.lower().endswith((".md", ".html"))
        ):
            description = "Kullanım belgeleri güncellendi."
        elif description is None and (
            normalized.lower().endswith((".bat", ".spec", ".manifest"))
            or normalized.startswith("build")
        ):
            description = "Paketleme ve dağıtım ayarları güncellendi."
        if description and description not in highlights:
            highlights.append(description)
    return highlights


def generate_release_notes(
    part: str, commit_subjects: List[str], changed_paths: List[str]
) -> Tuple[str, List[str]]:
    """Create user-facing release notes without asking for manual descriptions."""
    if part not in RELEASE_TITLES:
        raise ValueError("Sürüm türü patch, minor veya major olmalı.")

    highlights = []
    for subject in commit_subjects:
        highlight = _format_commit_subject(subject)
        if highlight and highlight not in highlights:
            highlights.append(highlight)
    for highlight in _describe_changed_paths(changed_paths):
        if highlight not in highlights:
            highlights.append(highlight)

    if not highlights:
        highlights.append("Bakım ve kararlılık iyileştirmeleri yapıldı.")
    return RELEASE_TITLES[part], highlights[:8]


def run_batch(filename: str, *args: str) -> int:
    command = ["cmd.exe", "/d", "/c", "call", filename, *args]
    environment = os.environ.copy()
    if filename == "release.bat":
        environment["OCULO_RELEASE_PIPELINE"] = "1"
    return subprocess.run(command, cwd=BASE_DIR, env=environment).returncode


def main() -> int:
    try:
        part = input(
            "Sürüm türü [patch/minor/major] (varsayılan: patch): "
        ).strip().lower()
        if not part:
            part = "patch"
        if part not in ("patch", "minor", "major"):
            raise ValueError("Sürüm türü patch, minor veya major olmalı.")

        current = read_current_version()
        next_version = compute_next_version(current, part)
        version = ".".join(str(component) for component in next_version)
        commit_subjects, changed_paths = collect_release_changes()
        title, highlights = generate_release_notes(
            part, commit_subjects, changed_paths
        )
        print(f"\nOtomatik sürüm notları: {title}")
        for highlight in highlights:
            print(f"- {highlight}")

        with open(CHANGELOG_FILE, "r", encoding="utf-8", newline="") as changelog:
            source = changelog.read()
        updated = insert_release_note(
            source, version, title, highlights, datetime.now().year
        )
        with open(CHANGELOG_FILE, "w", encoding="utf-8", newline="") as changelog:
            changelog.write(updated)

        print(f"\nOculo v{version} sürüm notu eklendi.")
        print("release.bat çalıştırılıyor...")
        if run_batch("release.bat", part) != 0:
            print(
                "[Hata] release.bat başarısız oldu; MSIX oluşturulmadı.",
                file=sys.stderr,
            )
            return 1

        print("build_msix.bat çalıştırılıyor...")
        if run_batch("build_msix.bat") != 0:
            print("[Hata] build_msix.bat başarısız oldu.", file=sys.stderr)
            return 1
        print(f"\n[Tamamlandı] Oculo v{version} yayınlandı ve MSIX oluşturuldu.")
        return 0
    except (EOFError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"[Hata] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
