"""Hardware detection.

Reads everything from Windows itself (registry + kernel32) so it needs no
PowerShell call and no third-party package. On Linux it falls back to /proc so
the GUI and the test suite can run outside Windows; that fallback is clearly
labelled as a test environment.
"""
from __future__ import annotations

import os
import platform
import re
import struct
from dataclasses import dataclass, field, asdict

from .winapi import IS_WINDOWS, dryrun, drive_kind, total_ram_gb

INTEGRATED_MARKERS = (
    "intel(r) hd",
    "intel(r) uhd",
    "intel(r) iris",
    "intel(r) graphics",
    "intel hd graphics",
    "uhd graphics",
    "hd graphics",
    "iris(r) xe",
    "radeon(tm) graphics",
    "radeon graphics",
    "amd radeon vega",
    "vega 3",
    "vega 6",
    "vega 8",
    "vega 11",
    "microsoft basic display",
    "microsoft basic render",
    "llvmpipe",
)
DEDICATED_MARKERS = (
    "nvidia",
    "geforce",
    "rtx",
    "gtx",
    "quadro",
    "radeon rx",
    "radeon pro",
    "firepro",
    "intel arc",
    "arc a",
)


@dataclass
class Hardware:
    os_name: str = ""
    cpu: str = ""
    cores: int = 0
    threads: int = 0
    ram_gb: float = 0.0
    gpu: str = ""
    vram_gb: float = 0.0
    vram_shared: bool = False
    gpu_integrated: bool = True
    gpu_driver: str = ""
    vulkan: bool = False
    drive_kind: str = "unknown"
    test_mode: bool = False
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def gpu_short(self) -> str:
        name = self.gpu or "غير معروف"
        return name if len(name) <= 42 else name[:39] + "..."

    @property
    def vram_text(self) -> str:
        if self.vram_gb <= 0:
            return "غير معروف"
        suffix = " (مشترك من الرام)" if self.vram_shared else ""
        return f"{self.vram_gb:.1f} GB{suffix}"


def _reg_value(root, path: str, name: str):
    try:
        import winreg

        with winreg.OpenKey(root, path) as key:
            value, _kind = winreg.QueryValueEx(key, name)
            return value
    except Exception:
        return None


def _read_cpu_windows() -> tuple[str, int, int]:
    name = _reg_value(
        "HKEY_LOCAL_MACHINE", r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString"
    )
    cpu = re.sub(r"\s+", " ", str(name)).strip() if name else platform.processor() or "Unknown CPU"
    cores = threads = 0
    try:
        import ctypes

        info = (ctypes.c_ulong * 64)()
        ctypes.windll.kernel32.GetSystemInfo(ctypes.byref(info))
        threads = int(info[5]) if info[5] else (os.cpu_count() or 0)
    except Exception:
        threads = os.cpu_count() or 0
    cores = max(1, threads // 2) if threads else 0
    return cpu, cores, threads


def _read_gpus_windows() -> list[dict]:
    """Every display adapter in the registry, with VRAM where Windows records it."""
    gpus: list[dict] = []
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as key:
            index = 0
            while index < 16:
                try:
                    sub = winreg.EnumKey(key, index)
                except OSError:
                    break
                index += 1
                if not sub.isdigit():
                    continue
                path = base + "\\" + sub
                desc = _reg_value("HKEY_LOCAL_MACHINE", path, "DriverDesc")
                if not desc:
                    continue
                vram = _reg_value("HKEY_LOCAL_MACHINE", path, "HardwareInformation.qwMemorySize")
                if isinstance(vram, (bytes, bytearray)) and len(vram) == 8:
                    vram = struct.unpack("<Q", vram)[0]
                if not vram:
                    vram = _reg_value("HKEY_LOCAL_MACHINE", path, "HardwareInformation.MemorySize")
                if isinstance(vram, (bytes, bytearray)):
                    vram = int.from_bytes(vram, "little")
                driver = _reg_value("HKEY_LOCAL_MACHINE", path, "DriverVersion") or ""
                gpus.append(
                    {
                        "name": str(desc).strip(),
                        "vram_bytes": int(vram or 0),
                        "driver": str(driver),
                    }
                )
    except Exception:
        pass
    return gpus


def _vulkan_present() -> bool:
    """Best-effort check for a Vulkan loader plus at least one registered driver."""
    if not IS_WINDOWS:
        return False
    system32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    if not os.path.exists(os.path.join(system32, "vulkan-1.dll")):
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Khronos\Vulkan\Drivers") as key:
            count = winreg.QueryInfoKey(key)[1]
            return count > 0
    except Exception:
        # Loader present but no driver list: treat as unknown-but-usable.
        return True


def is_integrated(gpu_name: str) -> bool:
    name = (gpu_name or "").lower()
    if any(marker in name for marker in DEDICATED_MARKERS):
        return False
    return any(marker in name for marker in INTEGRATED_MARKERS)


def _pick_primary(gpus: list[dict]) -> dict:
    """Prefer a dedicated card when one exists, otherwise the first adapter."""
    for gpu in gpus:
        if not is_integrated(gpu["name"]) and "basic" not in gpu["name"].lower():
            return gpu
    for gpu in gpus:
        if "basic" not in gpu["name"].lower():
            return gpu
    return gpus[0] if gpus else {"name": "", "vram_bytes": 0, "driver": ""}


def detect(root: str | None = None) -> Hardware:
    """Read the machine's specs once. Cheap enough to call on every start."""
    hw = Hardware()
    hw.os_name = f"{platform.system()} {platform.release()}"
    hw.drive_kind = drive_kind(root) if root else "unknown"

    if IS_WINDOWS and not dryrun():
        hw.cpu, hw.cores, hw.threads = _read_cpu_windows()
        hw.ram_gb = total_ram_gb()
        gpus = _read_gpus_windows()
        primary = _pick_primary(gpus)
        hw.gpu = primary["name"]
        hw.gpu_driver = primary["driver"]
        hw.gpu_integrated = is_integrated(hw.gpu)
        if primary["vram_bytes"]:
            hw.vram_gb = round(primary["vram_bytes"] / (1024**3), 1)
            # Windows reports shared system memory for integrated adapters.
            hw.vram_shared = hw.gpu_integrated
        hw.vulkan = _vulkan_present()
        if len(gpus) > 1:
            names = ", ".join(g["name"] for g in gpus[:3])
            hw.notes.append(f"أكتر من كارت شاشة على الجهاز: {names}")
    else:
        hw.test_mode = True
        hw.cpu = _linux_cpu_name()
        hw.threads = os.cpu_count() or 0
        hw.cores = max(1, hw.threads // 2)
        hw.ram_gb = total_ram_gb()
        hw.gpu = "وضع الاختبار (مفيش قراءة كارت)"
        hw.gpu_integrated = True
        hw.notes.append("دي بيئة اختبار مش ويندوز، القراءات دي مش حقيقية.")
    if hw.ram_gb <= 0:
        hw.notes.append("مقدرتش أقرأ حجم الرام.")
    return hw


def _linux_cpu_name() -> str:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as handle:
            for line in handle:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "Unknown CPU"
