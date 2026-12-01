"""Background update checker for Oculo (BYAcar).
Supports both:
1. Remote GitHub Releases API check (with certifi SSL context)
2. Local live version file check (detects bump_version.py updates while app is running)
"""

import importlib
import json
import os
import re
import ssl
import threading
import urllib.request
from typing import Callable, Optional, Tuple

try:
    import certifi
except ImportError:
    certifi = None  # type: ignore

GITHUB_RELEASES_API = "https://api.github.com/repos/acarslck/oculo/releases?per_page=10"
GITHUB_RELEASES_PAGE = "https://github.com/acarslck/oculo/releases"
_INIT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "__init__.py")
_VER_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)


def parse_version(ver_str: str) -> Tuple[int, ...]:
    """Converts a version string like 'v1.2.0' or '1.2.0' into a comparable int tuple."""
    cleaned = ver_str.strip().lstrip("vV").split("-")[0]
    parts = []
    for p in cleaned.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def is_newer_version(remote_ver: str, local_ver: str) -> bool:
    """Returns True if remote_ver is strictly newer than local_ver."""
    return parse_version(remote_ver) > parse_version(local_ver)


def read_disk_version() -> Optional[str]:
    """Reads __version__ directly from gazerig/__init__.py on disk (bypasses module cache)."""
    try:
        with open(_INIT_PATH, "r", encoding="utf-8") as f:
            match = _VER_RE.search(f.read())
        return match.group(1).strip() if match else None
    except Exception:
        return None


def _build_ssl_context() -> Optional[ssl.SSLContext]:
    try:
        if certifi is not None:
            return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    try:
        return ssl.create_default_context()
    except Exception:
        return None


def check_local_update(
    running_version: str,
    on_update_found: Callable[[str, str, str], None],
) -> bool:
    """Checks if gazerig/__init__.py on disk was bumped to a newer version while running."""
    disk_ver = read_disk_version()
    if not disk_ver or not is_newer_version(disk_ver, running_version):
        return False

    try:
        from . import changelog
        importlib.reload(changelog)
        note = changelog.get_release_note(disk_ver)
        lines = [note["title"], ""] + [f"•  {item}" for item in note["highlights"]]
        notes_text = "\n".join(lines)
    except Exception:
        notes_text = f"Oculo v{disk_ver} sürümüne güncellendi."

    on_update_found(disk_ver, notes_text, "")
    return True


def _fetch_remote_update(current_version: str, timeout: float = 5.0) -> Optional[Tuple[str, str, str]]:
    """Queries GitHub Releases synchronously and returns (new_version, notes, download_url) or None."""
    try:
        ctx = _build_ssl_context()
        req = urllib.request.Request(
            GITHUB_RELEASES_API,
            headers={"User-Agent": f"Oculo/{current_version}", "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            if resp.status != 200:
                return None
            releases = json.loads(resp.read().decode("utf-8"))

        if not isinstance(releases, list):
            return None

        best_release = None
        best_tag = ""
        for rel in releases:
            if rel.get("draft") or rel.get("prerelease"):
                continue
            tag = str(rel.get("tag_name") or "").strip()
            if not tag or not is_newer_version(tag, current_version):
                continue
            if best_release is None or is_newer_version(tag, best_tag):
                best_release = rel
                best_tag = tag

        if not best_release:
            return None

        notes = str(best_release.get("body") or "").strip()
        html_url = str(best_release.get("html_url") or GITHUB_RELEASES_PAGE)
        assets = best_release.get("assets") or []
        download_url = html_url
        for asset in assets:
            name = str(asset.get("name") or "").lower()
            if name.endswith(".exe") or name.endswith(".zip"):
                download_url = str(asset.get("browser_download_url") or html_url)
                break

        return best_tag.lstrip("vV"), notes, download_url
    except Exception as e:
        try:
            from .paths import get_base_dir
            log_path = os.path.join(get_base_dir(), "oculo_error.log")
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[Updater] Check failed: {e}\n")
        except Exception:
            pass
        return None


def check_for_updates_sync(
    current_version: str,
    timeout: float = 5.0,
) -> Optional[Tuple[str, str, str]]:
    """Synchronously checks local disk & GitHub Releases before MainWindow opens."""
    local_res: Optional[Tuple[str, str, str]] = None
    if check_local_update(current_version, lambda v, n, u: None):
        disk_ver = read_disk_version()
        if disk_ver:
            try:
                from . import changelog
                importlib.reload(changelog)
                note = changelog.get_release_note(disk_ver)
                lines = [note["title"], ""] + [f"•  {item}" for item in note["highlights"]]
                notes_text = "\n".join(lines)
            except Exception:
                notes_text = f"Oculo v{disk_ver} sürümüne güncellendi."
            local_res = (disk_ver, notes_text, "")
    if local_res is not None:
        return local_res
    return _fetch_remote_update(current_version, timeout=timeout)


def check_for_updates_async(
    current_version: str,
    on_update_found: Callable[[str, str, str], None],
    timeout: float = 10.0,
) -> None:
    """Checks GitHub Releases in a background thread (and local disk version first).
    Calls on_update_found(new_version, release_notes, download_url) if a newer version exists.
    """
    if check_local_update(current_version, on_update_found):
        return

    def _worker():
        res = _fetch_remote_update(current_version, timeout=timeout)
        if res is not None:
            on_update_found(*res)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
