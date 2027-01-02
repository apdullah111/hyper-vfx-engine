"""The engine: turns the switches into steps, and takes every step back.

Order of a session:
  recover leftovers -> create folders -> raise power plan -> prepare cache ->
  (optional) free standby memory -> launch game with the session environment ->
  restore everything -> delete the session cache.

Every machine-level step is written to the journal before it happens, so OFF -
or the next start after a crash - can put it back.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import anticheat, cache, library, power, process, profiles, runtimes, saves, settings as settings_mod, undo, verdict, wrappers
from .hardware import Hardware, detect
from .journal import Journal
from .paths import Layout
from .pe import PEInfo, PEParseError, read as read_pe
from .winapi import IS_WINDOWS, dryrun, is_admin


@dataclass
class Step:
    name: str
    ok: bool
    message: str


@dataclass
class Report:
    steps: list[Step] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(step.ok for step in self.steps) if self.steps else True

    def add(self, name: str, ok: bool, message: str) -> None:
        self.steps.append(Step(name, ok, message))

    def lines(self) -> list[str]:
        return [f"{'✓' if s.ok else '!'} {s.name}: {s.message}" for s in self.steps]


class Engine:
    def __init__(self, layout: Layout | None = None, hardware: Hardware | None = None):
        self.layout = layout or Layout()
        self.settings = settings_mod.load(self.layout)
        self.hw = hardware or detect(str(self.layout.root))
        self.journal: Journal | None = None
        self._proc = None
        self._lock = threading.Lock()
        self.log_lines: list[str] = []
        self.drive_mbps = 0.0
        self.route_temp_to_drive = True

    # -- logging ------------------------------------------------------------
    def log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        self.log_lines.append(line)
        try:
            self.layout.logs.mkdir(parents=True, exist_ok=True)
            with (self.layout.logs / f"{time.strftime('%Y-%m-%d')}.log").open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass

    # -- first run ----------------------------------------------------------
    def first_run(self) -> Report:
        report = Report()
        created = self.layout.ensure()
        report.add("المجلدات", True,
                   f"اتعملت {len(created)} مجلد على الهارد" if created else "المجلدات موجودة")
        if not self.layout.writable():
            report.add("صلاحية الكتابة", False, "مقدرش أكتب على الهارد - شغّل البرنامج من مكان فيه صلاحية كتابة")
            return report
        written = wrappers.materialise_bundled(self.layout)
        if written:
            report.add("ملفات الـ wrappers", True, f"اتفكّت {len(written)} ملف في مجلد wrappers")
        if not profiles.list_profiles(self.layout):
            folder = profiles.create_example(self.layout)
            report.add("بروفايل مثال", True, f"اتعمل مثال في {folder.name}")
        report.add("الهارد", True, self.describe_drive())
        return report

    def describe_drive(self) -> str:
        kind = self.hw.drive_kind
        label = {
            "removable": "هارد خارجي",
            "fixed": "قرص داخلي",
            "network": "مجلد شبكة",
            "unknown": "قرص غير معروف",
        }.get(kind, "قرص")
        free = ""
        try:
            from .winapi import free_space_gb

            free_gb = free_space_gb(str(self.layout.root))
            if free_gb >= 1000:
                free = f" · فاضي \u200e{free_gb / 1024:,.1f} TB"
            elif free_gb > 0:
                free = f" · فاضي \u200e{free_gb:,.0f} GB"
        except Exception:
            pass
        return f"{label}: {self.layout.root}{free}"

    # -- recovery -----------------------------------------------------------
    def recover(self) -> Report:
        report = Report()
        did, results = undo.recover_if_needed(self.layout)
        if did:
            for result in results:
                report.add("إصلاح جلسة سابقة", result.ok, result.message)
                self.log(f"إصلاح: {result.message}")
        return report

    # -- ON -----------------------------------------------------------------
    def prepare(self, level: str = "NORMAL") -> Report:
        with self._lock:
            report = Report()
            self.layout.ensure()
            if self.journal is None or not self.journal.pending:
                self.journal = Journal(self.layout)
                self.journal.session.boost_level = level
                self.journal.record("note", note=f"بداية جلسة - مستوى {level}")
                self.log(f"جلسة جديدة {self.journal.session.id} - {level}")

            freed, removed = cache.enforce_cap(
                self.layout,
                int(self.settings.cache_limit_gb * 1024**3),
                keep={self.journal.session.id},
            )
            if removed:
                report.add("سقف الكاش", True,
                           f"اتمسح {len(removed)} جلسة قديمة واتحرر {cache.human(freed)}")
                self.log(f"سقف الكاش: {len(removed)} جلسة قديمة ({cache.human(freed)})")

            target_plan, plan_name = power.choose_plan()
            if target_plan:
                before = power.get_active_plan()
                if before and before != target_plan:
                    self.journal.record("power_plan", note=f"خطة الطاقة: {before[:8]} -> {target_plan[:8]}",
                                        before=before, after=target_plan)
                    ok, message = power.set_plan(target_plan)
                    report.add("خطة الطاقة", ok, f"{plan_name}: {message}")
                    self.log(f"خطة الطاقة: {message}")
                else:
                    report.add("خطة الطاقة", True, f"الخطة الحالية مناسبة ({plan_name})")
            else:
                report.add("خطة الطاقة", True, "مفيش خطة High Performance على الجهاز، سبتها زي ما هي")

            if not self.drive_mbps:
                self.drive_mbps = cache.measure_write_mbps(self.layout.root)
            speed_class = cache.drive_class(self.drive_mbps)
            self.route_temp_to_drive = speed_class in ("fast", "medium", "unknown")
            if speed_class == "slow":
                report.add("سرعة الهارد", False,
                           f"الكتابة على الهارد {self.drive_mbps} MB/s - بطيء جداً، "
                           "فالكاش المؤقت مش هيتوجّه للهارد (الألعاب بتعلّق على الكتابة البطيئة). "
                           "كاش الـ shaders بس هو اللي هيفضل عليه.")
                self.log(f"الهارد بطيء ({self.drive_mbps} MB/s): الكاش المؤقت اتحوّل بره الهارد")
            else:
                report.add("سرعة الهارد", True,
                           f"الكتابة على الهارد {self.drive_mbps} MB/s ({speed_class})")
            cache_dir = self.layout.session_cache(self.journal.session.id)
            report.add("الكاش", True, f"كاش الجلسة على الهارد: {cache_dir.name}")

            if self.hw.ram_gb and self.hw.ram_gb <= 8:
                ok, message = free_standby_memory()
                report.add("تفريغ الرام", ok, message)
            return report

    # -- analyse ------------------------------------------------------------
    def analyse(self, game: library.Game) -> tuple[PEInfo | None, verdict.Verdict]:
        exe = Path(game.exe)
        try:
            info = read_pe(exe)
        except (OSError, PEParseError) as exc:
            info = None
            game.directx = "غير معروف"
            fake = verdict.Verdict(
                level=verdict.MARGINAL,
                headline="مقدرتش أقرا ملف اللعبة",
                reasons=[f"القراءة فشلت: {exc}"],
                advice=["جرّب تشغيلها وهنشوف، بس الأداة مش هتحقن wrapper من غير ما تعرف الـ DirectX."],
            )
            return None, fake
        game.arch = info.arch
        game.directx = info.directx
        game.build_year = info.build_year
        return info, verdict.build_verdict(self.hw, info, Path(game.folder))

    # -- launch -------------------------------------------------------------
    def protection(self, game: library.Game) -> anticheat.Detection | None:
        """Public check the interface uses to warn before a launch."""
        return anticheat.detect(Path(game.folder))

    def auto_level(self) -> str:
        """No switch for him to press: the hardware decides the level."""
        if not self.hw.gpu or self.hw.gpu_integrated or (0 < self.hw.vram_gb < 2):
            return "VERY HIGH"
        if self.hw.ram_gb and self.hw.ram_gb < 8:
            return "NORMAL"
        return "NORMAL" if (0 < self.hw.vram_gb < 4) else "LOW"

    def restore_saves(self) -> tuple[list[str], list[str]]:
        return saves.restore_saves(self.layout)

    def launch(self, game: library.Game, level: str = "",
               profile_id: str = "", wait: bool = True,
               on_line=None, on_exit=None, save_choice: str = "") -> Report:
        report = Report()
        level = level or self.auto_level()
        info, verd = self.analyse(game)
        self.log(f"تشغيل {game.name} - {verd.headline}")

        if not Path(game.exe).exists():
            report.add("اللعبة", False, "مش لاقي ملف اللعبة")
            return report

        self.prepare(level)
        journal = self.journal
        assert journal is not None
        journal.session.game = game.name
        journal.save()

        backup_dir = self.layout.backup_dir(journal.session.id)
        game_dir = Path(game.folder)

        # An anti-cheat means read-only: nothing is written into this folder.
        protection = anticheat.detect(game_dir)
        read_only = protection is not None
        if protection is not None:
            report.add("حماية اللعبة", True, protection.message)
            self.log(f"{game.name}: {protection.vendor} - تشغيل آمن بدون أي حقن")
            journal.record("note", note=f"read-only: {protection.vendor} في {game.name}")

        # 1) wrappers, only when the evidence supports them and the game is unprotected
        if read_only:
            report.add("حقن الـ wrapper", True,
                       f"اترفض: {protection.vendor} موجودة في فولدر اللعبة. مش هتحقن أي ملف.")
        elif info is not None and level in ("VERY HIGH", "NORMAL"):
            available = wrappers.installed_wrappers(self.layout)
            decision = wrappers.decide(
                info.graphics_dlls, info.arch, self.hw.vulkan, available, self.hw.gpu_integrated
            )
            if decision.ok:
                ok, _copied, messages = wrappers.inject(
                    self.layout, game_dir, decision, journal, backup_dir
                )
                report.add("حقن الـ wrapper", ok, decision.reason + " | " + " · ".join(messages))
                if ok and decision.kind == "dxvk":
                    note = wrappers.write_dxvk_conf(
                        game_dir, self.layout.session_cache(journal.session.id), journal, backup_dir
                    )
                    if note:
                        report.add("dxvk.conf", True, note)
            else:
                report.add("حقن الـ wrapper", True, "اتخطّى: " + decision.reason)
            for warning in decision.warnings:
                report.add("تحذير", True, warning)
        else:
            report.add("حقن الـ wrapper", True, "اتخطّى - المستوى LOW أو الملف غير مقروء")

        # 2) portable runtime repair - the step that turns "refuses to start" into "starts"
        if read_only:
            report.add("مكتبات التشغيل", True, "اتخطّى: مفيش كتابة في فولدر لعبة محمية")
        elif info is not None:
            missing = runtimes.resolve_missing(game_dir, info)
            if missing:
                repair = runtimes.repair(self.layout, game_dir, missing, info.arch, journal, backup_dir)
                report.add("مكتبات التشغيل", repair.ok, repair.summary())
                for note in repair.notes:
                    report.add("ملاحظة", True, note)
                self.log(f"مكتبات التشغيل: {repair.summary()}")
            else:
                report.add("مكتبات التشغيل", True, "كل المكتبات اللي اللعبة بتطلبها موجودة على الجهاز")

        # 3) portable saves: the store lives inside the game folder on the drive
        save_plan = saves.plan(self.layout, game.id, game.name, game_dir)
        if save_plan.entries:
            done, problems = saves.apply(
                self.layout, save_plan.entries, journal, backup_dir, choice=save_choice
            )
            if done or problems:
                report.add("الحفظ المحمول", not problems, " · ".join(done + problems))
                self.log("الحفظ المحمول: " + " · ".join(done + problems))
        else:
            report.add("الحفظ المحمول", True, "ملقيتش مجلد حفظ لهذه اللعبة على الجهاز ده")

        # 4) config profile
        if read_only:
            report.add("بروفايل الإعدادات", True, "اتخطّى: مفيش كتابة في فولدر لعبة محمية")
        elif profile_id:
            profile = next((p for p in profiles.list_profiles(self.layout) if p.id == profile_id), None)
            if profile:
                applied, messages = profiles.apply(self.layout, game_dir, profile, journal, backup_dir)
                report.add("بروفايل الإعدادات", applied, " · ".join(messages))
            else:
                report.add("بروفايل الإعدادات", False, f"مفيش بروفايل بالاسم {profile_id}")

        # 5) launch with the session environment
        env, cache_dir = cache.session_env(
            self.layout, journal.session.id, route_temp_to_drive=self.route_temp_to_drive
        )
        try:
            proc = process.spawn(Path(game.exe), env=env)
        except OSError as exc:
            report.add("تشغيل اللعبة", False, f"فشل التشغيل: {exc}")
            # The game never started, so nothing injected may stay behind.
            self.log("اللعبة مفتحتش - برجّع أي ملف اتحط في فولدرها")
            for result in undo.restore_all(journal):
                report.add("ترجيع", result.ok, result.message)
            cache.cleanup(cache_dir)
            journal.close()
            self.journal = None
            return report
        self._proc = proc
        ok, message = process.raise_priority(proc.pid)
        report.add("أولوية العملية", ok, message)
        report.add("اللعبة", True, f"شغالة (PID {proc.pid})")
        self.log(f"اللعبة شغالة PID {proc.pid}")
        if on_line:
            for line in report.lines():
                on_line(line)

        if wait:
            self.wait_for_game(on_exit=on_exit)
        return report

    def wait_for_game(self, on_exit=None) -> None:
        proc = self._proc
        if proc is None:
            return
        try:
            code = proc.wait()
        except Exception:
            code = -1
        self.log(f"اللعبة قفلت (كود {code}) - برجّع كل حاجة")
        report = self.shutdown()
        if on_exit:
            on_exit(report)

    # -- OFF ----------------------------------------------------------------
    def shutdown(self, remove_cache: bool = True) -> Report:
        with self._lock:
            report = Report()
            if self.journal is None or not self.journal.pending:
                report.add("الحالة", True, "مفيش جلسة شغالة، مفيش حاجة محتاجة ترجيع")
                return report
            results = undo.restore_all(self.journal)
            for result in results:
                report.add("ترجيع", result.ok, result.message)
                self.log(f"ترجيع: {result.message}")
            if remove_cache:
                cache_dir = self.layout.cache / self.journal.session.id
                ok, message = cache.cleanup(cache_dir)
                report.add("مسح الكاش", ok, message)
            self.journal.close()
            self.journal = None
            self._proc = None
            report.add("الحالة", True, "كل حاجة رجعت زي ما كانت")
            return report

    def cache_usage(self) -> int:
        return cache.size_bytes(self.layout.cache)

    def set_cache_limit(self, gigabytes: float) -> None:
        self.settings.cache_limit_gb = float(gigabytes)
        settings_mod.save(self.layout, self.settings)

    @property
    def session_active(self) -> bool:
        return self.journal is not None and self.journal.pending

    @property
    def game_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None


def free_standby_memory() -> tuple[bool, str]:
    """Ask Windows to drop the standby list. Needs admin; never fatal."""
    if dryrun() or not IS_WINDOWS:
        return True, "[اختبار] كان هيفضّي قائمة الـ standby"
    if not is_admin():
        return False, "تفريغ الرام محتاج تشغيل كمسؤول - اتخطّى"
    try:
        import ctypes

        SystemMemoryListInformation = 0x0050
        MemoryPurgeStandbyList = 4
        command = ctypes.c_int(MemoryPurgeStandbyList)
        status = ctypes.windll.ntdll.NtSetSystemInformation(
            SystemMemoryListInformation, ctypes.byref(command), ctypes.sizeof(command)
        )
        if status == 0:
            return True, "اتفرّغت قائمة الـ standby"
        return False, f"النظام رفض تفريغ الرام (0x{status & 0xFFFFFFFF:08x})"
    except Exception as exc:
        return False, f"تفريغ الرام مش متاح: {exc}"
