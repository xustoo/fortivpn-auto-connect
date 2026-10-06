"""Windows-only: relaunch the app elevated so `openconnect` can create the
Wintun adapter it needs (this is Windows' equivalent of macOS's `sudo`).

Normally no UAC prompt is shown: the installers (FortiVPN-Setup.exe, or
Windows\\Kurulum.bat via Windows\\register_task.ps1) register, with a single
UAC prompt, an on-demand Task Scheduler task that runs the app with highest
privileges. Shortcuts open the app normally; when it starts without admin
rights and the task launches this same copy of the app, it starts the task
and exits. The task is registered with battery restrictions disabled;
otherwise it can sit "Queued" on laptops running on battery.

This module is the fallback: if the task is missing or the app was started
by hand (`python main.py`) without admin rights, relaunch elevated via a
plain UAC prompt.
"""
from __future__ import annotations

import ctypes
import platform
import subprocess
import sys
from pathlib import Path

from core.paths import FROZEN

APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
MAIN_SCRIPT = APP_DIR / "main.py"
TASK_NAME = "FortiVPN-AutoConnect"


def is_windows() -> bool:
    return platform.system() == "Windows"


def is_admin() -> bool:
    if not is_windows():
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _task_launches_this_app() -> bool:
    """True if the scheduled task exists and runs from this app's folder, so a
    task registered for another copy of the app is never started."""
    try:
        result = subprocess.run(
            ["schtasks", "/query", "/tn", TASK_NAME, "/xml"],
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except Exception:
        return False
    if result.returncode != 0:
        return False
    expected = f"<WorkingDirectory>{APP_DIR}</WorkingDirectory>".lower()
    for encoding in ("utf-8", "oem", "mbcs"):
        if expected in result.stdout.decode(encoding, errors="replace").lower():
            return True
    return False


def _run_elevated_task() -> bool:
    """Start the elevated scheduled task registered by the installer."""
    if not _task_launches_this_app():
        return False
    try:
        result = subprocess.run(
            ["schtasks", "/run", "/tn", TASK_NAME],
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.returncode == 0
    except Exception:
        return False


def _launcher_exe() -> str:
    """Prefer pythonw.exe (no console window) next to the current interpreter."""
    if FROZEN:
        return sys.executable
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if pythonw.exists():
        return str(pythonw)
    return sys.executable


def ensure_elevated_and_relaunch_if_needed() -> bool:
    """Call at startup, before building the UI.

    Returns True when the caller should continue starting the app normally
    (either already elevated, or elevation isn't applicable on this OS).
    Returns False when the caller should exit immediately: this instance
    handed off to an elevated relaunch (or the user declined/it failed), so
    a second, elevated process is (or should be) taking over.
    """
    if not is_windows():
        return True

    if is_admin():
        return True

    if _run_elevated_task():
        return False

    shell32 = ctypes.windll.shell32
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    shell32.ShellExecuteW.argtypes = [
        ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
        ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int
    ]
    exe = _launcher_exe()
    params = None if FROZEN else f'"{MAIN_SCRIPT}"'
    try:
        result = shell32.ShellExecuteW(None, "runas", exe, params, str(APP_DIR), 1)
        code = int(result) if result is not None else 0
        if code <= 32:
            print(f"[elevation] Yükseltme başlatılamadı (hata kodu: {code}). "
                  "openconnect tünelini kurmak için yönetici yetkisi gerekir; "
                  "UAC isteminde 'Evet' seçmeniz gerekiyor.")
            return False
    except Exception as e:
        print(f"[elevation] Yükseltme çağrısı başarısız oldu: {e!r}")
        return False

    return False
