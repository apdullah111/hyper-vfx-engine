"""XInput gamepad polling (Windows only), no extra dependency.

Qt6 dropped QtGamepad, so the controller is read straight from XInput, which
covers Xbox-style pads including the ones people actually use on PC.
"""
from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

DPAD_UP = 0x0001
DPAD_DOWN = 0x0002
DPAD_LEFT = 0x0004
DPAD_RIGHT = 0x0008
BUTTON_START = 0x0010
BUTTON_BACK = 0x0020
BUTTON_A = 0x1000
BUTTON_B = 0x2000
BUTTON_X = 0x4000
BUTTON_Y = 0x8000


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", ctypes.c_ushort),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_ulong), ("Gamepad", XINPUT_GAMEPAD)]


@dataclass
class PadEvent:
    name: str


class GamepadWatcher(QObject):
    """Emits left/right/accept/back/menu when a pad button is newly pressed."""

    left = Signal()
    right = Signal()
    accept = Signal()
    back = Signal()
    menu = Signal()

    STICK_THRESHOLD = 18000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._last_buttons = 0
        self._last_x = 0
        self._available = False
        self._dll = None
        if sys.platform == "win32":
            for name in ("XInput1_4.dll", "XInput1_3.dll", "XInput9_1_0.dll"):
                try:
                    self._dll = ctypes.windll.LoadLibrary(name)
                    self._available = True
                    break
                except Exception:
                    continue
        self._timer = QTimer(self)
        self._timer.setInterval(70)
        self._timer.timeout.connect(self._poll)

    @property
    def available(self) -> bool:
        return self._available

    def start(self) -> None:
        if self._available:
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _poll(self) -> None:
        if not self._available or self._dll is None:
            return
        state = XINPUT_STATE()
        try:
            if self._dll.XInputGetState(0, ctypes.byref(state)) != 0:
                return
        except Exception:
            self._available = False
            self._timer.stop()
            return
        buttons = state.Gamepad.wButtons
        pressed = buttons & ~self._last_buttons
        self._last_buttons = buttons

        stick_x = state.Gamepad.sThumbLX
        if abs(stick_x) > self.STICK_THRESHOLD:
            if self._last_x == 0 or (self._last_x > 0) != (stick_x > 0):
                (self.right if stick_x > 0 else self.left).emit()
            self._last_x = stick_x
        elif abs(stick_x) < self.STICK_THRESHOLD // 2:
            self._last_x = 0

        if pressed & DPAD_LEFT:
            self.left.emit()
        if pressed & DPAD_RIGHT:
            self.right.emit()
        if pressed & BUTTON_A:
            self.accept.emit()
        if pressed & BUTTON_B:
            self.back.emit()
        if pressed & BUTTON_START:
            self.menu.emit()
