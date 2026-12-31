"""Per-game config profiles: copy tuned settings in, restore the originals after.

A profile is a folder under profiles/ with a manifest.json that says which file
goes where. Nothing is applied unless the profile exists and the target game
folder is real, and every replaced file is backed up first.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .journal import Journal
from .paths import Layout

MANIFEST = "manifest.json"


@dataclass
class Profile:
    id: str
    name: str
    engine: str = ""
    notes: str = ""
    files: list[dict] = field(default_factory=list)
    path: Path | None = None

    @property
    def is_usable(self) -> bool:
        return bool(self.files) and self.path is not None


def load_profile(folder: Path) -> Profile | None:
    manifest = folder / MANIFEST
    if not manifest.is_file():
        return None
    try:
        raw = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    files = []
    for item in raw.get("files", []):
        if isinstance(item, dict) and item.get("source") and item.get("target"):
            files.append({"source": str(item["source"]), "target": str(item["target"])})
    return Profile(
        id=folder.name,
        name=str(raw.get("name") or folder.name),
        engine=str(raw.get("engine") or ""),
        notes=str(raw.get("notes") or ""),
        files=files,
        path=folder,
    )


def list_profiles(layout: Layout) -> list[Profile]:
    if not layout.profiles.is_dir():
        return []
    found = []
    for folder in sorted(layout.profiles.iterdir()):
        if folder.is_dir():
            profile = load_profile(folder)
            if profile:
                found.append(profile)
    return found


def resolve_target(game_dir: Path, target: str) -> Path:
    """Resolve a manifest target; %GAMEDIR% is the game folder, always."""
    cleaned = target.replace("%GAMEDIR%", str(game_dir)).replace("\\", "/")
    path = Path(cleaned)
    if not path.is_absolute():
        path = game_dir / path
    resolved = path.resolve()
    game_root = game_dir.resolve()
    if game_root not in resolved.parents and resolved != game_root:
        raise ValueError(f"المسار بيخرج بره مجلد اللعبة: {target}")
    return resolved


def apply(layout: Layout, game_dir: Path, profile: Profile, journal: Journal,
          backup_dir: Path) -> tuple[bool, list[str]]:
    """Apply one profile. Returns (applied_anything, messages)."""
    messages: list[str] = []
    applied = False
    if not profile.files:
        return False, ["البروفايل ده مفيهوش ملفات إعدادات"]
    for item in profile.files:
        source = (profile.path or Path()) / item["source"]
        if not source.is_file():
            messages.append(f"مفيش ملف اسمه {item['source']} في البروفايل")
            continue
        try:
            target = resolve_target(game_dir, item["target"])
        except ValueError as exc:
            messages.append(str(exc))
            continue
        backup_path = None
        existed = target.exists()
        if existed:
            backup_path = backup_dir / "profiles" / target.name
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_path)
        journal.record("file", note=f"إعداد {target.name} من بروفايل {profile.name}",
                       target=str(target),
                       backup=str(backup_path) if backup_path else None,
                       existed=existed)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            applied = True
            messages.append(f"اتطبق {target.name}" + (" (مع نسخة احتياطية)" if existed else ""))
        except OSError as exc:
            messages.append(f"فشل نسخ {target.name}: {exc}")
    return applied, messages


def create_example(layout: Layout) -> Path:
    """Write one documented example profile so the folder is not empty."""
    folder = layout.profiles / "example-unity-low"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(
        json.dumps(
            {
                "name": "مثال: Unity إعدادات منخفضة",
                "engine": "Unity",
                "notes": "ده مثال بس. عدّل المسارات على لعبتك، أو امسحه.",
                "files": [{"source": "quality.txt", "target": "%GAMEDIR%/quality.txt"}],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (folder / "quality.txt").write_text(
        "# مثال: ده الملف اللي بيتنسخ جوّه مجلد اللعبة\n", encoding="utf-8"
    )
    return folder
