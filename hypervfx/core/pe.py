"""Minimal PE reader: architecture, build date and imported DLLs.

The wrapper decision depends on which DirectX DLL a game actually imports, so
this reads the import table instead of guessing from the file name. Pure
Python, no dependencies, and it never writes to the file it reads.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

MACHINES = {0x014C: "x86", 0x8664: "x64", 0xAA64: "arm64", 0x01C4: "arm"}


class PEParseError(Exception):
    pass


@dataclass
class PEInfo:
    path: str = ""
    arch: str = "unknown"
    build_time: int = 0
    build_year: int = 0
    imports: list[str] = field(default_factory=list)
    graphics_dlls: list[str] = field(default_factory=list)

    @property
    def is_64bit(self) -> bool:
        return self.arch == "x64"

    @property
    def uses_d3d12(self) -> bool:
        return "d3d12.dll" in self.graphics_dlls or "d3d12core.dll" in self.graphics_dlls

    @property
    def uses_d3d11(self) -> bool:
        return any(d in self.graphics_dlls for d in ("d3d11.dll", "d3d10.dll", "d3d10_1.dll", "dxgi.dll"))

    @property
    def uses_d3d9(self) -> bool:
        return "d3d9.dll" in self.graphics_dlls

    @property
    def uses_ddraw(self) -> bool:
        return any(d in self.graphics_dlls for d in ("ddraw.dll", "d3d8.dll"))

    @property
    def directx(self) -> str:
        if self.uses_d3d12:
            return "DirectX 12"
        if self.uses_d3d11:
            return "DirectX 11"
        if self.uses_d3d9:
            return "DirectX 9"
        if self.uses_ddraw:
            return "DirectDraw / DX8"
        return "غير معروف"


def parse(data: bytes) -> PEInfo:
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise PEParseError("مش ملف ويندوز تنفيذي (MZ)")
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if e_lfanew + 24 > len(data) or data[e_lfanew : e_lfanew + 4] != b"PE\0\0":
        raise PEParseError("ترويسة PE مش سليمة")
    coff = e_lfanew + 4
    machine, nsections, timestamp = struct.unpack_from("<HHI", data, coff)
    opt_size = struct.unpack_from("<H", data, coff + 16)[0]
    opt = coff + 20
    if opt + 2 > len(data):
        raise PEParseError("ملف ناقص")
    magic = struct.unpack_from("<H", data, opt)[0]
    if magic == 0x20B:      # PE32+
        dd_off = opt + 112
    elif magic == 0x10B:    # PE32
        dd_off = opt + 96
    else:
        raise PEParseError("نوع PE غير معروف")
    nrva = struct.unpack_from("<I", data, dd_off - 4)[0] if dd_off + 4 <= len(data) else 0

    sections: list[tuple[int, int, int, int]] = []
    sec_off = opt + opt_size
    for index in range(nsections):
        off = sec_off + index * 40
        if off + 40 > len(data):
            break
        vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", data, off + 8)
        sections.append((vaddr, max(vsize, rawsize), rawptr, rawsize))

    def rva_to_offset(rva: int) -> int | None:
        for vaddr, size, rawptr, rawsize in sections:
            if vaddr <= rva < vaddr + max(size, 1):
                delta = rva - vaddr
                if delta < rawsize:
                    return rawptr + delta
        return None

    imports: list[str] = []
    if nrva >= 2 and dd_off + 16 <= len(data):
        import_rva, import_size = struct.unpack_from("<II", data, dd_off + 8)
        if import_rva:
            cursor = rva_to_offset(import_rva)
            guard = 0
            while cursor is not None and cursor + 20 <= len(data) and guard < 512:
                guard += 1
                oft, _ts, _fwd, name_rva, ft = struct.unpack_from("<IIIII", data, cursor)
                if name_rva == 0 and oft == 0 and ft == 0:
                    break
                name_off = rva_to_offset(name_rva)
                if name_off is None or name_off >= len(data):
                    break
                end = data.find(b"\0", name_off, min(len(data), name_off + 256))
                if end < 0:
                    break
                imports.append(data[name_off:end].decode("ascii", "ignore").strip().lower())
                cursor += 20

    year = 0
    if 946684800 < timestamp < 4102444800:  # 2000 .. 2100
        year = datetime.fromtimestamp(timestamp, tz=timezone.utc).year

    graphics = [
        dll
        for dll in imports
        if dll.startswith(("d3d", "dxgi", "ddraw", "opengl32", "vulkan", "gdi32", "nvapi", "amdvlk"))
    ]
    return PEInfo(
        arch=MACHINES.get(machine, "unknown"),
        build_time=timestamp,
        build_year=year,
        imports=imports,
        graphics_dlls=graphics,
    )


def read(path: str | Path, max_bytes: int = 32 * 1024 * 1024) -> PEInfo:
    path = Path(path)
    with path.open("rb") as handle:
        data = handle.read(max_bytes)
    info = parse(data)
    info.path = str(path)
    return info
