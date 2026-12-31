from hypervfx.core.hardware import Hardware
from hypervfx.core.pe import PEInfo
from hypervfx.core.verdict import GOOD, HARD, MARGINAL, NO, build_verdict


def hw(integrated=True, vram=0.0, ram=8.0):
    return Hardware(gpu="Intel(R) UHD Graphics", gpu_integrated=integrated,
                    vram_gb=vram, ram_gb=ram, cores=4, threads=8)


def pe(dlls=("d3d9.dll",), year=2010):
    return PEInfo(arch="x86", build_year=year, graphics_dlls=list(dlls))


def test_dx12_on_integrated_is_refused(tmp_path):
    verdict = build_verdict(hw(), pe(("d3d12.dll", "dxgi.dll"), 2021), tmp_path)
    assert verdict.level == NO


def test_old_dx9_game_on_integrated_is_fine(tmp_path):
    verdict = build_verdict(hw(ram=8), pe(("d3d9.dll",), 2010), tmp_path)
    assert verdict.level == GOOD


def test_recent_dx11_on_integrated_is_hard(tmp_path):
    verdict = build_verdict(hw(ram=8), pe(("d3d11.dll", "dxgi.dll"), 2019), tmp_path)
    assert verdict.level == HARD


def test_2022_game_on_integrated_is_no(tmp_path):
    verdict = build_verdict(hw(ram=8), pe(("d3d11.dll",), 2022), tmp_path)
    assert verdict.level == NO


def test_dedicated_card_handles_recent_game(tmp_path):
    verdict = build_verdict(hw(integrated=False, vram=4.0, ram=16),
                            pe(("d3d11.dll",), 2020), tmp_path)
    assert verdict.level in (GOOD, MARGINAL)


def test_low_ram_pushes_verdict_down(tmp_path):
    verdict = build_verdict(hw(ram=4), pe(("d3d11.dll",), 2016), tmp_path)
    assert verdict.level in (HARD, NO)


def test_reasons_are_always_named(tmp_path):
    verdict = build_verdict(hw(), pe(("d3d9.dll",), 2010), tmp_path)
    assert verdict.reasons
    assert verdict.headline


def test_unknown_gpu_is_treated_as_weak():
    from hypervfx.core.hardware import is_integrated

    assert is_integrated("") is True
    assert is_integrated("Microsoft Hyper-V Video") is True
    assert is_integrated("NVIDIA GeForce GTX 1650") is False


def test_auto_level_follows_the_hardware(tmp_path):
    from hypervfx.core.engine import Engine
    from hypervfx.core.paths import Layout

    engine = Engine(Layout(tmp_path))
    engine.hw = hw(integrated=True)
    assert engine.auto_level() == "VERY HIGH"
    engine.hw = hw(integrated=False, vram=6.0, ram=16)
    assert engine.auto_level() == "LOW"
