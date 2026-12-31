from hypervfx.core import settings as settings_mod
from hypervfx.core.paths import Layout


def test_defaults(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    loaded = settings_mod.load(layout)
    assert loaded.cache_limit_gb == settings_mod.DEFAULT_CACHE_LIMIT_GB
    assert loaded.level == "NORMAL"
    assert loaded.sound is True


def test_roundtrip(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    saved = settings_mod.Settings(level="VERY HIGH", cache_limit_gb=12.5,
                                  library_root="/games", sound=False)
    settings_mod.save(layout, saved)
    loaded = settings_mod.load(layout)
    assert loaded.level == "VERY HIGH"
    assert loaded.cache_limit_gb == 12.5
    assert loaded.library_root == "/games"
    assert loaded.sound is False


def test_corrupt_file_falls_back(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    layout.settings_file.write_text("{not json", encoding="utf-8")
    assert settings_mod.load(layout).level == "NORMAL"
