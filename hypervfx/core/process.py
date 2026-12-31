"""Launching the game with a clean environment and a higher priority class."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .winapi import IS_WINDOWS, dryrun

HIGH_PRIORITY_CLASS = 0x00000080
ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000
PROCESS_SET_INFORMATION = 0x0200


def raise_priority(pid: int, high: bool = True) -> tuple[bool, str]:
    """Raise one process's priority. Dies with the process; nothing persists."""
    if dryrun() or not IS_WINDOWS:
        return True, "[اختبار] كان هيرفع أولوية العملية"
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_SET_INFORMATION, False, int(pid))
        if not handle:
            return False, "مقدرتش أوصل للعملية عشان أرفع أولويتها"
        try:
            cls = HIGH_PRIORITY_CLASS if high else ABOVE_NORMAL_PRIORITY_CLASS
            ok = kernel32.SetPriorityClass(handle, cls)
            return bool(ok), "أولوية العملية بقت High" if ok else "رفض النظام رفع الأولوية"
        finally:
            kernel32.CloseHandle(handle)
    except Exception as exc:
        return False, f"خطأ في رفع الأولوية: {exc}"


def spawn(exe: Path, args: list[str] | None = None, env: dict | None = None,
          cwd: Path | None = None) -> subprocess.Popen:
    """Start the game. `env` replaces the child environment completely."""
    exe = Path(exe)
    if not exe.exists():
        raise FileNotFoundError(f"مش لاقي الملف: {exe}")
    workdir = str(cwd or exe.parent)
    full_env = dict(env) if env is not None else dict(os.environ)
    flags = 0
    if IS_WINDOWS:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    return subprocess.Popen(
        [str(exe), *(args or [])],
        cwd=workdir,
        env=full_env,
        creationflags=flags,
        close_fds=True,
    )


def is_running(proc: subprocess.Popen) -> bool:
    return proc.poll() is None


def stop(proc: subprocess.Popen, timeout: float = 8.0) -> None:
    try:
        proc.terminate()
        proc.wait(timeout=timeout)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
