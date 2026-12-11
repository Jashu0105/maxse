"""Windows tray app (pystray), Win32 global hotkeys, and Run key login item."""

from __future__ import annotations

import ctypes
import importlib
import subprocess
import sys
import threading
from collections.abc import Callable
from typing import Any, Protocol

from maxse.platform.common.app import AppController, Hotkey
from maxse.platform.common.system import SystemActionError

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "Maxse"

_MOD_MAP: dict[str, int] = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "cmd": MOD_WIN,
}


def hotkey_win32(hotkey: Hotkey) -> tuple[int, int]:
    """Convert a parsed Hotkey to (Win32 modifier mask, virtual key code)."""
    mods = MOD_NOREPEAT
    for mod in hotkey.modifiers:
        mods |= _MOD_MAP[mod]
    vk = ord(hotkey.key.upper())
    return mods, vk


def run_key_command(executable: str | None = None) -> str:
    """Return the quoted command line stored in the Windows Run key."""
    exe = sys.executable if executable is None else executable
    return subprocess.list2cmdline([exe, "-m", "maxse", "tray"])


class RegistryStore(Protocol):
    """Abstraction over the per-user Windows Run registry key."""

    def get_value(self, name: str) -> str | None: ...

    def set_value(self, name: str, value: str) -> None: ...

    def delete_value(self, name: str) -> None: ...


class _WinregStore:
    def __init__(self, key_path: str = RUN_KEY_PATH) -> None:
        self._key_path = key_path
        self._winreg = importlib.import_module("winreg")

    def get_value(self, name: str) -> str | None:
        wr = self._winreg
        try:
            with wr.OpenKey(wr.HKEY_CURRENT_USER, self._key_path, 0, wr.KEY_READ) as key:
                value, _ = wr.QueryValueEx(key, name)
                return str(value)
        except FileNotFoundError:
            return None

    def set_value(self, name: str, value: str) -> None:
        wr = self._winreg
        with wr.CreateKey(wr.HKEY_CURRENT_USER, self._key_path) as key:
            wr.SetValueEx(key, name, 0, wr.REG_SZ, value)

    def delete_value(self, name: str) -> None:
        wr = self._winreg
        try:
            with wr.OpenKey(wr.HKEY_CURRENT_USER, self._key_path, 0, wr.KEY_SET_VALUE) as key:
                wr.DeleteValue(key, name)
        except FileNotFoundError:
            return


def login_enabled(store: RegistryStore | None = None) -> bool:
    """Return True if the Maxse Windows Run key entry is present."""
    backend = _WinregStore() if store is None else store
    return backend.get_value(RUN_VALUE_NAME) is not None


def set_login(
    enabled: bool,
    *,
    store: RegistryStore | None = None,
    executable: str | None = None,
) -> None:
    """Add or remove the Maxse Windows Run key entry."""
    backend = _WinregStore() if store is None else store
    if enabled:
        backend.set_value(RUN_VALUE_NAME, run_key_command(executable))
    else:
        backend.delete_value(RUN_VALUE_NAME)


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint),
        ("pt_x", ctypes.c_long),
        ("pt_y", ctypes.c_long),
    ]


class HotkeyListener:
    """Registers global Windows hotkeys on a background GetMessageW thread."""

    def __init__(self, bindings: dict[int, tuple[Hotkey, Callable[[], None]]]) -> None:
        self._bindings = bindings
        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._ready = threading.Event()
        self._error: Exception | None = None

    def start(self) -> None:
        windll = getattr(ctypes, "windll", None)
        if windll is None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5)
        if self._error is not None:
            raise self._error

    def _run(self) -> None:
        windll = getattr(ctypes, "windll", None)
        if windll is None:
            self._ready.set()
            return
        user32 = windll.user32
        kernel32 = windll.kernel32
        self._thread_id = int(kernel32.GetCurrentThreadId())

        registered: list[int] = []
        try:
            for hotkey_id, (hotkey, _cb) in self._bindings.items():
                mods, vk = hotkey_win32(hotkey)
                if not user32.RegisterHotKey(None, hotkey_id, mods, vk):
                    raise SystemActionError("Windows could not register a global hotkey.")
                registered.append(hotkey_id)
        except Exception as exc:
            for hid in registered:
                user32.UnregisterHotKey(None, hid)
            self._error = exc
            self._ready.set()
            return

        self._ready.set()
        msg = _MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                entry = self._bindings.get(int(msg.wParam))
                if entry is not None:
                    entry[1]()
        for hid in registered:
            user32.UnregisterHotKey(None, hid)

    def stop(self) -> None:
        windll = getattr(ctypes, "windll", None)
        if windll is not None and self._thread_id:
            windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2)


def run_tray(controller: AppController, hotkeys: tuple[Hotkey, Hotkey] | None = None) -> int:
    """Start the Windows system tray icon using pystray and Pillow."""
    try:
        pystray = importlib.import_module("pystray")
        image_mod = importlib.import_module("PIL.Image")
        draw_mod = importlib.import_module("PIL.ImageDraw")
    except ImportError as exc:
        raise SystemActionError(
            "the tray app needs pystray and pillow: pip install 'maxse[app]'"
        ) from exc

    img = image_mod.new("RGBA", (64, 64), (24, 34, 52, 255))
    draw = draw_mod.Draw(img)
    draw.ellipse((14, 14, 50, 50), fill=(92, 168, 255, 255))

    listener: HotkeyListener | None = None
    if hotkeys is not None:
        open_hk, stop_hk = hotkeys

        def _open_cb() -> None:
            controller.run_action("open")

        def _stop_cb() -> None:
            controller.run_action("stop")

        listener = HotkeyListener(
            {
                1: (open_hk, _open_cb),
                2: (stop_hk, _stop_cb),
            }
        )
        listener.start()

    def _quit(icon: Any, _item: Any) -> None:
        if listener is not None:
            listener.stop()
        controller.run_action("quit")
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(
            "Open Maxse",
            lambda _icon, _item: controller.run_action("open"),
            default=True,
        ),
        pystray.MenuItem(
            "Stop current task",
            lambda _icon, _item: controller.run_action("stop"),
        ),
        pystray.MenuItem(
            "Start at login",
            lambda _icon, _item: controller.run_action("login"),
            checked=lambda _item: controller.login_enabled(),
        ),
        pystray.MenuItem("Quit Maxse", _quit),
    )

    icon = pystray.Icon("Maxse", img, "Maxse", menu)
    try:
        icon.run()
    finally:
        if listener is not None:
            listener.stop()
    return 0
