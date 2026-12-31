"""Hardware detection.

Reads everything from Windows itself (registry + kernel32) so it needs no
PowerShell call and no third-party package. On Linux it falls back to /proc so
the GUI and the test suite can run outside Windows; that fallback is clearly
labelled as a test environment.
"""
from __future__ import annotations

import ctypes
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
    "microsoft hyper-v video",
    "hyper-v video",
    "remote display adapter",
    "standard vga",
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

        if isinstance(root, str):
            root = getattr(winreg, root)  # "HKEY_LOCAL_MACHINE" -> winreg.HKEY_LOCAL_MACHINE
        with winreg.OpenKey(root, path) as key:
            value, _kind = winreg.QueryValueEx(key, name)
            return value
    except Exception:
        return None


class _SYSTEM_INFO(ctypes.Structure):
    _fields_ = [
        ("wProcessorArchitecture", ctypes.c_ushort),
        ("wReserved", ctypes.c_ushort),
        ("dwPageSize", ctypes.c_ulong),
        ("lpMinimumApplicationAddress", ctypes.c_void_p),
        ("lpMaximumApplicationAddress", ctypes.c_void_p),
        ("dwActiveProcessorMask", ctypes.c_size_t),
        ("dwNumberOfProcessors", ctypes.c_ulong),
        ("dwProcessorType", ctypes.c_ulong),
        ("dwAllocationGranularity", ctypes.c_ulong),
        ("wProcessorLevel", ctypes.c_ushort),
        ("wProcessorRevision", ctypes.c_ushort),
    ]


def _read_cpu_windows() -> tuple[str, int, int]:
    key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    name = _reg_value("HKEY_LOCAL_MACHINE", key, "ProcessorNameString")
    cpu = re.sub(r"\s+", " ", str(name)).strip() if name else (platform.processor() or "Unknown CPU")
    threads = 0
    try:
        info = _SYSTEM_INFO()
        ctypes.windll.kernel32.GetSystemInfo(ctypes.byref(info))
        threads = int(info.dwNumberOfProcessors)
    except Exception:
        threads = 0
    if not threads:
        threads = os.cpu_count() or 0
    cores = 0
    reported = _reg_value("HKEY_LOCAL_MACHINE", key, "NumberOfCores")
    if isinstance(reported, int) and 0 < reported <= max(threads, 1):
        cores = reported
    if not cores:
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


def _read_gpus_cim() -> list[dict]:
    """Second chance at the adapter list: the CIM query works when the class key does not."""
    from .winapi import powershell_json

    payload = powershell_json(
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name,AdapterRAM,DriverVersion,VideoProcessor | ConvertTo-Json -Compress",
        timeout=25,
    )
    if not payload:
        return []
    if isinstance(payload, dict):
        payload = [payload]
    gpus = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "").strip()
        if not name:
            continue
        try:
            vram = int(item.get("AdapterRAM") or 0)
        except (TypeError, ValueError):
            vram = 0
        gpus.append({"name": name, "vram_bytes": max(0, vram),
                     "driver": str(item.get("DriverVersion") or "")})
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
    if not name.strip():
        return True  # nothing detected: assume the weakest case, never the strongest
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
        if not gpus:
            gpus = _read_gpus_cim()
        primary = _pick_primary(gpus)
        hw.gpu = primary["name"]
        hw.gpu_driver = primary["driver"]
        hw.gpu_integrated = is_integrated(hw.gpu)
        if primary["vram_bytes"]:
            hw.vram_gb = round(primary["vram_bytes"] / (1024**3), 1)
            # Windows reports shared system memory for integrated adapters.
            hw.vram_shared = hw.gpu_integrated
        hw.vulkan = _vulkan_present()
        if not hw.gpu:
            hw.notes.append("مقدرتش أقرا كارت الشاشة من الويندوز.")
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
