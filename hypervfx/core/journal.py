"""Session journal.

Every change the engine makes is written down before it is made, together with
what it replaced. OFF replays the journal backwards. If the app is killed
mid-session the file stays marked "active", and the next start replays it
before doing anything else - that is the repair path.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .paths import Layout


@dataclass
class Op:
    kind: str
    data: dict = field(default_factory=dict)
    ts: float = field(default_factory=time.time)
    note: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Session:
    id: str
    started: float = field(default_factory=time.time)
    status: str = "active"
    boost_level: str = "NORMAL"
    game: str = ""
    ops: list[Op] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "started": self.started,
            "status": self.status,
            "boost_level": self.boost_level,
            "game": self.game,
            "ops": [op.as_dict() for op in self.ops],
        }


def new_session_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]


class Journal:
    """Write-ahead log for one session, stored on the drive next to the exe."""

    def __init__(self, layout: Layout, session: Session | None = None):
        self.layout = layout
        self.session = session or Session(id=new_session_id())

    # -- creation / loading -------------------------------------------------
    @classmethod
    def load(cls, layout: Layout) -> "Journal | None":
        path = layout.session_file
        if not path.exists():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        session = Session(
            id=raw.get("id", new_session_id()),
            started=raw.get("started", time.time()),
            status=raw.get("status", "active"),
            boost_level=raw.get("boost_level", "NORMAL"),
            game=raw.get("game", ""),
            ops=[Op(kind=o.get("kind", ""), data=o.get("data", {}), ts=o.get("ts", 0), note=o.get("note", "")) for o in raw.get("ops", [])],
        )
        return cls(layout, session)

    def save(self) -> None:
        path = self.layout.session_file
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.session.as_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)

    # -- recording ----------------------------------------------------------
    def record(self, kind: str, note: str = "", **data) -> Op:
        op = Op(kind=kind, data=data, note=note)
        self.session.ops.append(op)
        self.save()
        return op

    def close(self, keep_file: bool = False) -> None:
        self.session.status = "closed"
        if keep_file:
            self.save()
        else:
            try:
                self.layout.session_file.unlink()
            except OSError:
                pass

    @property
    def pending(self) -> bool:
        return self.session.status == "active" and bool(self.session.ops)

    def describe(self) -> list[str]:
        return [f"{op.kind}: {op.note}" for op in self.session.ops]
