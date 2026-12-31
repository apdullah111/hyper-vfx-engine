"""Portable saves that live inside the game's own folder on the drive.

The shape he asked for: a game's saves belong in the game's folder, so the drive
carries them and launching the game from that folder on any machine continues
from where he stopped.

How that is actually achieved, and what it costs:
  * the canonical store is <game folder>\\HyperVFX-Saves\\<label>
  * the PC's own save folder (Documents\\My Games, Saved Games, AppData\\...,
    LocalLow) is turned into a junction that points at that store
  * the junction is LEFT IN PLACE after the session, which is what makes the game
    keep writing to the drive even when it is started without this tool
  * the trade-off, stated plainly: while the drive is unplugged, those folders do
    not exist on the PC. Settings has one button that removes every link and puts
    the original folders back.

A game whose save path is hard-coded cannot be redirected without a link like
this; there is no way around it short of a per-game plugin. Games that accept a
save-directory argument are handled by the profile manifest instead.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .journal import Journal
from .paths import Layout

FILE_ATTRIBUTE_REPARSE_POINT = 0x400
STORE_DIRNAME = "HyperVFX-Saves"
LINKS_FILE = "save-links.json"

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
    try:
        if not is_link(link):
            return False
        if os.name == "nt":
            os.rmdir(link)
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


def store_dir(game_dir: Path, label: str) -> Path:
    return Path(game_dir) / STORE_DIRNAME / label


def plan(layout: Layout, game_id: str, name: str, game_dir: Path | None = None,
         extra_names: tuple[str, ...] = (), roots: dict | None = None) -> SavePlan:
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
            drive_path = store_dir(game_dir or layout.saves, label)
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


# -- persistent link registry ------------------------------------------------
def links_file(layout: Layout) -> Path:
    return layout.state / LINKS_FILE


def active_links(layout: Layout) -> list[dict]:
    path = links_file(layout)
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("links", [])
    except (OSError, json.JSONDecodeError):
        return []


def _save_links(layout: Layout, links: list[dict]) -> None:
    path = links_file(layout)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"links": links}, ensure_ascii=False, indent=1), encoding="utf-8")


def _remember(layout: Layout, link: Path, target: Path, backup: Path | None) -> None:
    links = [item for item in active_links(layout) if item.get("link") != str(link)]
    links.append({"link": str(link), "target": str(target),
                  "backup": str(backup) if backup else ""})
    _save_links(layout, links)


def apply(layout: Layout, entries: list[SaveEntry], journal: Journal | None,
          backup_dir: Path, choice: str = "") -> tuple[list[str], list[str]]:
    """Point the machine's save folders at the store inside the game folder.

    The link is deliberately left in place afterwards: that is what keeps the game
    writing to the drive when it is launched without this tool.
    """
    done: list[str] = []
    problems: list[str] = []
    for entry in entries:
        if entry.state == CONFLICT and not choice:
            problems.append(
                f"تعارض في {entry.machine_path.name}: الجهاز فيه ملفات حفظ واللعبة فيها ملفات حفظ. محتاج تختار."
            )
            continue
        if is_link(entry.machine_path):
            _remember(layout, entry.machine_path, entry.drive_path, None)
            done.append(f"{entry.machine_path.name}: متوجّه لفولدر اللعبة بالفعل")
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
        elif entry.state == DRIVE_ONLY and entry.machine_path.exists():
            backup_path = backup_dir / "saves" / entry.label
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(entry.machine_path), str(backup_path))

        if link_dir(entry.machine_path, entry.drive_path):
            _remember(layout, entry.machine_path, entry.drive_path, backup_path)
            done.append(f"{entry.machine_path.name}: الحفظ جوّه فولدر اللعبة على الهارد")
        else:
            problems.append(f"مقدرتش أوجّه {entry.machine_path.name} لفولدر اللعبة")
    return done, problems


def restore_saves(layout: Layout) -> tuple[list[str], list[str]]:
    """Remove every link this tool made and put the machine's own folders back."""
    done: list[str] = []
    problems: list[str] = []
    remaining: list[dict] = []
    for item in active_links(layout):
        link = Path(item.get("link", ""))
        backup = item.get("backup") or ""
        try:
            if is_link(link):
                unlink_dir(link)
            if backup and Path(backup).exists():
                if link.exists():
                    shutil.rmtree(link, ignore_errors=True)
                shutil.move(backup, str(link))
                done.append(f"رجّعت {link.name} زي ما كان")
            else:
                done.append(f"شلت ربط {link.name}")
        except OSError as exc:
            problems.append(f"{link.name}: {exc}")
            remaining.append(item)
    _save_links(layout, remaining)
    return done, problems


def restore(op) -> tuple[bool, str]:
    """Compatibility with journals written by the previous save design."""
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
