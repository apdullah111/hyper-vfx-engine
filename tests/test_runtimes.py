from pathlib import Path

from hypervfx.core import runtimes, undo
from hypervfx.core.journal import Journal
from hypervfx.core.paths import Layout
from hypervfx.core.pe import read as read_pe
from hypervfx.core.pebuild import build_pe


def make_game(tmp_path: Path, imports=("kernel32.dll", "d3dx9_43.dll")) -> Path:
    game = tmp_path / "Game"
    game.mkdir()
    (game / "game.exe").write_bytes(build_pe("x86", imports))
    return game


def test_missing_library_is_detected(tmp_path):
    game = make_game(tmp_path)
    missing = runtimes.resolve_missing(game, read_pe(game / "game.exe"))
    assert "d3dx9_43.dll" in missing
    assert "kernel32.dll" not in missing


def test_core_windows_libraries_are_never_missing(tmp_path):
    game = make_game(tmp_path, ("user32.dll", "dxgi.dll", "api-ms-win-core-file-l1-1-0.dll"))
    assert runtimes.resolve_missing(game, read_pe(game / "game.exe")) == []


def test_library_present_in_game_folder_is_not_missing(tmp_path):
    game = make_game(tmp_path)
    (game / "d3dx9_43.dll").write_bytes(b"MZ")
    assert runtimes.resolve_missing(game, read_pe(game / "game.exe")) == []


def test_repair_copies_from_the_drive_and_restores(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    (layout.runtimes / "x86").mkdir(parents=True, exist_ok=True)
    (layout.runtimes / "x86" / "d3dx9_43.dll").write_bytes(b"runtime-binary")
    game = make_game(tmp_path)
    journal = Journal(layout)
    result = runtimes.repair(
        layout, game, ["d3dx9_43.dll"], "x86", journal, layout.backup_dir(journal.session.id)
    )
    assert result.copied == ["d3dx9_43.dll"]
    assert (game / "d3dx9_43.dll").read_bytes() == b"runtime-binary"
    undo.restore_all(journal)
    assert not (game / "d3dx9_43.dll").exists()


def test_repair_replaces_existing_file_and_restores_it(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    (layout.runtimes / "x86").mkdir(parents=True, exist_ok=True)
    (layout.runtimes / "x86" / "d3dx9_43.dll").write_bytes(b"new")
    game = make_game(tmp_path)
    (game / "d3dx9_43.dll").write_bytes(b"old")
    journal = Journal(layout)
    runtimes.repair(layout, game, ["d3dx9_43.dll"], "x86", journal,
                    layout.backup_dir(journal.session.id))
    assert (game / "d3dx9_43.dll").read_bytes() == b"new"
    undo.restore_all(journal)
    assert (game / "d3dx9_43.dll").read_bytes() == b"old"


def test_repair_names_what_it_cannot_fix(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    game = make_game(tmp_path)
    journal = Journal(layout)
    result = runtimes.repair(layout, game, ["d3dx9_43.dll"], "x86", journal,
                             layout.backup_dir(journal.session.id))
    assert result.ok is False
    assert "d3dx9_43.dll" in result.unavailable
    assert result.notes


def test_dotnet_gets_its_own_note(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    game = make_game(tmp_path)
    journal = Journal(layout)
    result = runtimes.repair(layout, game, ["mscoree.dll"], "x86", journal,
                             layout.backup_dir(journal.session.id))
    assert any(".NET" in note for note in result.notes)


def test_collect_from_host_behaves_per_platform(tmp_path):
    """On Windows it really harvests the installed runtimes; elsewhere it must be a safe no-op."""
    import os
    from pathlib import Path as _Path

    layout = Layout(tmp_path)
    layout.ensure()
    collected, missing = runtimes.collect_from_host(layout)
    if os.name == "nt":
        assert collected, "expected the Windows runner to have redistributable DLLs installed"
        assert all(runtimes.is_wanted(_Path(item).name) for item in collected)
        assert (layout.runtimes / "x64").is_dir()
    else:
        assert collected == []
        assert missing


def test_is_wanted_matches_the_runtime_families():
    assert runtimes.is_wanted("msvcp140.dll")
    assert runtimes.is_wanted("d3dx9_43.dll")
    assert runtimes.is_wanted("xinput1_3.dll")
    assert not runtimes.is_wanted("kernel32.dll")
    assert not runtimes.is_wanted("readme.txt")


def test_inventory_counts_both_architectures(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    (layout.runtimes / "x64").mkdir(parents=True, exist_ok=True)
    (layout.runtimes / "x64" / "msvcp140.dll").write_bytes(b"x")
    (layout.runtimes / "x86").mkdir(parents=True, exist_ok=True)
    (layout.runtimes / "x86" / "msvcp140.dll").write_bytes(b"x")
    (layout.runtimes / "x86" / "d3dx9_43.dll").write_bytes(b"x")
    assert runtimes.inventory(layout) == {"x64": 1, "x86": 2}
