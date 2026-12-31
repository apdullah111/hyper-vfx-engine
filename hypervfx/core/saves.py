"""Portable saves: keep the game's save files on the drive, not on the PC.

The shape that is safe:
  1. find the save/settings folders the game would use on this machine,
  2. copy them onto the drive once,
  3. swap the machine's folder for a link that points at the drive copy,
  4. on OFF, drop the link and put the machine's own folder back untouched.

Nothing is ever merged silently. If the machine already has saves AND the drive
already has saves for that game, the plan marks it as a conflict and the caller
has to choose; apply() will not touch a conflicting folder on its own.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .journal import Journal
from .paths import Layout

FILE_ATTRIBUTE_REPARSE_POINT = 0x400

# Where Windows games keep saves and settings. {name} is the game or engine name.
PATTERNS = (
    ("%USERPROFILE%/Saved Games/{name}", "saved-games"),
    ("%USERPROFILE%/Documents/My Games/{name}", "my-games"),
    ("%USERPROFILE%/Documents/{name}", "documents"),
    ("%LOCALAPPDATA%/{name}", "localappdata"),
    ("%APPDATA%/{name}", "roaming"),
    ("%LOCALAPPDATA%Low/{name}", "locallow"),
    ("%USERPROFILE%/AppData/LocalLow/{name}", "locallow"),
)

CONFLICT = "conflict"
MACHINE_ONLY = "machine-only"
DRIVE_ONLY = "drive-only"
EMPTY = "empty"


@dataclass
class SaveEntry:
    label: str
    machine_path: Path
    drive_path: Path
    state: str = EMPTY

    @property
    def actionable(self) -> bool:
        return self.state in (MACHINE_ONLY, DRIVE_ONLY, EMPTY)


@dataclass
class SavePlan:
    entries: list[SaveEntry] = field(default_factory=list)

    @property
    def conflicts(self) -> list[SaveEntry]:
        return [e for e in self.entries if e.state == CONFLICT]

    @property
    def has_work(self) -> bool:
        return any(e.actionable for e in self.entries)


def _expand(pattern: str, name: str, roots: dict | None = None) -> Path | None:
    """Resolve one pattern. `roots` lets tests (and other users) supply the base paths."""
    raw = pattern.replace("{name}", name)
    source = dict(os.environ)
    if roots:
        source.update(roots)
    expanded = raw
    for key, value in source.items():
        if not value:
            continue
        expanded = expanded.replace(f"%{key}%", str(value))
    if "%" in expanded:
        return None
    return Path(expanded)


def is_link(path: Path) -> bool:
    """True for a junction or a symlink (junctions are what we create on Windows)."""
    try:
        if os.path.islink(path):
            return True
        if os.name == "nt":
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            return attrs != -1 and bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)
    except Exception:
        return False
    return False


def link_dir(link: Path, target: Path) -> bool:
    """Point `link` at `target`. Junctions on Windows need no admin rights."""
    try:
        if link.exists() or is_link(link):
            return False
        link.parent.mkdir(parents=True, exist_ok=True)
        target.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(target)],
                capture_output=True, text=True, timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return result.returncode == 0
        os.symlink(target, link, target_is_directory=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def unlink_dir(link: Path) -> bool:
    """Remove the link itself, never the folder it points at."""
    try:
        if not is_link(link):
            return False
        if os.name == "nt":
            os.rmdir(link)          # removes the junction, leaves the target
        else:
            link.unlink()
        return True
    except OSError:
        return False


def _has_files(path: Path) -> bool:
    if not path.is_dir() or is_link(path):
        return False
    for _root, _dirs, files in os.walk(path):
        if files:
            return True
    return False


def drive_dir(layout: Layout, game_id: str, label: str) -> Path:
    return layout.saves / game_id / label


def plan(layout: Layout, game_id: str, name: str, extra_names: tuple[str, ...] = (),
         roots: dict | None = None) -> SavePlan:
    """Work out what would happen for this game, without changing anything."""
    result = SavePlan()
    seen: set[str] = set()
    names = [name, *[n for n in extra_names if n]]
    for candidate_name in names:
        for pattern, label in PATTERNS:
            machine_path = _expand(pattern, candidate_name, roots)
            if machine_path is None:
                continue
            key = str(machine_path).lower()
            if key in seen:
                continue
            seen.add(key)
            if not machine_path.exists() and not is_link(machine_path):
                continue
            drive_path = drive_dir(layout, game_id, label)
            machine_files = _has_files(machine_path)
            drive_files = _has_files(drive_path)
            if machine_files and drive_files:
                state = CONFLICT
            elif machine_files:
                state = MACHINE_ONLY
            elif drive_files:
                state = DRIVE_ONLY
            else:
                state = EMPTY
            result.entries.append(SaveEntry(label, machine_path, drive_path, state))
    return result


def apply(layout: Layout, entries: list[SaveEntry], journal: Journal,
          backup_dir: Path, choice: str = "") -> tuple[list[str], list[str]]:
    """Redirect the machine folders to the drive. Returns (done, problems).

    choice: "" leaves conflicts alone, "machine" wins for conflicts (copy the PC's
    saves onto the drive first), "drive" wins for conflicts (the drive copy is used).
    """
    done: list[str] = []
    problems: list[str] = []
    for entry in entries:
        if entry.state == CONFLICT and not choice:
            problems.append(
                f"تعارض في {entry.machine_path.name}: الجهاز فيه ملفات حفظ والهارد فيه ملفات حفظ. محتاج تختار."
            )
            continue
        if is_link(entry.machine_path):
            done.append(f"{entry.machine_path.name}: متوجّه للهارد بالفعل")
            continue
        backup_path: Path | None = None
        if entry.state in (MACHINE_ONLY, CONFLICT):
            if entry.state == CONFLICT and choice == "drive":
                backup_path = backup_dir / "saves" / entry.label
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                if backup_path.exists():
                    shutil.rmtree(backup_path, ignore_errors=True)
                shutil.move(str(entry.machine_path), str(backup_path))
            else:
                # copy the machine's saves onto the drive (never delete them here)
                entry.drive_path.mkdir(parents=True, exist_ok=True)
                for item in entry.machine_path.iterdir():
                    target = entry.drive_path / item.name
                    if target.exists():
                        continue
                    if item.is_dir():
                        shutil.copytree(item, target)
                    else:
                        shutil.copy2(item, target)
                backup_path = backup_dir / "saves" / entry.label
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                if backup_path.exists():
                    shutil.rmtree(backup_path, ignore_errors=True)
                shutil.move(str(entry.machine_path), str(backup_path))
        elif entry.state == DRIVE_ONLY:
            if entry.machine_path.exists():
                backup_path = backup_dir / "saves" / entry.label
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(entry.machine_path), str(backup_path))

        journal.record(
            "save_link",
            note=f"حفظ {entry.label}: {entry.machine_path} -> الهارد",
            link=str(entry.machine_path),
            target=str(entry.drive_path),
            backup=str(backup_path) if backup_path else None,
        )
        if link_dir(entry.machine_path, entry.drive_path):
            done.append(f"{entry.machine_path.name}: الحفظ بقى على الهارد")
        else:
            problems.append(f"مقدرتش أوجّه {entry.machine_path.name} للهارد")
    return done, problems


def restore(op) -> tuple[bool, str]:
    """Undo one save redirect: drop the link, put the machine's folder back."""
    link = Path(op.data.get("link", ""))
    backup = op.data.get("backup")
    try:
        unlink_dir(link)
        if backup and Path(backup).exists():
            if link.exists():
                shutil.rmtree(link, ignore_errors=True)
            shutil.move(str(backup), str(link))
            return True, f"رجّعت حفظ {link.name} زي ما كان"
        return True, f"شلت توجيه حفظ {link.name}"
    except OSError as exc:
        return False, f"مشكلة في ترجيع حفظ {link.name}: {exc}"
