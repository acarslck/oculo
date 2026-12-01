"""Convenient launcher for Oculo tracker.
Automatically switches to the project virtual environment if not already activated.
"""

import os
import sys
import subprocess

# Oculo and elevated games such as ETS2/ATS must run at the same Windows
# integrity level for global hotkeys and TrackIR shared-memory output to work.
if sys.platform == "win32" and not getattr(sys, "frozen", False):
    import ctypes
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        is_admin = False

    if not is_admin:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        venv_python = os.path.join(base_dir, "venv", "Scripts", "python.exe")
        target = venv_python if os.path.exists(venv_python) else sys.executable
        params = subprocess.list2cmdline([os.path.abspath(__file__)] + sys.argv[1:])
        result = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            target,
            params,
            base_dir,
            1,
        )
        if result > 32:
            sys.exit(0)

# Auto-detect and transparently switch to the project's virtualenv if present (only in dev mode)
if not getattr(sys, "frozen", False):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    venv_python = os.path.join(base_dir, "venv", "Scripts", "python.exe")

    if os.path.exists(venv_python) and os.path.normpath(sys.executable).lower() != os.path.normpath(venv_python).lower():
        try:
            res = subprocess.run([venv_python] + sys.argv)
            sys.exit(res.returncode)
        except KeyboardInterrupt:
            sys.exit(0)

from gazerig.main import main

if __name__ == "__main__":
    main()
