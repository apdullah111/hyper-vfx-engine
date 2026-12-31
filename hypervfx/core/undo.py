"""Replay a journal backwards: put the machine back exactly as it was."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import power, saves
from .journal import Journal, Op
from .paths import Layout


@dataclass
class UndoResult:
    kind: str
    ok: bool
    message: str


def _restore_file(op: Op) -> UndoResult:
    target = Path(op.data.get("target", ""))
    backup = op.data.get("backup")
    try:
        if backup and Path(backup).exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target.unlink()
            shutil.move(str(backup), str(target))
            return UndoResult(op.kind, True, f"رجّعت الملف الأصلي: {target.name}")
        if op.data.get("existed") is False and target.exists():
            target.unlink()
            return UndoResult(op.kind, True, f"شلت الملف اللي أضفته: {target.name}")
        return UndoResult(op.kind, True, f"مفيش حاجة محتاجة ترجيع: {target.name}")
    except OSError as exc:
        return UndoResult(op.kind, False, f"فشل ترجيع {target}: {exc}")


def _restore_power(op: Op) -> UndoResult:
    before = op.data.get("before")
    if not before:
        return UndoResult(op.kind, True, "مفيش خطة طاقة مسجلة")
    ok, message = power.set_plan(before)
    return UndoResult(op.kind, ok, message)


def _restore_pagefile(op: Op) -> UndoResult:
    device = op.data.get("device")
    if not device:
        return UndoResult(op.kind, True, "مفيش pagefile مسجل")
    ok, message = power.remove_pagefile(device)
    return UndoResult(op.kind, ok, message)


def _noop(op: Op) -> UndoResult:
    # Process-scoped settings (temp vars, priority) die with the process, so
    # there is nothing on the machine to put back.
    return UndoResult(op.kind, True, "إعداد مؤقت للعملية - اترجع لوحده بقفل البرنامج")


def _restore_save_link(op: Op) -> UndoResult:
    ok, message = saves.restore(op)
    return UndoResult(op.kind, ok, message)


HANDLERS = {
    "file": _restore_file,
    "power_plan": _restore_power,
    "pagefile": _restore_pagefile,
    "env": _noop,
    "note": _noop,
    "save_link": _restore_save_link,
}


def restore_all(journal: Journal) -> list[UndoResult]:
    """Undo every recorded operation, newest first. Never raises."""
    results: list[UndoResult] = []
    for op in reversed(journal.session.ops):
        handler = HANDLERS.get(op.kind, _noop)
        try:
            results.append(handler(op))
        except Exception as exc:  # a bad op must not stop the rest of the restore
            results.append(UndoResult(op.kind, False, f"خطأ غير متوقع: {exc}"))
    return results


def recover_if_needed(layout: Layout) -> tuple[bool, list[UndoResult]]:
    """Called on every start: if a session was left open, put things back now."""
    journal = Journal.load(layout)
    if journal is None or not journal.pending:
        return False, []
    results = restore_all(journal)
    journal.close()
    return True, results
