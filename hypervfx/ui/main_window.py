"""Console interface: a splash, then a wall of game tiles. Nothing to switch on.

Selecting a game is the whole interaction: the engine applies the profile, launches
it, and puts the machine back when the game exits. The verdict on each tile is
advice, never a lock.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core import cache, covers, library, profiles, runtimes, saves, settings as settings_mod
from ..core import verdict as verdict_mod
from ..core.engine import Engine, Report
from ..core.winapi import open_in_explorer
from . import sound
from .gamepad import GamepadWatcher
from .splash import Splash
from .theme import ACCENT, BAD, MUTED, OK, WARN
from .tiles import TileRow


class LaunchWorker(QThread):
    line = Signal(str)
    done = Signal(object)
    closed = Signal(object)

    def __init__(self, engine: Engine, game: library.Game, profile_id: str, save_choice: str = ""):
        super().__init__()
        self.engine = engine
        self.game = game
        self.profile_id = profile_id
        self.save_choice = save_choice

    def run(self) -> None:
        report = self.engine.launch(
            self.game, "", self.profile_id, wait=True,
            on_line=self.line.emit, on_exit=self.closed.emit,
            save_choice=self.save_choice,
        )
        self.done.emit(report)


class ScanWorker(QThread):
    """Scans the drive, finds covers and a verdict for every game, off the UI thread."""

    progress = Signal(str)
    finished_games = Signal(object)

    def __init__(self, engine: Engine, root: Path, existing: list[library.Game]):
        super().__init__()
        self.engine = engine
        self.root = root
        self.existing = existing

    def run(self) -> None:
        self.progress.emit("بفحص الهارد عن الألعاب...")
        found = library.scan(self.root)
        games = library.merge(self.existing, found)
        for index, game in enumerate(games):
            self.progress.emit(f"بجهّز {game.name} ({index + 1}/{len(games)})")
            if not game.cover:
                cover = covers.find_cover(Path(game.folder))
                if cover:
                    game.cover = str(cover)
            if not game.verdict:
                try:
                    _info, verd = self.engine.analyse(game)
                    game.verdict = verd.level
                except Exception:
                    game.verdict = ""
        library.save(self.engine.layout, games, str(self.root))
        self.finished_games.emit(games)


class SettingsDialog(QDialog):
    def __init__(self, engine: Engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle("الإعدادات")
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("أقصى حجم لمجلد الكاش على الهارد (جيجا)"))
        self.cache_box = QDoubleSpinBox()
        self.cache_box.setRange(0.5, 200.0)
        self.cache_box.setSingleStep(0.5)
        self.cache_box.setValue(float(engine.settings.cache_limit_gb))
        layout.addWidget(self.cache_box)

        self.sound_box = QCheckBox("صوت الكونسول عند التشغيل")
        self.sound_box.setChecked(engine.settings.sound)
        layout.addWidget(self.sound_box)

        self.usage = QLabel()
        layout.addWidget(self.usage)

        layout.addWidget(QLabel("مكتبات التشغيل المحفوظة على الهارد"))
        self.runtime_label = QLabel()
        layout.addWidget(self.runtime_label)
        collect = QPushButton("اجمع مكتبات التشغيل من الجهاز ده")
        collect.clicked.connect(self._collect_runtimes)
        layout.addWidget(collect)

        layout.addWidget(QLabel("ملفات الحفظ"))
        self.saves_label = QLabel()
        layout.addWidget(self.saves_label)
        unlink = QPushButton("فك ربط الحفظ ورجّع مجلدات الجهاز الأصلية")
        unlink.clicked.connect(self._restore_saves)
        layout.addWidget(unlink)

        note = QLabel(
            "الحفظ بيتخزن جوّه فولدر اللعبة على الهارد، ومجلدات الجهاز بتتوصّل بيه، "
            "فاللعبة بتكمل من نفس المكان حتى لو شغلتها من غير البرنامج. "
            "لو الهارد مش موصول، المجلدات دي مش هتلاقيها - والزرار اللي فوق بيرجّع كل حاجة."
        )
        note.setWordWrap(True)
        note.setObjectName("Muted")
        layout.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh()

    def _refresh(self) -> None:
        self.usage.setText(f"الكاش المستخدم دلوقتي: {cache.human(cache.size_bytes(self.engine.layout.cache))}")
        counts = runtimes.inventory(self.engine.layout)
        self.runtime_label.setText(
            " · ".join(f"{arch}: {count} ملف" for arch, count in counts.items())
            if counts else "فاضية - اضغط الزرار اللي تحت مرة واحدة على جهاز فيه الألعاب شغالة"
        )
        links = saves.active_links(self.engine.layout)
        self.saves_label.setText(
            f"{len(links)} مجلد حفظ متوصّل بفولدر اللعبة" if links else "مفيش مجلدات حفظ متوصّلة"
        )

    def _collect_runtimes(self) -> None:
        collected, missing = runtimes.collect_from_host(self.engine.layout)
        self._refresh()
        message = f"اتجمع {len(collected)} ملف على الهارد."
        if missing:
            message += "\nمش موجود على الجهاز ده: " + ", ".join(missing[:8])
        QMessageBox.information(self, "مكتبات التشغيل", message)

    def _restore_saves(self) -> None:
        done, problems = self.engine.restore_saves()
        self._refresh()
        message = "\n".join(done[:10]) or "مفيش حاجة محتاجة ترجيع"
        if problems:
            message += "\n\nمشاكل:\n" + "\n".join(problems[:5])
        QMessageBox.information(self, "ملفات الحفظ", message)

    def _save(self) -> None:
        settings = self.engine.settings
        settings.cache_limit_gb = float(self.cache_box.value())
        settings.sound = self.sound_box.isChecked()
        settings_mod.save(self.engine.layout, settings)
        freed, removed = cache.enforce_cap(
            self.engine.layout, int(settings.cache_limit_gb * 1024**3),
            keep={self.engine.journal.session.id} if self.engine.journal else set(),
        )
        if removed:
            QMessageBox.information(
                self, "الكاش", f"اتمسح {len(removed)} جلسة قديمة واتحرر {cache.human(freed)}."
            )
        self.accept()


class HardwareDialog(QDialog):
    def __init__(self, engine: Engine, parent=None):
        super().__init__(parent)
        self.setWindowTitle("مواصفات الجهاز")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        hw = engine.hw
        rows = [
            ("النظام", hw.os_name),
            ("المعالج", hw.cpu),
            ("الأنوية", f"{hw.cores} نواة / {hw.threads} مسار"),
            ("الرام", f"{hw.ram_gb} GB"),
            ("كارت الشاشة", hw.gpu),
            ("VRAM", hw.vram_text),
            ("Vulkan", "متاح" if hw.vulkan else "مش متاح (DXVK مش هيشتغل)"),
            ("مكان التشغيل", engine.describe_drive()),
            ("المستوى التلقائي", engine.auto_level()),
        ]
        for label, value in rows:
            row = QHBoxLayout()
            name = QLabel(label)
            name.setObjectName("Muted")
            name.setFixedWidth(130)
            val = QLabel(str(value) or "-")
            val.setWordWrap(True)
            row.addWidget(name)
            row.addWidget(val, 1)
            layout.addLayout(row)
        for note in hw.notes:
            item = QLabel(f"• {note}")
            item.setWordWrap(True)
            item.setObjectName("Muted")
            layout.addWidget(item)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class MainWindow(QMainWindow):
    def __init__(self, engine: Engine):
        super().__init__()
        self.engine = engine
        self.layout_ = engine.layout
        self.games: list[library.Game] = []
        self.worker: LaunchWorker | None = None
        self.scanner: ScanWorker | None = None
        self.current_index = -1

        self.setWindowTitle("HYPER-VFX // ENGINE")
        self.setMinimumSize(1000, 660)
        self.setFocusPolicy(Qt.StrongFocus)
        self._build()

        self.pad = GamepadWatcher(self)
        self.pad.left.connect(lambda: self._move(1))
        self.pad.right.connect(lambda: self._move(-1))
        self.pad.accept.connect(self._launch_current)
        self.pad.menu.connect(self._open_settings)
        self.pad.start()

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.splash = Splash()
        self.splash.finished.connect(self._open_console)
        self.stack.addWidget(self.splash)

        home = QWidget()
        outer = QVBoxLayout(home)
        outer.setContentsMargins(22, 14, 22, 14)
        outer.setSpacing(10)

        top = QHBoxLayout()
        brand = QLabel("HYPER-VFX // ENGINE")
        brand.setObjectName("Title")
        top.addWidget(brand)
        top.addStretch(1)
        self.hw_button = QPushButton("مواصفات الجهاز")
        self.hw_button.clicked.connect(self._show_hardware)
        self.status_pill = QLabel("جاهز")
        self.status_pill.setObjectName("Pill")
        top.addWidget(self.hw_button)
        top.addWidget(self.status_pill)
        outer.addLayout(top)

        self.hw_line = QLabel("")
        self.hw_line.setObjectName("Muted")
        outer.addWidget(self.hw_line)

        self.tiles = TileRow()
        self.tiles.tile_clicked.connect(self._select)
        self.tiles.tile_activated.connect(self._launch_index)
        outer.addWidget(self.tiles, 1)

        detail = QFrame()
        detail.setObjectName("Card")
        detail_layout = QHBoxLayout(detail)
        detail_layout.setContentsMargins(16, 12, 16, 12)
        detail_layout.setSpacing(16)
        left = QVBoxLayout()
        self.game_title = QLabel("بجهّز الألعاب...")
        self.game_title.setObjectName("SectionTitle")
        self.verdict_label = QLabel("")
        self.verdict_label.setWordWrap(True)
        self.verdict_label.setAlignment(Qt.AlignTop | Qt.AlignRight)
        left.addWidget(self.game_title)
        left.addWidget(self.verdict_label, 1)
        detail_layout.addLayout(left, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel("المستوى التلقائي"))
        self.level_label = QLabel("")
        self.level_label.setObjectName("SectionTitle")
        right.addWidget(self.level_label)
        right.addWidget(QLabel("بروفايل الإعدادات"))
        self.profile_box = QComboBox()
        self.profile_box.setMinimumWidth(170)
        right.addWidget(self.profile_box)
        detail_layout.addLayout(right, 0)
        outer.addWidget(detail)

        self.progress = QLabel("")
        self.progress.setObjectName("Muted")
        outer.addWidget(self.progress)

        actions = QHBoxLayout()
        self.launch_btn = QPushButton("تشغيل اللعبة  (Enter)")
        self.launch_btn.setObjectName("Primary")
        self.launch_btn.clicked.connect(self._launch_current)
        self.rescan_btn = QPushButton("إعادة فحص الألعاب")
        self.rescan_btn.clicked.connect(lambda: self._scan(Path(self.engine.settings.library_root)))
        self.add_btn = QPushButton("إضافة لعبة")
        self.add_btn.clicked.connect(self._add_game)
        self.folder_btn = QPushButton("مجلد الألعاب")
        self.folder_btn.clicked.connect(self._pick_folder)
        self.settings_btn = QPushButton("إعدادات")
        self.settings_btn.clicked.connect(self._open_settings)
        for button in (self.launch_btn, self.rescan_btn, self.add_btn, self.folder_btn, self.settings_btn):
            actions.addWidget(button)
        outer.addLayout(actions)

        self.last_log = QLabel("جاهز.")
        self.last_log.setObjectName("Muted")
        self.last_log.setWordWrap(True)
        outer.addWidget(self.last_log)

        self.stack.addWidget(home)

    # --------------------------------------------------------------- boot
    def start(self) -> None:
        self._refresh_hardware_line()
        self.level_label.setText(self.engine.auto_level())
        self.splash.start()
        self._boot_engine()

    def _boot_engine(self) -> None:
        for line in self.engine.first_run().lines():
            self._log(line)
        recovery = self.engine.recover()
        for line in recovery.lines():
            self._log(line)
        if recovery.steps:
            self._log("لقيت جلسة قديمة مفتوحة، رجّعت كل حاجة اتغيّرت فيها.")
        freed, removed = cache.enforce_cap(
            self.layout_, int(self.engine.settings.cache_limit_gb * 1024**3)
        )
        if removed:
            self._log(f"الكاش وصل للسقف: اتمسح {len(removed)} جلسة قديمة ({cache.human(freed)}).")
        self._reload_profiles()
        self.games = library.load(self.layout_)
        self._refresh_tiles()

        root = self.engine.settings.library_root
        if root and Path(root).is_dir():
            self._scan(Path(root))
        elif self.games:
            self._refresh_tiles()
        else:
            QTimer.singleShot(600, self._pick_folder)

    def _open_console(self) -> None:
        self.stack.setCurrentIndex(1)
        self.setFocus()

    # ------------------------------------------------------------ helpers
    def _refresh_hardware_line(self) -> None:
        hw = self.engine.hw
        bits = [hw.gpu or "كارت غير معروف", f"رام {hw.ram_gb} GB" if hw.ram_gb else "رام؟"]
        if hw.vram_gb:
            bits.append(f"VRAM {hw.vram_gb:.1f} GB")
        bits.append("كارت مدمج" if hw.gpu_integrated else "كارت منفصل")
        self.hw_line.setText(" · ".join(bits) + "   |   " + self.engine.describe_drive())

    def _log(self, message: str) -> None:
        self.last_log.setText(message)
        self.engine.log(message)

    def _reload_profiles(self) -> None:
        self.profile_box.clear()
        self.profile_box.addItem("بدون بروفايل", "")
        for profile in profiles.list_profiles(self.layout_):
            self.profile_box.addItem(profile.name, profile.id)

    def _refresh_status(self) -> None:
        if self.engine.game_running:
            self.status_pill.setText("اللعبة شغالة")
            self.status_pill.setStyleSheet(f"color:{ACCENT};")
        elif self.engine.session_active:
            self.status_pill.setText("بيظبط الجهاز")
            self.status_pill.setStyleSheet(f"color:{WARN};")
        else:
            self.status_pill.setText("جاهز")
            self.status_pill.setStyleSheet(f"color:{MUTED};")

    def _refresh_tiles(self) -> None:
        self.tiles.set_games(self.games)
        if self.games:
            self._select(min(max(self.tiles.current, 0), len(self.games) - 1))
        else:
            self.game_title.setText("مفيش ألعاب لسه")
            self.verdict_label.setText("اختار مجلد الألعاب على الهارد، والبرنامج هيجيبهم لوحده بالكفارات.")
            self.launch_btn.setEnabled(False)

    # ------------------------------------------------------------ actions
    def _select(self, index: int) -> None:
        if not self.games:
            return
        self.current_index = max(0, min(index, len(self.games) - 1))
        self.tiles.set_current(self.current_index)
        game = self.games[self.current_index]
        self.game_title.setText(game.name)
        self.launch_btn.setEnabled(True)
        _info, verd = self.engine.analyse(game)
        game.verdict = verd.level
        colour = {verdict_mod.GOOD: OK, verdict_mod.MARGINAL: WARN,
                  verdict_mod.HARD: WARN, verdict_mod.NO: BAD}.get(verd.level, MUTED)
        text = f"<span style='color:{colour}; font-weight:700; font-size:15px;'>{verdict_mod.LEVEL_TEXT[verd.level]}</span>"
        text += f" &nbsp;·&nbsp; {verd.headline}"
        if verd.reasons:
            text += "<br>" + " · ".join(verd.reasons[:3])
        if verd.advice:
            text += f"<br><span style='color:{MUTED};'>{verd.advice[0]}</span>"
        protection = self.engine.protection(game)
        if protection is not None:
            text += (
                f"<br><span style='color:{BAD}; font-weight:700;'>"
                f"لعبة أونلاين بحماية {protection.vendor}: مش هلمس ملفاتها خالص "
                f"(مفيش حقن ولا إعدادات)، هشغّلها بخطة الطاقة وأولوية العملية بس."
                f"</span>"
            )
        self.verdict_label.setText(text)
        if game.profile:
            position = self.profile_box.findData(game.profile)
            if position >= 0:
                self.profile_box.setCurrentIndex(position)

    def _move(self, delta: int) -> None:
        if not self.games:
            return
        self._select((self.current_index + delta) % len(self.games))

    def _pick_folder(self) -> None:
        start = self.engine.settings.library_root or str(self.layout_.root)
        folder = QFileDialog.getExistingDirectory(self, "اختار مجلد الألعاب على الهارد", start)
        if not folder:
            if not self.games:
                self.progress.setText("مفيش مجلد ألعاب مختار - اضغط «مجلد الألعاب».")
            return
        self.engine.settings.library_root = folder
        settings_mod.save(self.layout_, self.engine.settings)
        self._scan(Path(folder))

    def _scan(self, root: Path) -> None:
        if self.scanner is not None and self.scanner.isRunning():
            return
        if not root or not Path(root).is_dir():
            return
        self.progress.setText("بفحص الهارد عن الألعاب...")
        self.scanner = ScanWorker(self.engine, Path(root), self.games)
        self.scanner.progress.connect(self.progress.setText)
        self.scanner.finished_games.connect(self._scan_done)
        self.scanner.start()

    def _scan_done(self, games: list[library.Game]) -> None:
        self.games = games
        self._refresh_tiles()
        self.progress.setText(f"لقيت {len(games)} لعبة على الهارد.")
        if games:
            self._log(f"{len(games)} لعبة جاهزة.")

    def _add_game(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "اختار ملف اللعبة", self.engine.settings.library_root or str(self.layout_.root),
            "ملفات تشغيل (*.exe)",
        )
        if not path:
            return
        exe = Path(path)
        folder = exe.parent
        game = library.Game(
            id=library.game_id(exe), name=folder.name or exe.stem,
            exe=str(exe), folder=str(folder),
        )
        _info, verd = self.engine.analyse(game)
        game.verdict = verd.level
        cover = covers.find_cover(folder)
        if cover:
            game.cover = str(cover)
        existing = {g.id: index for index, g in enumerate(self.games)}
        if game.id in existing:
            self.games[existing[game.id]] = game
        else:
            self.games.append(game)
        self._save_library()
        self._refresh_tiles()
        self._select(len(self.games) - 1)

    def _save_library(self) -> None:
        library.save(self.layout_, self.games, self.engine.settings.library_root)

    def _ask_save_conflict(self, game: library.Game) -> str:
        try:
            plan = saves.plan(self.layout_, game.id, game.name, Path(game.folder))
        except Exception:
            return ""
        if not plan.conflicts:
            return ""
        names = "، ".join(entry.machine_path.name for entry in plan.conflicts)
        box = QMessageBox(self)
        box.setWindowTitle("تعارض في ملفات الحفظ")
        box.setText(
            f"الجهاز ده فيه ملفات حفظ لـ {names}، وفولدر اللعبة فيه ملفات حفظ كمان.\n"
            "مش هلمس أي حاجة غير لما تختار."
        )
        machine_btn = box.addButton("استخدم حفظ الجهاز (هيتنسخ لفولدر اللعبة)", QMessageBox.AcceptRole)
        drive_btn = box.addButton("استخدم حفظ فولدر اللعبة", QMessageBox.AcceptRole)
        box.addButton("سيبها زي ما هي", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is machine_btn:
            return "machine"
        if box.clickedButton() is drive_btn:
            return "drive"
        return ""

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.engine, self)
        if dialog.exec() == QDialog.Accepted:
            self._log("الإعدادات اتحفظت.")

    def _show_hardware(self) -> None:
        HardwareDialog(self.engine, self).exec()

    # ------------------------------------------------------------- launch
    def _launch_current(self) -> None:
        if self.current_index >= 0:
            self._launch_index(self.current_index)

    def _launch_index(self, index: int) -> None:
        if not self.games:
            return
        if self.worker is not None and self.worker.isRunning():
            self._log("في لعبة شغالة بالفعل.")
            return
        game = self.games[index]
        profile_id = self.profile_box.currentData() or ""
        game.profile = profile_id
        self._save_library()
        protection = self.engine.protection(game)
        if protection is not None:
            self._log(f"{game.name}: {protection.vendor} - تشغيل آمن بدون أي حقن")
        save_choice = self._ask_save_conflict(game)
        sound.play(self.layout_.cache, self.engine.settings.sound)
        self._log(f"بشغّل {game.name} ...")
        self.launch_btn.setEnabled(False)
        self.worker = LaunchWorker(self.engine, game, profile_id, save_choice)
        self.worker.line.connect(self._log)
        self.worker.done.connect(self._launch_done)
        self.worker.closed.connect(self._game_closed)
        self.worker.start()
        QTimer.singleShot(300, self._refresh_status)

    def _launch_done(self, report: Report) -> None:
        for line in report.lines():
            self._log(line)
        self._refresh_status()

    def _game_closed(self, report: Report) -> None:
        for line in report.lines():
            self._log(line)
        self._log("اللعبة قفلت، وكل حاجة رجعت زي ما كانت.")
        self.launch_btn.setEnabled(True)
        self._refresh_status()

    # ------------------------------------------------------------- events
    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key_Right, Qt.Key_D):
            self._move(-1)
        elif key in (Qt.Key_Left, Qt.Key_A):
            self._move(1)
        elif key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self._launch_current()
        elif key == Qt.Key_F5:
            self._scan(Path(self.engine.settings.library_root or self.layout_.root))
        elif key == Qt.Key_S:
            self._open_settings()
        elif key == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.engine.session_active:
            answer = QMessageBox.question(
                self, "في تغييرات مفعّلة",
                "لسه في تغييرات مفعّلة، هرجّعها قبل ما أقفل. أكمل؟",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.engine.shutdown()
        self.pad.stop()
        event.accept()
