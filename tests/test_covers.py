import struct
import zlib
from pathlib import Path

from hypervfx.core.covers import find_cover, image_size


def make_png(path: Path, width: int, height: int) -> Path:
    """Write a real, tiny PNG so the header reader can be tested."""
    raw = b"".join(b"\x00" + b"\x20\x30\x40" * width for _ in range(height))

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw))
    png += chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return path


def test_image_size_reads_png_header(tmp_path):
    path = make_png(tmp_path / "x.png", 120, 200)
    assert image_size(path) == (120, 200)


def test_find_cover_prefers_cover_name(tmp_path):
    make_png(tmp_path / "logo.png", 40, 40)
    make_png(tmp_path / "cover.png", 300, 450)
    found = find_cover(tmp_path)
    assert found is not None and found.name == "cover.png"


def test_find_cover_ignores_redist(tmp_path):
    make_png(tmp_path / "redist" / "cover.png", 300, 450)
    assert find_cover(tmp_path) is None


def test_find_cover_returns_none_for_empty_folder(tmp_path):
    assert find_cover(tmp_path) is None
