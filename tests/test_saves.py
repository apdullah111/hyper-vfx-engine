from pathlib import Path

from hypervfx.core import saves, undo
from hypervfx.core.journal import Journal
from hypervfx.core.paths import Layout


def roots(tmp_path: Path) -> dict:
    home = tmp_path / "home"
    return {
        "USERPROFILE": str(home),
        "APPDATA": str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": str(home / "AppData" / "Local"),
    }


def machine_save(tmp_path: Path, name: str = "Skyrim") -> Path:
    base = Path(roots(tmp_path)["USERPROFILE"]) / "Documents" / "My Games" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "save1.sav").write_text("machine save", encoding="utf-8")
    return base


def test_plan_finds_machine_saves(tmp_path):
    machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    plan = saves.plan(layout, "abc123", "Skyrim", roots=roots(tmp_path))
    assert plan.entries
    assert plan.entries[0].state == saves.MACHINE_ONLY


def test_plan_reports_a_conflict_without_touching_anything(tmp_path):
    machine = machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    drive = layout.saves / "abc123" / "my-games"
    drive.mkdir(parents=True)
    (drive / "save1.sav").write_text("drive save", encoding="utf-8")

    plan = saves.plan(layout, "abc123", "Skyrim", roots=roots(tmp_path))
    assert plan.conflicts
    done, problems = saves.apply(layout, plan.entries, Journal(layout), layout.backup_dir("s"),
                                 choice="")
    assert done == []
    assert problems and "تعارض" in problems[0]
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "machine save"


def test_apply_then_restore_puts_the_machine_folder_back(tmp_path):
    machine = machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    journal = Journal(layout)
    plan = saves.plan(layout, "abc123", "Skyrim", roots=roots(tmp_path))
    done, problems = saves.apply(layout, plan.entries, journal, layout.backup_dir(journal.session.id))
    assert done and not problems
    assert saves.is_link(machine)
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "machine save"
    assert (layout.saves / "abc123" / "my-games" / "save1.sav").exists()

    undo.restore_all(journal)
    assert not saves.is_link(machine)
    assert machine.is_dir()
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "machine save"


def test_conflict_choice_drive_keeps_machine_copy_in_backups(tmp_path):
    machine = machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    drive = layout.saves / "abc123" / "my-games"
    drive.mkdir(parents=True)
    (drive / "save1.sav").write_text("drive save", encoding="utf-8")
    journal = Journal(layout)
    plan = saves.plan(layout, "abc123", "Skyrim", roots=roots(tmp_path))
    done, problems = saves.apply(layout, plan.entries, journal, layout.backup_dir(journal.session.id),
                                 choice="drive")
    assert done and not problems
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "drive save"
    undo.restore_all(journal)
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "machine save"


def test_plan_ignores_games_with_no_save_folder(tmp_path):
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    assert saves.plan(layout, "abc", "Nothing", roots=roots(tmp_path)).entries == []


def test_link_helpers_are_safe(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    assert saves.link_dir(link, target) is True
    assert saves.is_link(link) is True
    assert saves.link_dir(link, target) is False   # never link twice
    assert saves.unlink_dir(link) is True
    assert target.is_dir() and not link.exists()
