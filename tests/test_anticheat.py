from pathlib import Path

from hypervfx.core import anticheat
from hypervfx.core.engine import Engine
from hypervfx.core.library import Game
from hypervfx.core.paths import Layout
from hypervfx.core.pebuild import build_pe


def game_with(tmp_path: Path, extra: str | None = None) -> tuple[Game, Path]:
    folder = tmp_path / "Games" / "RocketLeague"
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / "game.exe"
    exe.write_bytes(build_pe("x64", ("d3d11.dll", "dxgi.dll"), 1_600_000_000))
    if extra:
        target = folder / extra
        if extra.endswith("/"):
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"MZ")
    return Game(id="abc", name="RocketLeague", exe=str(exe), folder=str(folder)), folder


def test_easy_anticheat_folder_is_detected(tmp_path):
    _game, folder = game_with(tmp_path, "EasyAntiCheat/")
    found = anticheat.detect(folder)
    assert found is not None and found.vendor == "Easy Anti-Cheat"


def test_eac_launcher_executable_is_detected(tmp_path):
    _game, folder = game_with(tmp_path, "start_protected_game.exe")
    assert anticheat.detect(folder).vendor == "Easy Anti-Cheat"


def test_battleye_is_detected(tmp_path):
    _game, folder = game_with(tmp_path, "BEClient_x64.dll")
    assert anticheat.detect(folder).vendor == "BattlEye"


def test_vanguard_is_detected(tmp_path):
    _game, folder = game_with(tmp_path, "vgc.exe")
    assert anticheat.detect(folder).vendor == "Riot Vanguard"


def test_clean_game_folder_is_not_flagged(tmp_path):
    _game, folder = game_with(tmp_path)
    assert anticheat.detect(folder) is None


def test_the_message_names_the_vendor_and_is_arabic(tmp_path):
    _game, folder = game_with(tmp_path, "EasyAntiCheat/")
    detection = anticheat.detect(folder)
    assert "Easy Anti-Cheat" in detection.message
    assert "مش هيحقن" in detection.message


def test_launch_refuses_to_inject_into_a_protected_game(tmp_path):
    """The guard must refuse, not merely skip: nothing may land in the game folder."""
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    # wrappers and runtimes are available and would normally be copied
    (layout.wrappers / "dxvk" / "x64").mkdir(parents=True, exist_ok=True)
    (layout.wrappers / "dxvk" / "x64" / "d3d11.dll").write_bytes(b"dxvk")
    (layout.wrappers / "dxvk" / "x64" / "dxgi.dll").write_bytes(b"dxvk")
    (layout.runtimes / "x64").mkdir(parents=True, exist_ok=True)

    game, folder = game_with(tmp_path, "EasyAntiCheat/")
    before = {p.name for p in folder.iterdir()}

    engine = Engine(layout)
    report = engine.launch(game, "VERY HIGH", wait=False)

    after = {p.name for p in folder.iterdir()}
    assert before == after, f"files were written into a protected game folder: {after - before}"
    assert not (folder / "d3d11.dll").exists()
    assert any("Easy Anti-Cheat" in step.message for step in report.steps)
    assert any("اترفض" in step.message for step in report.steps)
    engine.shutdown()


def test_restore_removes_injected_files_when_the_game_never_starts(tmp_path):
    """A failed spawn must not leave an injected DLL in the game folder."""
    layout = Layout(tmp_path / "drive")
    layout.ensure()
    (layout.wrappers / "dxvk" / "x64").mkdir(parents=True, exist_ok=True)
    for name in ("d3d11.dll", "dxgi.dll"):
        (layout.wrappers / "dxvk" / "x64" / name).write_bytes(b"dxvk")

    game, folder = game_with(tmp_path)          # no anti-cheat: injection is allowed
    engine = Engine(layout)
    engine.launch(game, "VERY HIGH", wait=False)  # the fake exe cannot start here
    assert not (folder / "d3d11.dll").exists()
    assert not layout.session_file.exists()
