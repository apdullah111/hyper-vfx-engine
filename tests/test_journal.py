import json

from hypervfx.core import undo
from hypervfx.core.journal import Journal, new_session_id
from hypervfx.core.paths import Layout


def test_record_and_reload(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    journal = Journal(layout)
    journal.record("note", note="hello", value=1)
    loaded = Journal.load(layout)
    assert loaded is not None
    assert loaded.session.id == journal.session.id
    assert loaded.session.ops[0].data["value"] == 1
    assert loaded.pending is True


def test_close_removes_file(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    journal = Journal(layout)
    journal.record("note", note="x")
    journal.close()
    assert not layout.session_file.exists()
    assert Journal.load(layout) is None


def test_restore_added_file_is_deleted(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    journal = Journal(layout)
    target = tmp_path / "added.dll"
    target.write_text("new", encoding="utf-8")
    journal.record("file", note="added", target=str(target), backup=None, existed=False)
    results = undo.restore_all(journal)
    assert results[0].ok
    assert not target.exists()


def test_restore_replaced_file_brings_backup(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    journal = Journal(layout)
    target = tmp_path / "d3d9.dll"
    backup = tmp_path / "backup" / "d3d9.dll"
    backup.parent.mkdir()
    backup.write_text("original", encoding="utf-8")
    target.write_text("wrapper", encoding="utf-8")
    journal.record("file", note="replaced", target=str(target), backup=str(backup), existed=True)
    undo.restore_all(journal)
    assert target.read_text(encoding="utf-8") == "original"


def test_recovery_runs_on_start(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    journal = Journal(layout)
    target = tmp_path / "leftover.txt"
    target.write_text("x", encoding="utf-8")
    journal.record("file", note="leftover", target=str(target), backup=None, existed=False)
    journal.save()
    did, results = undo.recover_if_needed(layout)
    assert did is True
    assert results[0].ok
    assert not target.exists()
    assert not layout.session_file.exists()


def test_recovery_noop_without_session(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    did, results = undo.recover_if_needed(layout)
    assert did is False and results == []
