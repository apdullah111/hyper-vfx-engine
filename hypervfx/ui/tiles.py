"""Game tiles: cover art, focus ring, console feel."""
from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QSizePolicy, QWidget

from ..core.library import Game
from .theme import ACCENT, ACCENT_ALT, CARD

TILE_W = 206
TILE_H = 286

PALETTE = (
    ("#0f2027", "#2c5364"),
    ("#1a1a2e", "#16213e"),
    ("#2b1055", "#7597de"),
    ("#0b3d2e", "#1f7a5c"),
    ("#3a1c1c", "#8c3b3b"),
    ("#241b3a", "#5c3d8f"),
)


def wrap_lines(metrics, text: str, width: int, max_lines: int = 2) -> list[str]:
    """Break a title into at most `max_lines` lines, eliding only if it still overflows."""
    words = (text or "").split()
    if not words:
        return [""]
    lines: list[str] = []
    current = ""
    index = 0
    while index < len(words) and len(lines) < max_lines:
        word = words[index]
        candidate = f"{current} {word}".strip()
        if metrics.horizontalAdvance(candidate) <= width or not current:
            current = candidate
            index += 1
        else:
            lines.append(current)
            current = ""
    if current and len(lines) < max_lines:
        lines.append(current)
    if index < len(words):
        # Something did not fit: elide the last visible line rather than cut a word.
        lines[-1] = metrics.elidedText(lines[-1] + " " + " ".join(words[index:]), Qt.ElideRight, width)
    return lines[:max_lines]


def _colours(name: str) -> tuple[str, str]:
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()
    return PALETTE[int(digest[:2], 16) % len(PALETTE)]


class GameTile(QWidget):
    clicked = Signal(int)
    activated = Signal(int)

    def __init__(self, game: Game, index: int, parent=None):
        super().__init__(parent)
        self.game = game
        self.index = index
        self.focused = False
        self._cover: QPixmap | None = None
        self.setFixedSize(TILE_W, TILE_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setToolTip(f"{game.name}\n{game.exe}")
        self.reload_cover()

    def reload_cover(self) -> None:
        self._cover = None
        if self.game.cover:
            pixmap = QPixmap(self.game.cover)
            if not pixmap.isNull():
                self._cover = pixmap
        self.update()

    def set_focused(self, focused: bool) -> None:
        if self.focused != focused:
            self.focused = focused
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.clicked.emit(self.index)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.activated.emit(self.index)
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        rect = QRectF(2, 2, self.width() - 4, self.height() - 4)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)

        painter.save()
        painter.setClipPath(path)
        if self._cover is not None:
            scaled = self._cover.scaled(
                QSize(self.width(), self.height()),
                Qt.KeepAspectRatioByExpanding,
                Qt.SmoothTransformation,
            )
            source_x = max(0, (scaled.width() - self.width()) // 2)
            source_y = max(0, (scaled.height() - self.height()) // 2)
            painter.drawPixmap(
                rect.toRect(),
                scaled,
                scaled.rect().adjusted(source_x, source_y, -source_x, -source_y),
            )
        else:
            top, bottom = _colours(self.game.name)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setColorAt(0.0, QColor(top))
            gradient.setColorAt(1.0, QColor(bottom))
            painter.fillRect(rect, QBrush(gradient))
            painter.setPen(QColor(255, 255, 255, 30))
            initial = QFont("Segoe UI", 58, QFont.Black)
            painter.setFont(initial)
            painter.drawText(rect, Qt.AlignCenter, (self.game.name or "?")[:1].upper())

        shade = QLinearGradient(rect.bottomLeft(), rect.center())
        shade.setColorAt(0.0, QColor(0, 0, 0, 225))
        shade.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(rect.left(), rect.center().y(), rect.width(), rect.height() / 2), QBrush(shade))
        painter.restore()

        painter.setPen(QColor(232, 238, 252))
        name_font = QFont("Segoe UI", 10, QFont.DemiBold)
        painter.setFont(name_font)
        metrics = painter.fontMetrics()
        caption_width = rect.width() - 24
        lines = wrap_lines(metrics, self.game.name, int(caption_width), max_lines=2)
        line_height = metrics.height()
        block_height = line_height * len(lines)
        caption_top = rect.bottom() - 26 - block_height
        for position, line in enumerate(lines):
            painter.drawText(
                QRectF(rect.left() + 12, caption_top + position * line_height, caption_width, line_height),
                Qt.AlignRight | Qt.AlignVCenter,
                line,
            )

        badge = {"good": "#22d3a7", "marginal": "#f5b642", "hard": "#f5b642", "no": "#ff5470"}.get(
            self.game.verdict
        )
        if badge:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(badge))
            painter.drawEllipse(QRectF(rect.right() - 24, rect.top() + 12, 10, 10))

        if self.game.directx:
            painter.setPen(QColor(139, 154, 181))
            small = QFont("Segoe UI", 8)
            painter.setFont(small)
            painter.drawText(
                QRectF(rect.left() + 12, rect.bottom() - 22, rect.width() - 24, 18),
                Qt.AlignRight | Qt.AlignVCenter,
                self.game.directx,
            )

        if self.focused:
            pen = QPen(QColor(ACCENT), 3)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            inner = QPainterPath()
            inner.addRoundedRect(rect.adjusted(1, 1, -1, -1), 13, 13)
            painter.drawPath(inner)
            glow = QPen(QColor(ACCENT_ALT), 1)
            painter.setPen(glow)
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 15, 15)


class TileRow(QScrollArea):
    """Horizontal strip of tiles, PS5 style, scrolled by the arrow keys."""

    tile_clicked = Signal(int)
    tile_activated = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QScrollArea.NoFrame)
        self._container = QWidget()
        self._container.setLayoutDirection(Qt.RightToLeft)
        self._layout = QHBoxLayout(self._container)
        self._layout.setContentsMargins(4, 6, 4, 6)
        self._layout.setSpacing(16)
        self._layout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setWidget(self._container)
        self.tiles: list[GameTile] = []
        self.current = -1

    def set_games(self, games: list[Game]) -> None:
        for tile in self.tiles:
            tile.setParent(None)
            tile.deleteLater()
        self.tiles = []
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        for index, game in enumerate(games):
            tile = GameTile(game, index)
            tile.clicked.connect(self.tile_clicked.emit)
            tile.activated.connect(self.tile_activated.emit)
            self._layout.addWidget(tile)
            self.tiles.append(tile)
        if self.tiles:
            self._layout.addStretch(1)
            self.set_current(0)

    def set_current(self, index: int) -> None:
        if not self.tiles:
            self.current = -1
            return
        index = max(0, min(index, len(self.tiles) - 1))
        self.current = index
        for position, tile in enumerate(self.tiles):
            tile.set_focused(position == index)
        self.ensureWidgetVisible(self.tiles[index], 80, 0)

    def move(self, delta: int) -> None:
        if not self.tiles:
            return
        self.set_current((self.current + delta) % len(self.tiles))

    def reload_covers(self) -> None:
        for tile in self.tiles:
            tile.reload_cover()
