"""Entry point: GUI by default, plus a few headless modes for testing."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from . import __version__
from .core import library
from .core.engine import Engine
from .core.hardware import detect
from .core.paths import Layout
from .core.pe import PEParseError, read as read_pe
from .core import verdict as verdict_mod


def _print_json(payload) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _detect() -> int:
    hw = detect()
    _print_json(hw.as_dict())
    return 0


def _analyse(exe: str) -> int:
    path = Path(exe)
    if not path.exists():
        print(f"مش لاقي الملف: {path}", file=sys.stderr)
        return 2
    try:
        info = read_pe(path)
    except (OSError, PEParseError) as exc:
        print(f"مقدرتش أقرا الملف: {exc}", file=sys.stderr)
        return 3
    hw = detect(str(path.parent))
    verd = verdict_mod.build_verdict(hw, info, path.parent)
    _print_json(
        {
            "game": str(path),
            "arch": info.arch,
            "directx": info.directx,
            "build_year": info.build_year,
            "imports": info.graphics_dlls,
            "verdict": verd.level,
            "headline": verd.headline,
            "reasons": verd.reasons,
            "advice": verd.advice,
        }
    )
    return 0


def _selftest() -> int:
    """Dry-run one whole session on a scratch folder: ON, launch-less OFF, repair.

    It sets HYPERVFX_DRYRUN=1 first, so on a real Windows machine this test never
    touches the power plan, the memory list or any file outside its temp folder.
    """
    os.environ["HYPERVFX_DRYRUN"] = "1"
    from .core.journal import Journal
    from .core import undo

    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        layout = Layout(Path(tmp))
        engine = Engine(layout)
        created = engine.first_run()
        print("first_run:", *created.lines(), sep="\n  ")
        if not layout.cache.exists() or not layout.profiles.exists():
            failures.append("folders were not created")

        on = engine.prepare("VERY HIGH")
        print("ON:", *on.lines(), sep="\n  ")
        if not engine.session_active:
            failures.append("session did not become active")

        # simulate the app being killed: leave the journal on disk, then repair
        assert engine.journal is not None
        journal_before = len(engine.journal.session.ops)
        off = engine.shutdown()
        print("OFF:", *off.lines(), sep="\n  ")
        if engine.session_active:
            failures.append("session still active after OFF")
        if layout.session_file.exists():
            failures.append("journal file was not removed after a clean OFF")

        # crash path
        layout2 = Layout(Path(tmp) / "crash")
        layout2.ensure()
        journal = Journal(layout2)
        target = layout2.root / "touched.txt"
        target.write_text("new", encoding="utf-8")
        journal.record("file", note="test", target=str(target), backup=None, existed=False)
        journal.save()
        did, results = undo.recover_if_needed(layout2)
        print("repair:", did, [r.message for r in results])
        if not did:
            failures.append("crash recovery did not run")
        if target.exists():
            failures.append("crash recovery left a file it added")
        print(f"journal ops recorded: {journal_before}")
    if failures:
        print("FAILED:", failures, file=sys.stderr)
        return 1
    print("SELFTEST OK")
    return 0


def _demo_environment(root: Path) -> Engine:
    """A throwaway drive with fake games, used only to render the interface."""
    from .core.pebuild import build_pe

    layout = Layout(root)
    layout.ensure()
    demos = [
        ("Need for Speed Most Wanted", ("d3d9.dll",), 2005, "#2b1055", "#7597de"),
        ("Skyrim", ("d3d9.dll",), 2011, "#0b3d2e", "#1f7a5c"),
        ("GTA San Andreas", ("d3d9.dll",), 2004, "#3a1c1c", "#8c3b3b"),
        ("FIFA 19", ("d3d11.dll", "dxgi.dll"), 2018, "#0f2027", "#2c5364"),
        ("Call of Duty MW2", ("d3d11.dll",), 2022, "#241b3a", "#5c3d8f"),
    ]
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QLinearGradient

    games: list[library.Game] = []
    for index, (name, dlls, year, top, bottom) in enumerate(demos):
        folder = root / "Games" / name.replace(" ", "")
        folder.mkdir(parents=True, exist_ok=True)
        exe = folder / "game.exe"
        exe.write_bytes(build_pe("x86" if year < 2012 else "x64", dlls, 1_200_000_000 + year * 1000))
        cover_path = folder / "cover.png"
        image = QImage(392, 552, QImage.Format_RGB32)
        painter = QPainter(image)
        gradient = QLinearGradient(0, 0, 392, 552)
        gradient.setColorAt(0.0, QColor(top))
        gradient.setColorAt(1.0, QColor(bottom))
        painter.fillRect(0, 0, 392, 552, gradient)
        painter.setPen(QColor(255, 255, 255, 235))
        painter.setFont(QFont("Segoe UI", 30, QFont.Black))
        painter.drawText(image.rect().adjusted(24, 24, -24, -160), 0x0081, name)
        painter.end()
        image.save(str(cover_path))
        games.append(
            library.Game(
                id=library.game_id(exe), name=name, exe=str(exe), folder=str(folder),
                cover=str(cover_path),
            )
        )
    library.save(layout, games, str(root / "Games"))
    return Engine(layout)


def _screenshot(path: str, demo: bool = False, splash: bool = False) -> int:
    """Render the real window off-screen and save a PNG (used for visual checks)."""
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from .ui import theme
    from .ui.main_window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setLayoutDirection(Qt.RightToLeft)
    theme.apply(app)
    tmp = None
    if demo:
        tmp = tempfile.mkdtemp(prefix="hypervfx-demo-")
        engine = _demo_environment(Path(tmp))
    else:
        engine = Engine()
    window = MainWindow(engine)
    window.resize(1180, 760)
    window.show()
    app.processEvents()
    if splash:
        window.splash.start()
        for _ in range(60):
            app.processEvents()
            window.splash._advance()
            if window.splash._tick >= 1400:
                break
    else:
        window.start()
        for _ in range(3):
            app.processEvents()
        window._open_console()
        for _ in range(20):
            app.processEvents()
        window._select(1)
        app.processEvents()
    pixmap = window.grab()
    pixmap.save(path)
    print(f"saved {path} ({pixmap.width()}x{pixmap.height()})")
    return 0


def main(argv: list[str] | None = None) -> int:
    # A windowed build has no console: printing must not crash the app.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(
        prog="HYPER-VFX // ENGINE",
        description="محرك أداء محمول للألعاب على الهارد الخارجي",
    )
    parser.add_argument("--version", action="store_true", help="اطبع الإصدار")
    parser.add_argument("--detect", action="store_true", help="اطبع مواصفات الجهاز كـ JSON")
    parser.add_argument("--analyse", metavar="EXE", help="حلّل ملف لعبة واطبع التقدير")
    parser.add_argument("--selftest", action="store_true", help="اختبار داخلي بدون تغيير أي إعداد")
    parser.add_argument("--screenshot", metavar="PNG", help="ارسم الواجهة واحفظها صورة")
    parser.add_argument("--demo", action="store_true", help="مع --screenshot: ألعاب وهمية للعرض")
    parser.add_argument("--splash", action="store_true", help="مع --screenshot: صوّر شاشة البداية")
    args = parser.parse_args(argv)

    if args.version:
        print(__version__)
        return 0
    if args.detect:
        return _detect()
    if args.analyse:
        return _analyse(args.analyse)
    if args.selftest:
        return _selftest()
    if args.screenshot:
        return _screenshot(args.screenshot, demo=args.demo, splash=args.splash)

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from .ui import theme
    from .ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("HYPER-VFX // ENGINE")
    app.setLayoutDirection(Qt.RightToLeft)
    theme.apply(app)
    window = MainWindow(Engine())
    window.show()
    window.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
