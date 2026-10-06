"""Where the app reads its bundled files from and writes its own files to.

From source (`python main.py`) both are the project folder, as before.

In the Windows build (PyInstaller, installed by FortiVPN-Setup.exe) the app
lives in Program Files, which is read-only for the user, so `.env` and
`crash.log` go to %APPDATA%\\FortiVPN instead; the UI files are read from the
PyInstaller bundle.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

if FROZEN:
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    DATA_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "FortiVPN"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
else:
    RESOURCE_DIR = Path(__file__).resolve().parent.parent
    DATA_DIR = RESOURCE_DIR
