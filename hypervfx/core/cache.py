"""Session-scoped temp and shader cache routing, with a hard size cap.

Nothing here touches the machine's settings: the variables are handed to the
game process only. When the game closes they are gone, and the cache folder on
the drive is capped so it can never quietly eat the disk.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from .paths import Layout

CACHE_VARS = (
    "TEMP",
    "TMP",
    "DXVK_STATE_CACHE_PATH",
    "DXVK_LOG_PATH",
    "__GL_SHADER_DISK_CACHE_PATH",
    "MESA_SHADER_CACHE_DIR",
    "TMPDIR",
)


def measure_write_mbps(path: Path, megabytes: int = 8) -> float:
    """Write a throwaway file to the drive and time it. 0.0 when it cannot be measured."""
    path.mkdir(parents=True, exist_ok=True)
    probe = path / ".hypervfx-speed-test"
    payload = b"\0" * (1024 * 1024)
    started = time.perf_counter()
    try:
        with probe.open("wb") as handle:
            for _ in range(max(1, megabytes)):
                handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        return 0.0
    finally:
        try:
            probe.unlink()
        except OSError:
            pass
    elapsed = max(time.perf_counter() - started, 1e-6)
    return round(megabytes / elapsed, 1)


def drive_class(mbps: float) -> str:
    """USB 2.0 tops out around 25 MB/s real writes; a game stalling on that is worse than a cache."""
    if mbps <= 0:
        return "unknown"
    if mbps < 15:
        return "slow"
    if mbps < 45:
        return "medium"
    return "fast"


def session_env(layout: Layout, session_id: str, base_env: dict | None = None,
                route_temp_to_drive: bool = True) -> tuple[dict, Path]:
    """Environment for the game.

    Persistent caches (shader/DXVK) always live on the drive - they pay for
    themselves across sessions. High-churn temp only goes there when the drive is
    fast enough to be worth it; otherwise the PC's own temp is left alone.
    """
    cache_dir = layout.session_cache(session_id)
    shader_dir = cache_dir / "shaders"
    shader_dir.mkdir(parents=True, exist_ok=True)
    env = dict(base_env if base_env is not None else os.environ)
    if route_temp_to_drive:
        env["TEMP"] = str(cache_dir)
        env["TMP"] = str(cache_dir)
        env["TMPDIR"] = str(cache_dir)
        env["DXVK_LOG_PATH"] = str(cache_dir)
    env["DXVK_STATE_CACHE_PATH"] = str(shader_dir)
    env["__GL_SHADER_DISK_CACHE_PATH"] = str(shader_dir)
    env["MESA_SHADER_CACHE_DIR"] = str(shader_dir)
    env["HYPERVFX_SESSION"] = session_id
    return env, cache_dir


def size_bytes(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


def size_mb(path: Path) -> float:
    return round(size_bytes(path) / (1024**2), 1)


def human(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:,.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:,.1f} TB"


def cleanup(cache_dir: Path) -> tuple[bool, str]:
    """Delete one session's cache. Only ever called on a path inside cache/."""
    try:
        if cache_dir.exists():
            shutil.rmtree(cache_dir, ignore_errors=True)
        return True, f"اتمسح الكاش المؤقت ({cache_dir.name})"
    except OSError as exc:
        return False, f"مقدرتش أمسح الكاش: {exc}"


def cleanup_all(layout: Layout) -> int:
    removed = 0
    if not layout.cache.exists():
        return 0
    for child in layout.cache.iterdir():
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
    return removed


def enforce_cap(layout: Layout, limit_bytes: int, keep: set[str] | None = None) -> tuple[int, list[str]]:
    """Delete the oldest cache sessions until the folder fits under the cap.

    Returns (bytes freed, names removed). The current session is never evicted.
    """
    keep = keep or set()
    if limit_bytes <= 0 or not layout.cache.exists():
        return 0, []
    sessions: list[tuple[float, Path]] = []
    for child in layout.cache.iterdir():
        if child.is_dir() and child.name not in keep:
            try:
                sessions.append((child.stat().st_mtime, child))
            except OSError:
                continue
    total = size_bytes(layout.cache)
    if total <= limit_bytes:
        return 0, []
    sessions.sort(key=lambda item: item[0])
    freed = 0
    removed: list[str] = []
    for mtime, folder in sessions:
        if total - freed <= limit_bytes:
            break
        before = size_bytes(folder)
        shutil.rmtree(folder, ignore_errors=True)
        freed += before
        removed.append(folder.name)
    return freed, removed


def touch(layout: Layout, session_id: str) -> None:
    """Mark a session folder as recently used so eviction goes oldest-first."""
    folder = layout.cache / session_id
    try:
        if folder.exists():
            os.utime(folder, (time.time(), time.time()))
    except OSError:
        pass
