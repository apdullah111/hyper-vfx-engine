"""Portable folder layout.

Everything the tool writes lives next to the exe, so when the exe sits on the
external games drive the whole product - cache, backups, profiles, wrappers,
logs - stays on that drive and nothing is installed on the PC.
"""
from __future__ import annotations

import os
from pathlib import Path

FOLDERS = ("cache", "backups", "profiles", "wrappers", "runtimes", "saves", "logs", "state")


def app_root() -> Path:
    """Folder that holds the exe (frozen) or the repo root (source checkout)."""
    override = os.environ.get("HYPERVFX_HOME")
    if override:
        return Path(override).expanduser().resolve()
    import sys

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def bundle_dir() -> Path:
    """Where read-only assets shipped inside the exe can be read from."""
    import sys

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "hypervfx" / "assets"
    return Path(__file__).resolve().parents[1] / "assets"


class Layout:
    """Directory map for one installation (one external drive)."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else app_root()

    def __repr__(self) -> str:
        return f"Layout({self.root})"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def profiles(self) -> Path:
        return self.root / "profiles"

    @property
    def wrappers(self) -> Path:
        return self.root / "wrappers"

    @property
    def runtimes(self) -> Path:
        return self.root / "runtimes"

    @property
    def saves(self) -> Path:
        return self.root / "saves"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def state(self) -> Path:
        return self.root / "state"

    @property
    def library_file(self) -> Path:
        return self.state / "library.json"

    @property
    def session_file(self) -> Path:
        return self.state / "session.json"

    @property
    def settings_file(self) -> Path:
        return self.state / "settings.json"

    def ensure(self) -> list[Path]:
        """Create the folder structure; return the folders that were created now."""
        created: list[Path] = []
        for name in FOLDERS:
            folder = self.root / name
            if not folder.exists():
                folder.mkdir(parents=True, exist_ok=True)
                created.append(folder)
        return created

    def writable(self) -> bool:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            probe = self.root / ".hypervfx-write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return True
        except OSError:
            return False

    def is_external(self) -> bool:
        """True when the exe sits on a removable/network drive (i.e. the HDD)."""
        from .winapi import drive_kind

        return drive_kind(str(self.root)) in ("removable", "network", "unknown")

    def session_cache(self, session_id: str) -> Path:
        path = self.cache / session_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def backup_dir(self, session_id: str) -> Path:
        path = self.backups / session_id
        path.mkdir(parents=True, exist_ok=True)
        return path
