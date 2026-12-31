"""Small settings file kept next to the exe (state/settings.json)."""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

from .paths import Layout

DEFAULT_CACHE_LIMIT_GB = 5.0


@dataclass
class Settings:
    level: str = "NORMAL"
    cache_limit_gb: float = DEFAULT_CACHE_LIMIT_GB
    library_root: str = ""
    sound: bool = True
    pagefile_guard: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


def load(layout: Layout) -> Settings:
    path = layout.settings_file
    if not path.exists():
        return Settings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Settings()
    settings = Settings()
    for key, value in raw.items():
        if hasattr(settings, key) and isinstance(value, type(getattr(settings, key))):
            setattr(settings, key, value)
    return settings


def save(layout: Layout, settings: Settings) -> None:
    path = layout.settings_file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings.as_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
