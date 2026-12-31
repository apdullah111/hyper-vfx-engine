"""Find cover art inside a game folder, and read image sizes without libraries."""
from __future__ import annotations

import struct
from pathlib import Path

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
# Names that game installs and launchers actually use for artwork.
STRONG_HINTS = ("cover", "boxart", "box_art", "capsule", "poster", "library_600x900",
                "library_hero", "grid", "folder", "artwork")
WEAK_HINTS = ("logo", "icon", "header", "banner", "splash", "thumb")
SKIP_DIRS = {"redist", "redistributables", "_commonredist", "directx", "dotnet",
             "vcredist", "support", "docs", "manual"}


def image_size(path: Path) -> tuple[int, int]:
    """Width/height from the file header (PNG, JPEG, BMP, WEBP). (0, 0) if unknown."""
    try:
        with path.open("rb") as handle:
            head = handle.read(64)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                return struct.unpack(">II", head[16:24])
            if head[:2] == b"BM":
                width, height = struct.unpack("<ii", head[18:26])
                return abs(width), abs(height)
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                return 0, 0
            if head[:2] == b"\xff\xd8":
                handle.seek(2)
                while True:
                    marker = handle.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        return 0, 0
                    if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3):
                        handle.read(3)
                        height, width = struct.unpack(">HH", handle.read(4))
                        return width, height
                    length_bytes = handle.read(2)
                    if len(length_bytes) < 2:
                        return 0, 0
                    length = struct.unpack(">H", length_bytes)[0]
                    handle.seek(max(0, length - 2), 1)
    except OSError:
        return 0, 0
    return 0, 0


def _score(path: Path) -> float:
    name = path.name.lower()
    stem = path.stem.lower()
    score = 0.0
    if any(hint in name for hint in STRONG_HINTS):
        score += 1_000_000
    elif any(hint in name for hint in WEAK_HINTS):
        score += 100_000
    width, height = image_size(path)
    if width and height:
        score += width * height
        ratio = height / width if width else 0
        if 1.2 <= ratio <= 1.7:      # portrait, what a tile wants
            score += 400_000
        elif ratio < 0.7:            # very wide banners
            score -= 200_000
    try:
        score += min(path.stat().st_size, 3_000_000) / 1000
    except OSError:
        pass
    return score


def find_cover(game_dir: Path, max_depth: int = 2) -> Path | None:
    """Best guess at the game's artwork, from files already in its folder."""
    game_dir = Path(game_dir)
    if not game_dir.is_dir():
        return None
    base_depth = len(game_dir.parts)
    candidates: list[Path] = []
    for path in game_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXTS:
            continue
        if len(path.parts) - base_depth > max_depth:
            continue
        if any(part.lower() in SKIP_DIRS for part in path.parts):
            continue
        width, height = image_size(path)
        if width and height and (width < 64 or height < 64):
            continue  # an icon, not artwork
        try:
            if path.stat().st_size < 1024:
                continue
        except OSError:
            continue
        candidates.append(path)
        if len(candidates) > 400:
            break
    if not candidates:
        return None
    candidates.sort(key=_score, reverse=True)
    best = candidates[0]
    # A tiny logo beats nothing, but a real image beats a tiny logo.
    return best if _score(best) > 0 else None
