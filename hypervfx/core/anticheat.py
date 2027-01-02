"""Anti-cheat detection: the one case where this tool must refuse to help.

Easy Anti-Cheat, BattlEye and Riot Vanguard treat injected DLLs as untrusted
system files. Putting DXVK or dgVoodoo2 into a protected game folder ranges from
"the game will not start" to an account action, and an account action is not
something the user can undo. So a game carrying any of these is launched in
read-only mode: power plan and process priority only, nothing written into its
folder, ever.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# vendor -> (folder/file fragments that identify it)
SIGNATURES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Easy Anti-Cheat", (
        "easyanticheat", "easyanticheat_eos", "easyanticheat.exe",
        "start_protected_game.exe", "eaclauncher.exe", "eac_launcher",
    )),
    ("BattlEye", (
        "battleye", "beservice.exe", "beclient", "belauncher.exe",
        "bec_lient", "battleye.sys",
    )),
    ("Riot Vanguard", (
        "vgc.exe", "vgk.sys", "vanguard", "riot client", "riotclient",
    )),
    ("Ricochet", ("ricochet", "cod_ricochet")),
    ("PunkBuster", ("punkbuster", "pnkbstr", "pbag.dll", "pbsv.dll")),
    ("nProtect GameGuard", ("gameguard", "npgg", "gamemon", "npgmup")),
    ("XignCode3", ("xigncode", "x3.xem", "xigncode3")),
    ("Denuvo Anti-Cheat", ("denuvo anti-cheat", "denuvo_anticheat", "denuvo-anti-cheat")),
    ("FACEIT Anti-Cheat", ("faceitclient", "faceit anti-cheat", "faceit-ac")),
    ("mhyprot", ("mhyprot", "mhyprot2")),
)

PROTECTED_MESSAGE = (
    "اللعبة دي فيها حماية ضد الغش ({vendor}). البرنامج مش هيحقن أي ملف ومش هيلمس "
    "فولدر اللعبة خالص، لأن الحمايات دي بتعتبر ملفات زي DXVK ملفات مش موثوقة، "
    "وده ممكن يمنع اللعبة من التشغيل أو يعمل إجراء على الحساب. "
    "هشغّلها بتحسينات آمنة بس: خطة الطاقة، أولوية العملية، والكاش."
)


@dataclass
class Detection:
    vendor: str
    evidence: str

    @property
    def message(self) -> str:
        return PROTECTED_MESSAGE.format(vendor=self.vendor)


def detect(game_dir: Path, max_depth: int = 2) -> Detection | None:
    """Look for an anti-cheat in the game folder. Evidence is the path that matched."""
    game_dir = Path(game_dir)
    if not game_dir.is_dir():
        return None
    base_depth = len(game_dir.parts)
    try:
        for path in game_dir.rglob("*"):
            depth = len(path.parts) - base_depth
            if depth > max_depth:
                continue
            name = path.name.lower()
            for vendor, fragments in SIGNATURES:
                if any(fragment in name for fragment in fragments):
                    return Detection(vendor=vendor, evidence=str(path))
    except OSError:
        return None
    return None


def is_protected(game_dir: Path) -> bool:
    return detect(game_dir) is not None
