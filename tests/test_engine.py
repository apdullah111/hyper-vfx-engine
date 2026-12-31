from hypervfx.core.engine import Engine
from hypervfx.core.paths import Layout


def test_first_run_creates_folders(tmp_path):
    layout = Layout(tmp_path)
    engine = Engine(layout)
    report = engine.first_run()
    assert report.ok
    for name in ("cache", "backups", "profiles", "wrappers", "logs", "state"):
        assert (tmp_path / name).is_dir()


def test_on_then_off_leaves_no_session(tmp_path):
    layout = Layout(tmp_path)
    engine = Engine(layout)
    engine.first_run()
    on = engine.prepare("VERY HIGH")
    assert on.steps
    assert engine.session_active
    assert layout.session_file.exists()

    off = engine.shutdown()
    assert not engine.session_active
    assert not layout.session_file.exists()
    assert any("رجعت" in step.message for step in off.steps)


def test_shutdown_without_session_is_harmless(tmp_path):
    engine = Engine(Layout(tmp_path))
    report = engine.shutdown()
    assert report.ok


def test_off_twice_is_harmless(tmp_path):
    layout = Layout(tmp_path)
    engine = Engine(layout)
    engine.first_run()
    engine.prepare("NORMAL")
    engine.shutdown()
    second = engine.shutdown()
    assert second.ok


def test_crash_recovery_reported(tmp_path):
    from hypervfx.core.journal import Journal

    layout = Layout(tmp_path)
    layout.ensure()
    journal = Journal(layout)
    journal.record("note", note="left open")
    journal.save()
    engine = Engine(layout)
    report = engine.recover()
    assert report.steps
