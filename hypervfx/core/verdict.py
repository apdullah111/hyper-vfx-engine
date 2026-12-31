"""Pre-flight verdict: will this game run acceptably on this machine?

This is a documented estimate, not a benchmark. It reads three things that are
actually in front of it - the game's DirectX imports, the year its exe was
built, and the detected hardware - and turns them into a plain answer with the
reason named. It is deliberately pessimistic: telling someone "this will not
run" before they wait ten minutes for a launch is more useful than a hopeful
green light.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .hardware import Hardware
from .pe import PEInfo

GOOD = "good"
MARGINAL = "marginal"
HARD = "hard"
NO = "no"

LEVEL_TEXT = {
    GOOD: "هتشغل كويس",
    MARGINAL: "هتشغل بالعافية",
    HARD: "صعب جداً",
    NO: "مش هتشغل",
}

ENGINE_MARKERS = (
    ("Unity", ("UnityPlayer.dll",)),
    ("Unreal Engine", ("Engine", "UE4Game.exe", "UE5Game.exe")),
    ("Source", ("tier0.dll", "vstdlib.dll", "engine.dll")),
    ("Creation Engine", ("TESV.exe", "Fallout4.exe", "SkyrimSE.exe")),
    ("Godot", ("godot.windows.opt.tools.64.exe",)),
    ("RPG Maker", ("RGSS", "nw.exe")),
    ("GameMaker", ("data.win",)),
)


@dataclass
class Verdict:
    level: str
    headline: str
    reasons: list[str] = field(default_factory=list)
    advice: list[str] = field(default_factory=list)
    engine: str = ""
    score: float = 0.0

    @property
    def ok_to_try(self) -> bool:
        return self.level in (GOOD, MARGINAL, HARD)

    def as_text(self) -> str:
        lines = [f"{LEVEL_TEXT[self.level]} - {self.headline}"]
        lines += [f"- {r}" for r in self.reasons]
        lines += [f"نصيحة: {a}" for a in self.advice]
        return "\n".join(lines)


def detect_engine(game_dir: Path) -> tuple[str, str]:
    """Guess the engine from files that ship with it. Returns (engine, evidence)."""
    try:
        entries = {p.name for p in Path(game_dir).iterdir()}
    except OSError:
        return "", ""
    for engine, markers in ENGINE_MARKERS:
        for marker in markers:
            if marker in entries or any(m.startswith(marker) for m in entries):
                return engine, marker
    return "", ""


def score_hardware(hw: Hardware, pe: PEInfo) -> tuple[float, list[str]]:
    """Turn hardware + the exe's own evidence into one burden score.

    The weights are documented here on purpose: the year a game was built is the
    strongest single signal, an integrated GPU adds a fixed burden, DX12 on an
    integrated GPU is handled separately as a flat refusal.
    """
    score = 0.0
    reasons: list[str] = []

    if hw.gpu_integrated:
        score += 2.0
        reasons.append(f"كارت الشاشة مدمج ({hw.gpu_short})، وده أضعف حاجة في الجهاز.")
    elif 0 < hw.vram_gb < 2:
        score += 1.0
        reasons.append(f"الـ VRAM {hw.vram_text}، وده قليل.")

    if pe.uses_d3d12:
        score += 3.0
        reasons.append("اللعبة DirectX 12.")
    elif pe.uses_d3d9 or pe.uses_ddraw:
        reasons.append("اللعبة DirectX قديم (9 أو أقدم)، وده في صالحك.")

    if pe.build_year:
        if pe.build_year >= 2021:
            score += 3.0
            reasons.append(f"ملف اللعبة اتبني سنة {pe.build_year}، يعني حديثة.")
        elif pe.build_year >= 2018:
            score += 2.0
            reasons.append(f"ملف اللعبة اتبني سنة {pe.build_year}.")
        elif pe.build_year >= 2015:
            score += 1.5
            reasons.append(f"ملف اللعبة اتبني سنة {pe.build_year}.")
        elif pe.build_year >= 2012:
            score += 1.0
            reasons.append(f"ملف اللعبة اتبني سنة {pe.build_year}.")
        else:
            reasons.append(f"ملف اللعبة قديم (بناء {pe.build_year})، وده في صالحك.")

    if hw.ram_gb:
        if hw.ram_gb < 4:
            score += 1.0
            reasons.append(f"الرام {hw.ram_gb} GB بس.")
        elif hw.ram_gb < 8:
            score += 0.5
            reasons.append(f"الرام {hw.ram_gb} GB، والألعاب الحديثة بتطلب 8 على الأقل.")

    # A DX9-era game on an integrated card is the case this tool actually serves.
    if pe.build_year and pe.build_year <= 2013 and not (pe.uses_d3d11 or pe.uses_d3d12):
        score -= 1.0
    return score, reasons


def build_verdict(hw: Hardware, pe: PEInfo, game_dir: Path) -> Verdict:
    score, reasons = score_hardware(hw, pe)
    engine, evidence = detect_engine(game_dir)
    if engine:
        reasons.append(f"المحرك: {engine} (الدليل: {evidence}).")

    if pe.uses_d3d12 and hw.gpu_integrated:
        level = NO
        headline = "DirectX 12 على كارت مدمج: مش هتشغل"
    elif score >= 5:
        level = NO
        headline = "الجهاز أقل من متطلبات اللعبة دي"
    elif score >= 3.5:
        level = HARD
        headline = "ممكن تشتغل بس مش هتبقى تجربة كويسة"
    elif score >= 2.5:
        level = MARGINAL
        headline = "هتشتغل على إعدادات منخفضة جداً"
    else:
        level = GOOD
        headline = "متوقع تشتغل بشكل مقبول"

    advice: list[str] = []
    if level in (MARGINAL, HARD):
        advice.append("اختار VERY HIGH في الأداة، وشغّل اللعبة بأقل دقة (800×600 أو 1024×768) وخلّي الشاشة مكبّرة.")
        advice.append("اقفل المتصفح وأي برنامج في الخلفية قبل التشغيل.")
    if level == NO:
        advice.append("الحل الحقيقي للعبة زي دي هو اللعب السحابي (GeForce Now أو Xbox Cloud)، أو جهاز بكارث منفصل.")
    if pe.uses_d3d9 or pe.uses_ddraw:
        advice.append("اللعبة دي DirectX قديم، وده بيخلي حقن DXVK أو dgVoodoo2 ينفع معاها.")
    if hw.ram_gb and hw.ram_gb < 8:
        advice.append("الرام قليلة: اقفل كل حاجة قبل اللعب، ومتفعّلش البروفايل الثقيل.")

    return Verdict(level=level, headline=headline, reasons=reasons, advice=advice,
                   engine=engine, score=score)


def describe_source(hw: Hardware, pe: PEInfo) -> str:
    """One line saying where the verdict came from, so it is not mistaken for a benchmark."""
    bits = [f"DirectX: {pe.directx}", f"بناء الملف: {pe.build_year or 'غير معروف'}"]
    bits.append(f"الكارت: {hw.gpu_short}")
    return "التقدير مبني على " + " · ".join(bits) + " - تقدير مش قياس فعلي."
