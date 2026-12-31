"""Splash screen: the logo, the name, then the console opens."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from .theme import ACCENT, ACCENT_ALT, BG


class Splash(QWidget):
    finished = Signal()

    def __init__(self, parent=None, duration_ms: int = 2100):
        super().__init__(parent)
        self._progress = 0.0
        self._tick = 0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._advance)
        self._duration = duration_ms
        self.setAttribute(Qt.WA_StyledBackground, False)

    def start(self) -> None:
        self._timer.start()

    def _advance(self) -> None:
        self._tick += 30
        self._progress = min(1.0, self._tick / self._duration)
        self.update()
        if self._tick >= self._duration:
            self._timer.stop()
            self.finished.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setLayoutDirection(Qt.LeftToRight)
        width, height = self.width(), self.height()
        painter.fillRect(0, 0, width, height, QColor(BG))

        glow = QRadialGradient(width / 2, height / 2, width * 0.6)
        glow.setColorAt(0.0, QColor(0, 229, 255, 34))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(0, 0, width, height, glow)

        title_font = QFont("Segoe UI", max(30, int(height * 0.075)), QFont.Black)
        painter.setFont(title_font)
        metrics = painter.fontMetrics()
        text = "HYPER-VFX"
        text_width = metrics.horizontalAdvance(text)
        x = (width - text_width) / 2
        y = height / 2
        gradient = QLinearGradient(x, y - 40, x + text_width, y + 10)
        gradient.setColorAt(0.0, QColor(ACCENT))
        gradient.setColorAt(1.0, QColor(ACCENT_ALT))
        painter.setPen(QPen(QColor(ACCENT)))
        painter.setBrush(gradient)
        painter.drawText(QRectF(x, y - metrics.ascent(), text_width, metrics.height()), Qt.AlignCenter, text)

        sub_font = QFont("Consolas", max(12, int(height * 0.024)), QFont.Bold)
        painter.setFont(sub_font)
        painter.setPen(QColor(232, 238, 252))
        painter.drawText(QRectF(0, y + 18, width, 30), Qt.AlignHCenter, "// ENGINE")

        # scanning line
        sweep = int((self._tick * 6) % (height + 200)) - 100
        line = QLinearGradient(0, sweep, width, sweep)
        line.setColorAt(0.0, QColor(0, 229, 255, 0))
        line.setColorAt(0.5, QColor(0, 229, 255, 120))
        line.setColorAt(1.0, QColor(0, 229, 255, 0))
        painter.setPen(QPen(line, 2))
        painter.drawLine(0, sweep, width, sweep)

        # progress bar
        bar_width = int(width * 0.34)
        bar_x = (width - bar_width) / 2
        bar_y = height / 2 + 92
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 22))
        painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_width, 4), 2, 2)
        painter.setBrush(QColor(ACCENT))
        painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_width * self._progress, 4), 2, 2)

        painter.setPen(QColor(139, 154, 181))
        painter.setFont(QFont("Segoe UI", 10))
        painter.drawText(QRectF(0, bar_y + 14, width, 26), Qt.AlignHCenter, "بيجهّز الجهاز والهارد...")
