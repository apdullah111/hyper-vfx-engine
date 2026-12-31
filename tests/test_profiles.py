import json

import pytest

from hypervfx.core import profiles, undo
from hypervfx.core.journal import Journal
from hypervfx.core.paths import Layout


def build_profile(layout: Layout, name: str = "low") -> profiles.Profile:
    folder = layout.profiles / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "settings.cfg").write_text("shadows=0\n", encoding="utf-8")
    (folder / "manifest.json").write_text(
        json.dumps({"name": "Low", "files": [{"source": "settings.cfg", "target": "%GAMEDIR%/cfg/settings.cfg"}]}),
        encoding="utf-8",
    )
    profile = profiles.load_profile(folder)
    assert profile is not None
    return profile


def test_apply_then_restore(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    game_dir = tmp_path / "Game"
    target = game_dir / "cfg" / "settings.cfg"
    target.parent.mkdir(parents=True)
    target.write_text("shadows=3\n", encoding="utf-8")

    profile = build_profile(layout)
    journal = Journal(layout)
    backup_dir = layout.backup_dir(journal.session.id)
    applied, messages = profiles.apply(layout, game_dir, profile, journal, backup_dir)
    assert applied is True
    assert target.read_text(encoding="utf-8") == "shadows=0\n"

    undo.restore_all(journal)
    assert target.read_text(encoding="utf-8") == "shadows=3\n"


def test_apply_creates_missing_file_and_restore_removes_it(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    game_dir = tmp_path / "Game"
    game_dir.mkdir()
    profile = build_profile(layout)
    journal = Journal(layout)
    applied, _ = profiles.apply(layout, game_dir, profile, journal, layout.backup_dir(journal.session.id))
    assert applied is True
    created = game_dir / "cfg" / "settings.cfg"
    assert created.exists()
    undo.restore_all(journal)
    assert not created.exists()


def test_target_outside_game_folder_is_refused(tmp_path):
    game_dir = tmp_path / "Game"
    game_dir.mkdir()
    with pytest.raises(ValueError):
        profiles.resolve_target(game_dir, "%GAMEDIR%/../../etc/passwd")


def test_list_profiles(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    build_profile(layout, "one")
    build_profile(layout, "two")
    assert len(profiles.list_profiles(layout)) == 2


def test_create_example_is_loadable(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    profiles.create_example(layout)
    found = profiles.list_profiles(layout)
    assert found and found[0].files
