from pathlib import Path

from hypervfx.core import saves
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


def game_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "drive" / "Games" / "Skyrim"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def test_plan_puts_the_store_inside_the_game_folder(tmp_path):
    machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    game = game_dir(tmp_path)
    plan = saves.plan(layout, "abc123", "Skyrim", game, roots=roots(tmp_path))
    assert plan.entries
    entry = plan.entries[0]
    assert entry.state == saves.MACHINE_ONLY
    assert game in entry.drive_path.parents
    assert entry.drive_path.name == "my-games"


def test_plan_reports_a_conflict_without_touching_anything(tmp_path):
    machine = machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    game = game_dir(tmp_path)
    store = game / saves.STORE_DIRNAME / "my-games"
    store.mkdir(parents=True)
    (store / "save1.sav").write_text("drive save", encoding="utf-8")

    plan = saves.plan(layout, "abc123", "Skyrim", game, roots=roots(tmp_path))
    assert plan.conflicts
    done, problems = saves.apply(layout, plan.entries, Journal(layout),
                                 layout.backup_dir("s"), choice="")
    assert done == []
    assert problems and "تعارض" in problems[0]
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "machine save"
    assert not saves.is_link(machine)


def test_apply_moves_the_saves_into_the_game_folder_and_links(tmp_path):
    machine = machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    game = game_dir(tmp_path)
    journal = Journal(layout)
    plan = saves.plan(layout, "abc123", "Skyrim", game, roots=roots(tmp_path))
    done, problems = saves.apply(layout, plan.entries, journal, layout.backup_dir(journal.session.id))
    assert done and not problems
    assert saves.is_link(machine)
    # the game writes here now, and it is inside the game folder
    assert (game / saves.STORE_DIRNAME / "my-games" / "save1.sav").read_text(encoding="utf-8") == "machine save"
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "machine save"
    assert saves.active_links(layout)


def test_the_link_survives_off_so_the_game_works_without_the_tool(tmp_path):
    machine = machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    game = game_dir(tmp_path)
    journal = Journal(layout)
    plan = saves.plan(layout, "abc123", "Skyrim", game, roots=roots(tmp_path))
    saves.apply(layout, plan.entries, journal, layout.backup_dir(journal.session.id))
    # a session ending must not tear the link down
    journal.close()
    assert saves.is_link(machine)
    assert (machine / "save1.sav").exists()


def test_restore_saves_puts_the_machine_folder_back(tmp_path):
    machine = machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    game = game_dir(tmp_path)
    journal = Journal(layout)
    plan = saves.plan(layout, "abc123", "Skyrim", game, roots=roots(tmp_path))
    saves.apply(layout, plan.entries, journal, layout.backup_dir(journal.session.id))
    done, problems = saves.restore_saves(layout)
    assert done and not problems
    assert not saves.is_link(machine)
    assert machine.is_dir()
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "machine save"
    assert saves.active_links(layout) == []


def test_conflict_choice_drive_keeps_the_machine_copy_in_backups(tmp_path):
    machine = machine_save(tmp_path)
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    game = game_dir(tmp_path)
    store = game / saves.STORE_DIRNAME / "my-games"
    store.mkdir(parents=True)
    (store / "save1.sav").write_text("drive save", encoding="utf-8")
    journal = Journal(layout)
    plan = saves.plan(layout, "abc123", "Skyrim", game, roots=roots(tmp_path))
    done, problems = saves.apply(layout, plan.entries, journal, layout.backup_dir(journal.session.id),
                                 choice="drive")
    assert done and not problems
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "drive save"
    saves.restore_saves(layout)
    assert (machine / "save1.sav").read_text(encoding="utf-8") == "machine save"


def test_plan_ignores_games_with_no_save_folder(tmp_path):
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    assert saves.plan(layout, "abc", "Nothing", game_dir(tmp_path), roots=roots(tmp_path)).entries == []


def test_link_helpers_are_safe(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    assert saves.link_dir(link, target) is True
    assert saves.is_link(link) is True
    assert saves.link_dir(link, target) is False
    assert saves.unlink_dir(link) is True
    assert target.is_dir() and not link.exists()
