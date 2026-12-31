import pytest

from hypervfx.core.pe import PEParseError, parse
from pe_builder import build_pe


def test_reads_arch_and_imports_64bit():
    info = parse(build_pe("x64", ("KERNEL32.dll", "d3d11.dll", "dxgi.dll")))
    assert info.arch == "x64"
    assert info.uses_d3d11 is True
    assert info.uses_d3d9 is False
    assert info.directx == "DirectX 11"
    assert "kernel32.dll" in info.imports


def test_reads_arch_and_imports_32bit():
    info = parse(build_pe("x86", ("d3d9.dll",)))
    assert info.arch == "x86"
    assert info.uses_d3d9 is True
    assert info.directx == "DirectX 9"


def test_detects_dx12():
    info = parse(build_pe("x64", ("d3d12.dll", "dxgi.dll")))
    assert info.uses_d3d12 is True
    assert info.directx == "DirectX 12"


def test_build_year_from_timestamp():
    # 2016-01-01 UTC
    info = parse(build_pe("x64", ("d3d9.dll",), timestamp=1451606400))
    assert info.build_year == 2016


def test_rejects_non_pe():
    with pytest.raises(PEParseError):
        parse(b"hello world, definitely not a pe file")


def test_rejects_mz_without_pe_header():
    data = b"MZ" + b"\0" * 100
    with pytest.raises(PEParseError):
        parse(data)
