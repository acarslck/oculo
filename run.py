"""Convenient launcher for Oculo tracker.
Automatically switches to the project virtual environment if not already activated.
"""

import os
import sys
import subprocess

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
