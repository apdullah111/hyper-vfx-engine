from pathlib import Path

from hypervfx.core import library


def make_exe(path: Path, size: int = 400_000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(b"MZ" + b"\0" * (size - 2))
    return path


def test_scan_finds_games_and_skips_installers(tmp_path):
    make_exe(tmp_path / "Skyrim" / "TESV.exe")
    make_exe(tmp_path / "Skyrim" / "unins000.exe")
    make_exe(tmp_path / "Skyrim" / "vcredist_x64.exe")
    make_exe(tmp_path / "OldGame" / "game.exe")
    games = library.scan(tmp_path)
    names = sorted(g.name for g in games)
    assert names == ["OldGame", "Skyrim"]
    exes = sorted(Path(g.exe).name for g in games)
    assert exes == ["TESV.exe", "game.exe"]


def test_scan_skips_tiny_executables(tmp_path):
    make_exe(tmp_path / "Tool" / "tool.exe", size=1000)
    assert library.scan(tmp_path) == []


def test_scan_respects_depth(tmp_path):
    make_exe(tmp_path / "a" / "b" / "c" / "d" / "e" / "deep.exe")
    assert library.scan(tmp_path, max_depth=2) == []


def test_save_and_load_roundtrip(tmp_path):
    from hypervfx.core.paths import Layout

    layout = Layout(tmp_path)
    layout.ensure()
    make_exe(tmp_path / "Game" / "game.exe")
    games = library.scan(tmp_path)
    games[0].profile = "example-unity-low"
    library.save(layout, games, str(tmp_path))
    loaded = library.load(layout)
    assert loaded[0].profile == "example-unity-low"
    assert library.library_root(layout) == str(tmp_path)


def test_merge_keeps_chosen_profile(tmp_path):
    make_exe(tmp_path / "Game" / "game.exe")
    first = library.scan(tmp_path)
    first[0].profile = "mine"
    second = library.scan(tmp_path)
    merged = library.merge(first, second)
    assert merged[0].profile == "mine"
