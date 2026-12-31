"""Thin Windows layer.

Every call here is written so the whole engine can also run on Linux in
dry-run mode: that is how the core logic is tested without a Windows box.
Nothing in this module writes to the registry.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = os.name == "nt"


def dryrun() -> bool:
    """True when nothing may touch the real machine.

    Off by default on Windows, always on elsewhere, and forced on by
    HYPERVFX_DRYRUN=1 - which is how --selftest runs a whole session safely.
    """
    return (not IS_WINDOWS) or os.environ.get("HYPERVFX_DRYRUN") == "1"


DRYRUN = dryrun()

CREATE_NO_WINDOW = 0x08000000


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    """Run a command without a console window; return (returncode, output)."""
    if dryrun():
        return 0, f"[dry-run] {' '.join(cmd)}"
    try:
        flags = CREATE_NO_WINDOW if IS_WINDOWS else 0
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=flags,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode, out.strip()
    except FileNotFoundError:
        return 127, f"not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timeout: {' '.join(cmd)}"


def powershell_json(script: str, timeout: int = 60):
    """Run PowerShell that ends in ConvertTo-Json and parse the result."""
    if dryrun():
        return None
    rc, out = run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            script,
        ],
        timeout=timeout,
    )
    if rc != 0 or not out.strip():
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


def drive_kind(path: str) -> str:
    """Classify the drive holding `path`: fixed, removable, network, unknown."""
    if not IS_WINDOWS:
        return "unknown"
    try:
        drive = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
        kind = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(drive))
        return {
            2: "removable",
            3: "fixed",
            4: "network",
            5: "cdrom",
        }.get(kind, "unknown")
    except Exception:
        return "unknown"


def free_space_gb(path: str) -> float:
    try:
        usage = os.statvfs(path) if not IS_WINDOWS else None
        if usage is not None:
            return round(usage.f_bavail * usage.f_frsize / (1024**3), 1)
        import shutil

        return round(shutil.disk_usage(path).free / (1024**3), 1)
    except Exception:
        return 0.0


def total_ram_gb() -> float:
    """Total physical RAM, via ctypes on Windows and /proc elsewhere."""
    if IS_WINDOWS:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024**3), 1)
        except Exception:
            pass
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / (1024**2), 1)
    except OSError:
        pass
    return 0.0


def python_bits() -> int:
    return 64 if sys.maxsize > 2**32 else 32


def open_in_explorer(path: Path) -> None:
    """Reveal a folder in the OS file manager (no-op when that is impossible)."""
    if IS_WINDOWS:
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])
