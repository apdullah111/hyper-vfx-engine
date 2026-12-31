"""Game library: scan a folder on the drive and remember what was found."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .paths import Layout

# Executables that are never the game itself.
SKIP_TOKENS = (
    "unins",
    "setup",
    "install",
    "vcredist",
    "dxsetup",
    "dxwebsetup",
    "dotnet",
    "redist",
    "crashreport",
    "crashhandler",
    "unitycrashhandler",
    "ue4prereqsetup",
    "ue5prereqsetup",
    "touchup",
    "activation",
    "launcher_installer",
    "easyanticheat",
    "eac_",
    "battleye",
    "beservice",
    "diagnostics",
    "report",
    "helper",
)
SKIP_EXACT = {"7za.exe", "7z.exe", "python.exe", "pythonw.exe", "steam.exe", "steamwebhelper.exe"}


@dataclass
class Game:
    id: str
    name: str
    exe: str
    folder: str
    profile: str = ""
    cover: str = ""
    verdict: str = ""
    arch: str = ""
    directx: str = ""
    build_year: int = 0
    last_seen: float = 0.0

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def exists(self) -> bool:
        return Path(self.exe).exists()


def game_id(exe: Path) -> str:
    return hashlib.sha1(str(exe).lower().encode("utf-8")).hexdigest()[:12]


def looks_like_game(exe: Path) -> bool:
    name = exe.name.lower()
    if name in SKIP_EXACT:
        return False
    if any(token in name for token in SKIP_TOKENS):
        return False
    try:
        if exe.stat().st_size < 256 * 1024:  # real game binaries are not tiny
            return False
    except OSError:
        return False
    return True


def scan(root: Path, max_depth: int = 4, limit: int = 400) -> list[Game]:
    """Walk a games folder and return plausible game executables."""
    root = Path(root)
    if not root.is_dir():
        return []
    found: list[Game] = []
    base_depth = len(root.parts)
    for current, dirs, files in os.walk(root):
        depth = len(Path(current).parts) - base_depth
        if depth > max_depth:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if not d.startswith(("$", "."))]
        for name in files:
            if not name.lower().endswith(".exe"):
                continue
            exe = Path(current) / name
            if not looks_like_game(exe):
                continue
            folder = Path(current)
            found.append(
                Game(
                    id=game_id(exe),
                    name=folder.name if folder.name else exe.stem,
                    exe=str(exe),
                    folder=str(folder),
                )
            )
            if len(found) >= limit:
                return found
    found.sort(key=lambda g: g.name.lower())
    return found


def load(layout: Layout) -> list[Game]:
    path = layout.library_file
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    games = []
    for item in raw.get("games", []):
        try:
            games.append(Game(**item))
        except TypeError:
            continue
    return games


def save(layout: Layout, games: list[Game], root: str = "") -> None:
    path = layout.library_file
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"root": root, "games": [g.as_dict() for g in games]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def library_root(layout: Layout) -> str:
    path = layout.library_file
    if not path.exists():
        return ""
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("root", "")
    except (OSError, json.JSONDecodeError):
        return ""


def merge(existing: list[Game], fresh: list[Game]) -> list[Game]:
    """Keep the profile chosen for a game when it is seen again."""
    by_id = {g.id: g for g in existing}
    merged: list[Game] = []
    for game in fresh:
        old = by_id.get(game.id)
        if old:
            game.profile = old.profile
            game.arch = old.arch or game.arch
            game.directx = old.directx or game.directx
            game.build_year = old.build_year or game.build_year
        merged.append(game)
    return merged
