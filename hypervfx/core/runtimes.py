"""Portable runtime layer: the libraries a Windows game can be missing.

The point of this module is the failure case the tool exists for - a game that
refuses to start because a redistributable is not installed on the PC it was
carried to. The fix is to keep those libraries on the drive and copy the missing
ones next to the game before it launches, then take them back out afterwards.

Two halves:
  collect_from_host() harvests the redistributable DLLs from a PC that has them
                      (his own machine) into runtimes/ on the drive.
  repair()            copies the ones a game actually needs from runtimes/ into
                      the game folder, journalled, with a backup of anything replaced.

Nothing here is redistributed by us: the binaries come from the machine that has
them installed, which is what makes the drive portable without shipping Microsoft
files in the repository.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .journal import Journal
from .paths import Layout
from .pe import PEInfo, PEParseError, read as read_pe

# Libraries that travel well: redistributable runtimes, legacy DirectX, audio and
# physics libraries. Matched by prefix against the files installed on the PC.
COLLECT_PREFIXES = (
    "msvcp", "msvcr", "vcruntime", "concrt", "vccorlib", "mfc", "mfcm", "atl",
    "d3dx9_", "d3dx10_", "d3dx11_", "d3dcompiler_", "d3dcsx_", "d3d10", "d3d11",
    "xinput1_3", "xinput9_1_0", "xinput1_4", "xaudio2_7", "xapofx", "x3daudio",
    "xnafx", "microsoft.xna.framework",
    "openal32", "wrap_oal", "physxcore", "physxloader", "physxcooking", "nxcharacter",
    "binkw32", "bink2w32", "bink2w64", "libsndfile", "steam_api",
)

# Present on every Windows 10/11 install; copying these would be pointless and
# sometimes harmful.
CORE_WINDOWS = {
    "kernel32.dll", "kernelbase.dll", "user32.dll", "gdi32.dll", "gdiplus.dll",
    "advapi32.dll", "shell32.dll", "shlwapi.dll", "ole32.dll", "oleaut32.dll",
    "comctl32.dll", "comdlg32.dll", "combase.dll", "rpcrt4.dll", "ws2_32.dll",
    "winmm.dll", "version.dll", "setupapi.dll", "cfgmgr32.dll", "bcrypt.dll",
    "crypt32.dll", "msvcrt.dll", "ntdll.dll", "sechost.dll", "shcore.dll",
    "dwmapi.dll", "uxtheme.dll", "imm32.dll", "msimg32.dll", "opengl32.dll",
    "dsound.dll", "dinput8.dll", "d3d9.dll", "d3d11.dll", "d3d12.dll", "dxgi.dll",
    "ddraw.dll", "winhttp.dll", "wininet.dll", "iphlpapi.dll", "psapi.dll",
    "powrprof.dll", "userenv.dll", "dbghelp.dll", "wtsapi32.dll", "hid.dll",
    "dnsapi.dll", "mswsock.dll", "normaliz.dll", "usp10.dll", "dwrite.dll",
    "dcomp.dll", "propsys.dll", "wintrust.dll", "mscoree.dll", "mshtml.dll",
}

MANAGED_NOTE = (
    "اللعبة دي مبنية على .NET، والـ .NET مش بيتنقل كملفات: لازم يكون متثبت على الجهاز. "
    "ده الحاجة الوحيدة في القائمة اللي مفيش ليها حل محمول."
)


@dataclass
class RepairResult:
    copied: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    unavailable: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.unavailable

    def summary(self) -> str:
        parts = []
        if self.copied:
            parts.append(f"اتنسخ {len(self.copied)} ملف: " + ", ".join(self.copied[:6]))
        if self.unavailable:
            parts.append("ناقص ومش موجود في runtimes: " + ", ".join(self.unavailable[:6]))
        if not parts:
            parts.append("كل المكتبات المطلوبة موجودة")
        return " · ".join(parts)


def system_dirs() -> dict[str, Path]:
    """The two system folders that hold 64-bit and 32-bit libraries."""
    if os.name != "nt":
        return {}
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    return {"x64": root / "System32", "x86": root / "SysWOW64"}


def is_wanted(name: str) -> bool:
    lowered = name.lower()
    return lowered.endswith(".dll") and any(lowered.startswith(p) for p in COLLECT_PREFIXES)


def collect_from_host(layout: Layout) -> tuple[list[str], list[str]]:
    """Copy the portable runtimes installed on this PC onto the drive.

    Returns (collected relative paths, families that were not found at all).
    """
    collected: list[str] = []
    found_families: set[str] = set()
    for arch, folder in system_dirs().items():
        target_dir = layout.runtimes / arch
        target_dir.mkdir(parents=True, exist_ok=True)
        if not folder.is_dir():
            continue
        try:
            entries = list(folder.iterdir())
        except OSError:
            continue
        for item in entries:
            if not item.is_file() or not is_wanted(item.name):
                continue
            try:
                target = target_dir / item.name
                if target.exists() and target.stat().st_size == item.stat().st_size:
                    found_families.add(item.name.lower())
                    continue
                shutil.copy2(item, target)
                collected.append(f"{arch}/{item.name}")
                found_families.add(item.name.lower())
            except OSError:
                continue
    missing = [
        prefix for prefix in COLLECT_PREFIXES
        if not any(name.startswith(prefix) for name in found_families)
    ]
    return collected, missing


def inventory(layout: Layout) -> dict[str, int]:
    counts: dict[str, int] = {}
    for arch in ("x64", "x86"):
        folder = layout.runtimes / arch
        if folder.is_dir():
            counts[arch] = len([p for p in folder.glob("*.dll")])
    return counts


def _available(layout: Layout, arch: str) -> set[str]:
    folder = layout.runtimes / arch
    if not folder.is_dir():
        return set()
    return {p.name.lower() for p in folder.glob("*.dll")}


def _resolvable_here(name: str, game_dir: Path, arch: str) -> bool:
    lowered = name.lower()
    if lowered in CORE_WINDOWS or lowered.startswith("api-ms-win-"):
        return True
    if (game_dir / name).exists():
        return True
    folder = system_dirs().get(arch)
    if folder is not None and (folder / name).exists():
        return True
    return False


def resolve_missing(game_dir: Path, info: PEInfo, extra_dlls: list[Path] | None = None) -> list[str]:
    """DLLs the game imports that this PC cannot satisfy from its own install.

    Local DLLs shipped with the game are walked too, one level deep, because the
    missing redistributable is often imported by one of them rather than the exe.
    """
    game_dir = Path(game_dir)
    missing: list[str] = []
    seen: set[str] = set()

    def consider(names: list[str]) -> None:
        for name in names:
            lowered = name.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            if not _resolvable_here(lowered, game_dir, info.arch):
                missing.append(lowered)

    consider(info.imports)
    candidates = extra_dlls or list(game_dir.glob("*.dll"))[:80]
    for dll in candidates:
        try:
            nested = read_pe(dll)
        except (OSError, PEParseError):
            continue
        consider(nested.imports)
    return missing


def repair(layout: Layout, game_dir: Path, missing: list[str], arch: str,
           journal: Journal, backup_dir: Path) -> RepairResult:
    """Copy the missing libraries from the drive into the game folder."""
    result = RepairResult()
    if not missing:
        return result
    available = _available(layout, arch)
    for name in missing:
        lowered = name.lower()
        if lowered == "mscoree.dll":
            result.notes.append(MANAGED_NOTE)
        if lowered not in available:
            result.unavailable.append(lowered)
            continue
        source = layout.runtimes / arch / lowered
        target = Path(game_dir) / lowered
        backup_path = None
        existed = target.exists()
        if existed:
            backup_path = backup_dir / "runtimes" / lowered
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_path)
        journal.record("file", note=f"مكتبة تشغيل {lowered} في {Path(game_dir).name}",
                       target=str(target),
                       backup=str(backup_path) if backup_path else None,
                       existed=existed)
        try:
            shutil.copy2(source, target)
            result.copied.append(lowered)
        except OSError:
            result.unavailable.append(lowered)
    if result.unavailable:
        result.notes.append(
            "في مكتبات ناقصة مش موجودة على الهارد. شغّل البرنامج على جهاز فيه الألعاب شغالة "
            "واضغط «اجمع مكتبات التشغيل» عشان تتحفظ على الهارد."
        )
    return result
