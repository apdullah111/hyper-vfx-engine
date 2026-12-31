import os
import time

from hypervfx.core import cache
from hypervfx.core.paths import Layout


def make_session(layout: Layout, name: str, megabytes: int, age_seconds: int) -> None:
    folder = layout.cache / name
    folder.mkdir(parents=True, exist_ok=True)
    payload = b"x" * (megabytes * 1024 * 1024)
    (folder / "blob.bin").write_bytes(payload)
    stamp = time.time() - age_seconds
    os.utime(folder, (stamp, stamp))


def test_size_helpers(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    make_session(layout, "a", 1, 0)
    assert cache.size_bytes(layout.cache) >= 1024 * 1024
    assert cache.size_mb(layout.cache) >= 1.0
    assert cache.human(1024 * 1024) == "1.0 MB"


def test_cap_removes_oldest_first(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    make_session(layout, "old", 2, 5000)
    make_session(layout, "middle", 2, 2000)
    make_session(layout, "new", 2, 10)
    freed, removed = cache.enforce_cap(layout, limit_bytes=3 * 1024 * 1024)
    assert removed == ["old", "middle"]
    assert freed >= 4 * 1024 * 1024
    assert cache.size_bytes(layout.cache) <= 3 * 1024 * 1024


def test_cap_keeps_current_session(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    make_session(layout, "current", 2, 5000)
    make_session(layout, "other", 2, 4000)
    freed, removed = cache.enforce_cap(layout, limit_bytes=1, keep={"current"})
    assert removed == ["other"]
    assert (layout.cache / "current").exists()


def test_under_cap_does_nothing(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    make_session(layout, "one", 1, 0)
    freed, removed = cache.enforce_cap(layout, limit_bytes=100 * 1024 * 1024)
    assert (freed, removed) == (0, [])


def test_cleanup_all_removes_every_session(tmp_path):
    layout = Layout(tmp_path)
    layout.ensure()
    make_session(layout, "one", 1, 0)
    make_session(layout, "two", 1, 0)
    assert cache.cleanup_all(layout) == 2
    assert cache.size_bytes(layout.cache) == 0
