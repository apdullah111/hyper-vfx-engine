"""Power plan switching and the optional pagefile, both reversible."""
from __future__ import annotations

import re

from .winapi import IS_WINDOWS, dryrun, powershell_json, run

HIGH_PERFORMANCE = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE_PERFORMANCE = "e9a42b02-d5df-448d-aa00-03f14749eb61"
BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
POWER_SAVER = "a1841308-3541-4fab-bc81-f71556f20b4a"

_GUID = re.compile(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")


def list_plans() -> dict[str, str]:
    """GUID -> plan name, straight from powercfg."""
    if dryrun():
        return {HIGH_PERFORMANCE: "High performance", BALANCED: "Balanced"}
    rc, out = run(["powercfg", "/list"])
    if rc != 0:
        return {}
    plans: dict[str, str] = {}
    for line in out.splitlines():
        match = _GUID.search(line)
        if not match:
            continue
        name = line.split(")", 1)[0]
        name = name.split(":")[-1].strip() if ":" in name else name.strip()
        plans[match.group(1).lower()] = name or "?"
    return plans


def get_active_plan() -> str | None:
    if dryrun():
        return BALANCED
    rc, out = run(["powercfg", "/getactivescheme"])
    if rc != 0:
        return None
    match = _GUID.search(out)
    return match.group(1).lower() if match else None


def set_plan(guid: str) -> tuple[bool, str]:
    if not guid:
        return False, "مفيش GUID لخطة الطاقة"
    if dryrun():
        return True, f"[اختبار] كان هيحوّل خطة الطاقة لـ {guid[:8]}"
    rc, out = run(["powercfg", "/setactive", guid])
    if rc == 0:
        return True, f"خطة الطاقة بقت {guid[:8]}"
    return False, f"powercfg رفض التغيير: {out[:160]}"


def choose_plan() -> tuple[str, str]:
    """Prefer Ultimate Performance, then High performance, else keep as is."""
    plans = list_plans()
    if ULTIMATE_PERFORMANCE in plans:
        return ULTIMATE_PERFORMANCE, "Ultimate Performance"
    if HIGH_PERFORMANCE in plans:
        return HIGH_PERFORMANCE, "High performance"
    return "", ""


# -- optional pagefile (off by default, needs admin, needs a restart) -------
def add_pagefile(device: str, initial_mb: int = 4096, maximum_mb: int = 8192) -> tuple[bool, str]:
    if dryrun():
        return True, f"[اختبار] كان هيضيف pagefile على {device}"
    script = (
        "New-CimInstance -ClassName Win32_PageFileSetting -Property @{"
        f"Name='{device}';InitialSize={initial_mb};MaximumSize={maximum_mb}" + "} | Out-Null; 'ok'"
    )
    result = powershell_json(script)
    if result:
        return True, f"اتضاف pagefile على {device} (محتاج إعادة تشغيل عشان يشتغل)"
    return False, "مقدرتش أضيف الـ pagefile (محتاج تشغيل كمسؤول)"


def remove_pagefile(device: str) -> tuple[bool, str]:
    if dryrun():
        return True, f"[اختبار] كان هيشيل pagefile من {device}"
    script = (
        "Get-CimInstance Win32_PageFileSetting | "
        f"Where-Object {{ $_.Name -eq '{device}' }} | Remove-CimInstance; 'ok'"
    )
    result = powershell_json(script)
    if result:
        return True, f"اتشال الـ pagefile من {device}"
    return False, "مقدرتش أشيل الـ pagefile (محتاج تشغيل كمسؤول)"
