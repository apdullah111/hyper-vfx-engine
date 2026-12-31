"""Builds a tiny but structurally real PE file.

Used by the test suite and by the demo library the interface renders when we
want a screenshot without real games on the machine.
"""
from __future__ import annotations

import struct


def build_pe(arch: str = "x64", imports: tuple[str, ...] = ("d3d9.dll",),
             timestamp: int = 1_300_000_000) -> bytes:
    machine = 0x8664 if arch == "x64" else 0x014C
    opt_size = 240 if arch == "x64" else 224
    section_table = 0x40 + 4 + 20 + opt_size
    raw_ptr = 0x200
    section_va = 0x1000
    buf = bytearray(0x400)

    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, 0x40)
    buf[0x40:0x44] = b"PE\0\0"
    coff = 0x44
    struct.pack_into("<HHIIIHH", buf, coff, machine, 1, timestamp, 0, 0, opt_size, 0x0102)
    opt = coff + 20
    if arch == "x64":
        struct.pack_into("<H", buf, opt, 0x20B)
        struct.pack_into("<I", buf, opt + 108, 16)
        struct.pack_into("<II", buf, opt + 112 + 8, section_va, 0x100)
    else:
        struct.pack_into("<H", buf, opt, 0x10B)
        struct.pack_into("<I", buf, opt + 92, 16)
        struct.pack_into("<II", buf, opt + 96 + 8, section_va, 0x100)

    struct.pack_into("<8sIIII", buf, section_table, b".idata\0\0", 0x200, section_va, 0x200, raw_ptr)

    cursor = raw_ptr + 20 * (len(imports) + 1)
    for index, dll in enumerate(imports):
        name_rva = section_va + (cursor - raw_ptr)
        struct.pack_into("<IIIII", buf, raw_ptr + index * 20, 0, 0, 0, name_rva, 0)
        encoded = dll.encode("ascii") + b"\0"
        buf[cursor:cursor + len(encoded)] = encoded
        cursor += len(encoded)
    return bytes(buf)
