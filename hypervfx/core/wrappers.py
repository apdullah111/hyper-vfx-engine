"""API wrapper injection (DXVK / dgVoodoo2) with backup and restore.

The rule: never guess. If the game's imports, its architecture or the machine's
Vulkan support do not add up to a wrapper we actually ship, refuse and say why.
Every file we put into a game folder is backed up first and the backup path is
written to the journal before the copy happens.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .journal import Journal
from .paths import Layout, bundle_dir

DXVK_FILES = {
    "x64": ["d3d9.dll", "d3d10core.dll", "d3d11.dll", "dxgi.dll"],
    "x86": ["d3d9.dll", "d3d10core.dll", "d3d11.dll", "dxgi.dll"],
}
DGVOODOO_FILES = {
    "x64": ["d3d8.dll", "d3d9.dll", "ddraw.dll", "D3DImm.dll", "DDraw.dll"],
    "x86": ["d3d8.dll", "d3d9.dll", "ddraw.dll", "D3DImm.dll", "DDraw.dll"],
}


@dataclass
class Decision:
    ok: bool
    kind: str = ""
    arch: str = ""
    files: list[str] = field(default_factory=list)
    reason: str = ""
    warnings: list[str] = field(default_factory=list)


def installed_wrappers(layout: Layout) -> dict[str, list[str]]:
    """Which wrapper families are actually present in wrappers/ on the drive."""
    found: dict[str, list[str]] = {}
    for family in ("dxvk", "dgvoodoo2"):
        folder = layout.wrappers / family
        if folder.is_dir() and any(folder.rglob("*.dll")):
            found[family] = sorted({p.name for p in folder.rglob("*.dll")})
    return found


def materialise_bundled(layout: Layout) -> list[str]:
    """Copy the wrappers shipped inside the exe into wrappers/ on first run."""
    written: list[str] = []
    source = bundle_dir() / "wrappers"
    if not source.is_dir():
        return written
    for item in source.rglob("*"):
        if not item.is_file():
            continue
        rel = item.relative_to(source)
        target = layout.wrappers / rel
        if target.exists() and target.stat().st_size == item.stat().st_size:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
        written.append(str(rel))
    return written


def decide(graphics_dlls: list[str], arch: str, vulkan_ok: bool,
           available: dict[str, list[str]], gpu_integrated: bool) -> Decision:
    """Pick the wrapper the evidence supports, or refuse with a reason."""
    dlls = {d.lower() for d in graphics_dlls}
    if arch not in ("x86", "x64"):
        return Decision(False, reason=f"معمارية اللعبة غير معروفة ({arch})، مش هحقن حاجة.")

    has_dxvk = "dxvk" in available
    has_dgvoodoo = "dgvoodoo2" in available
    dx12 = bool(dlls & {"d3d12.dll", "d3d12core.dll"})
    dx11 = bool(dlls & {"d3d11.dll", "d3d10.dll", "d3d10_1.dll"})
    dx9 = "d3d9.dll" in dlls
    old = bool(dlls & {"ddraw.dll", "d3d8.dll"})

    if dx12:
        return Decision(
            False,
            reason="اللعبة دي DirectX 12. تحويلها محتاج vkd3d-proton وده مش مضمّن، "
                   "ومش هحقن حاجة من عندي عشان ما أضيّعش وقتك.",
        )
    if dx11:
        if not has_dxvk:
            return Decision(False, reason="مفيش ملفات DXVK في مجلد wrappers، فمش هحقن حاجة.")
        if not vulkan_ok:
            return Decision(
                False,
                reason="كارت الشاشة مش بيوفّر Vulkan، و DXVK محتاجه. "
                       "الحقن هنا هيخلّي اللعبة ترفض تشتغل.",
            )
        warnings = []
        if gpu_integrated:
            warnings.append("كارت مدمج: DXVK بيشتغل على Vulkan المدمج بس أداؤه مش مضمون، جرّب وقارن.")
        return Decision(True, "dxvk", arch, DXVK_FILES[arch],
                        "DXVK: بيحوّل DirectX 11 لـ Vulkan", warnings)
    if dx9:
        if has_dxvk and vulkan_ok:
            return Decision(True, "dxvk", arch, DXVK_FILES[arch],
                            "DXVK: بيحوّل DirectX 9 لـ Vulkan")
        if has_dgvoodoo:
            return Decision(True, "dgvoodoo2", arch, DGVOODOO_FILES[arch],
                            "dgVoodoo2: بيحوّل DirectX 9 لـ DirectX 11")
        if has_dxvk and not vulkan_ok:
            return Decision(False, reason="Vulkan مش متاح على الكارت، و DXVK محتاجه.")
        return Decision(False, reason="مفيش wrapper مناسب متاح للـ DirectX 9 على الجهاز ده.")
    if old:
        if has_dgvoodoo:
            return Decision(True, "dgvoodoo2", arch, DGVOODOO_FILES[arch],
                            "dgVoodoo2: للألعاب القديمة (DirectDraw / DX8)")
        return Decision(False, reason="اللعبة دي DirectDraw/DX8، ومحتاجة dgVoodoo2 في مجلد wrappers.")
    return Decision(
        False,
        reason="مش قادر أحدد إصدار DirectX من ملف اللعبة (يمكن يكون محمي أو مضغوط)، "
               "فمش هحقن أي ملف.",
    )


def inject(layout: Layout, game_dir: Path, decision: Decision, journal: Journal,
           backup_dir: Path) -> tuple[bool, list[str], list[str]]:
    """Copy the wrapper DLLs into the game folder, backing up anything replaced."""
    if not decision.ok:
        return False, [], [decision.reason]
    source_dir = layout.wrappers / decision.kind / decision.arch
    if not source_dir.is_dir():
        # Some layouts keep the DLLs flat inside the family folder.
        source_dir = layout.wrappers / decision.kind
    messages: list[str] = []
    problems: list[str] = []
    copied: list[str] = []
    for name in decision.files:
        candidates = list(source_dir.rglob(name))
        if not candidates:
            problems.append(f"مش لاقي {name} في مجلد {decision.kind}")
            continue
        source = candidates[0]
        target = game_dir / name
        backup_path = None
        existed = target.exists()
        if existed:
            backup_path = backup_dir / "wrappers" / name
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_path)
        journal.record(
            "file",
            note=f"wrapper {name} في {game_dir.name}",
            target=str(target),
            backup=str(backup_path) if backup_path else None,
            existed=existed,
        )
        try:
            shutil.copy2(source, target)
            copied.append(name)
            messages.append(f"اتحط {name}" + (" (مع نسخة احتياطية للأصلي)" if existed else ""))
        except OSError as exc:
            problems.append(f"فشل نسخ {name}: {exc}")
    return (len(copied) > 0 and not problems), copied, messages + problems


def write_dxvk_conf(game_dir: Path, cache_dir: Path, journal: Journal,
                    backup_dir: Path, frame_cap: int = 0) -> str | None:
    """Point DXVK's own state cache at the drive instead of the system drive."""
    target = game_dir / "dxvk.conf"
    existed = target.exists()
    backup_path = None
    if existed:
        backup_path = backup_dir / "wrappers" / "dxvk.conf"
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup_path)
    journal.record("file", note=f"dxvk.conf في {game_dir.name}", target=str(target),
                   backup=str(backup_path) if backup_path else None, existed=existed)
    try:
        lines = []
        if existed and backup_path:
            lines.append(backup_path.read_text(encoding="utf-8", errors="ignore"))
        lines.append("# HYPER-VFX // ENGINE - added for this session")
        lines.append("dxvk.stateCache = True")
        lines.append(f'dxvk.logPath = "{cache_dir}"')
        # Fewer shader-compile stalls, and relaxed barriers help on some D3D11 titles.
        lines.append("dxvk.numCompilerThreads = 4")
        lines.append("d3d11.relaxedBarriers = True")
        lines.append("dxvk.hud = 0")
        if frame_cap and frame_cap > 0:
            lines.append(f"dxvk.maxFrameRate = {int(frame_cap)}")
        lines.append("")
        target.write_text("\n".join(lines), encoding="utf-8")
        return "dxvk.conf بيوجّه كاش الـ shaders للهارد"
    except OSError as exc:
        return f"مقدرتش أكتب dxvk.conf: {exc}"


def wrapper_manifest(layout: Layout) -> dict:
    path = layout.wrappers / "manifest.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {"dxvk": DXVK_FILES, "dgvoodoo2": DGVOODOO_FILES}
