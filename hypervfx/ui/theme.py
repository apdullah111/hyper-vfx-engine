"""Dark gaming theme for the whole app."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#00e5ff"
ACCENT_ALT = "#ff2d95"
BG = "#080b12"
CARD = "#111827"
CARD_ALT = "#0d1421"
TEXT = "#e8eefc"
MUTED = "#8b9ab5"
OK = "#22d3a7"
WARN = "#f5b642"
BAD = "#ff5470"

FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FAMILY = "Cairo"


def load_fonts() -> list[str]:
    """Register the bundled Arabic font.

    Windows installs vary: an English-only image can have no Arabic glyphs in its
    UI font, and the text then renders as empty boxes. Shipping the font removes
    that from the equation entirely.
    """
    families: list[str] = []
    if not FONT_DIR.is_dir():
        return families
    for path in sorted(FONT_DIR.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            families.extend(QFontDatabase.applicationFontFamilies(font_id))
    return families


QSS = f"""
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: __FAMILY__, "Cairo", "Segoe UI", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}
QLabel#Title {{
    font-size: 26px;
    font-weight: 800;
    color: {ACCENT};
    letter-spacing: 1px;
}}
QLabel#Subtitle {{ color: {MUTED}; font-size: 12px; }}
QLabel#SectionTitle {{ font-size: 15px; font-weight: 700; color: {TEXT}; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Pill {{
    background: {CARD_ALT};
    border: 1px solid #1f2a3d;
    border-radius: 11px;
    padding: 4px 12px;
    color: {MUTED};
}}
QFrame#Card {{
    background-color: {CARD};
    border: 1px solid #1b2434;
    border-radius: 12px;
}}
QPushButton {{
    background-color: {CARD_ALT};
    border: 1px solid #24304a;
    border-radius: 9px;
    padding: 9px 16px;
    color: {TEXT};
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #4d5a72; border-color: #1a2334; }}
QPushButton#Primary {{
    background-color: {ACCENT};
    color: #04121a;
    font-weight: 800;
    border: none;
}}
QPushButton#Primary:hover {{ background-color: #5cf0ff; }}
QPushButton#Danger {{
    background-color: {ACCENT_ALT};
    color: #1a0410;
    font-weight: 800;
    border: none;
}}
QPushButton#Danger:hover {{ background-color: #ff5cb0; }}
QComboBox, QLineEdit {{
    background-color: {CARD_ALT};
    border: 1px solid #24304a;
    border-radius: 8px;
    padding: 6px 10px;
}}
QComboBox QAbstractItemView {{
    background-color: {CARD};
    selection-background-color: {ACCENT};
    selection-color: #04121a;
}}
QListWidget {{
    background-color: {CARD_ALT};
    border: 1px solid #1b2434;
    border-radius: 10px;
    padding: 4px;
}}
QListWidget::item {{ padding: 7px 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background-color: #123243; color: {TEXT}; }}
QPlainTextEdit {{
    background-color: #05070c;
    border: 1px solid #1b2434;
    border-radius: 10px;
    color: #b7c6e0;
    font-family: "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 12px;
}}
QProgressBar {{
    background-color: {CARD_ALT};
    border: 1px solid #1b2434;
    border-radius: 6px;
    height: 6px;
    text-align: center;
}}
QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 5px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #223049; border-radius: 5px; }}
QToolTip {{ background-color: {CARD}; color: {TEXT}; border: 1px solid {ACCENT}; }}
"""


def apply(app: QApplication) -> None:
    global FAMILY
    families = load_fonts()
    if families:
        FAMILY = families[0]
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(BG))
    palette.setColor(QPalette.Base, QColor(CARD_ALT))
    palette.setColor(QPalette.Text, QColor(TEXT))
    palette.setColor(QPalette.WindowText, QColor(TEXT))
    palette.setColor(QPalette.Button, QColor(CARD_ALT))
    palette.setColor(QPalette.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.HighlightedText, QColor("#04121a"))
    app.setPalette(palette)
    app.setStyleSheet(QSS.replace("__FAMILY__", FAMILY))
    app.setFont(QFont(FAMILY, 10))
