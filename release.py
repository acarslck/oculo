"""Oculo - Tek Komutla Sürüm Artırma + Git Push + GitHub Release Tetikleyici (BYAcar).

Kullanım:
    python release.py              # Patch sürümünü artırır, commit + push + tag atar
    python release.py minor        # Minor sürümünü artırır, commit + push + tag atar
    python release.py major        # Major sürümünü artırır, commit + push + tag atar
    python release.py --no-bump    # Sürümü artırmadan mevcut sürümle commit + push + tag atar
    python release.py --dry-run    # Komutları çalıştırmadan önizler
"""

import argparse
import os
import subprocess
import sys
from typing import List

from bump_version import bump_version, read_current_version

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def run_git(args: List[str], dry_run: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["git"] + args
    print(f"> {' '.join(cmd)}")
    if dry_run:
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return subprocess.run(cmd, cwd=BASE_DIR, check=check, text=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Oculo otomatik git push ve GitHub Release aracı")
    parser.add_argument(
        "part",
        nargs="?",
        default="patch",
        choices=["patch", "minor", "major"],
        help="Artırılacak sürüm bileşeni (varsayılan: patch)",
    )
    parser.add_argument("--no-bump", action="store_true", help="Sürümü artırmadan mevcut sürümü kullanır")
    parser.add_argument("-m", "--message", default="", help="Özel commit mesajı")
    parser.add_argument("--dry-run", action="store_true", help="Değişiklik yapmadan komutları gösterir")
    args = parser.parse_args()

    try:
        if args.no_bump:
            maj, min_, pat = read_current_version()
            version = f"{maj}.{min_}.{pat}"
        else:
            version = bump_version(part=args.part, dry_run=args.dry_run)

        tag = f"v{version}"
        commit_msg = args.message.strip() or f"Oculo {tag}"

        run_git(["add", "."], dry_run=args.dry_run)

        # Commit only if there are staged changes
        if not args.dry_run:
            status = subprocess.run(
                ["git", "diff", "--cached", "--quiet"],
                cwd=BASE_DIR,
            )
            if status.returncode != 0:
                run_git(["commit", "-m", commit_msg], dry_run=False)
            else:
                print("[Bilgi] Commit edilecek yeni değişiklik yok, push adımına geçiliyor.")
        else:
            run_git(["commit", "-m", commit_msg], dry_run=True)

        run_git(["push", "origin", "main"], dry_run=args.dry_run)

        # Create tag if it does not already exist locally
        tag_exists = False
        if not args.dry_run:
            chk = subprocess.run(
                ["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}"],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
            )
            tag_exists = chk.returncode == 0

        if not tag_exists:
            run_git(["tag", tag], dry_run=args.dry_run)
        else:
            print(f"[Bilgi] '{tag}' etiketi zaten mevcut.")

        run_git(["push", "origin", tag], dry_run=args.dry_run)

        print(f"\n[Tamamlandı] {tag} GitHub'a gönderildi. Actions üzerinden otomatik build ve Release başlatıldı.")
        return 0
    except subprocess.CalledProcessError as exc:
        print(f"\n[Hata] Git komutu başarısız oldu (kod {exc.returncode}).", file=sys.stderr)
        return exc.returncode or 1
    except Exception as exc:
        print(f"\n[Hata] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
