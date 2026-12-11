"""Shared menu, hotkey, and login controller logic."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass

DEFAULT_HOTKEY_OPEN = "ctrl+alt+m"
DEFAULT_HOTKEY_STOP = "ctrl+alt+s"

_MODIFIER_ALIASES: dict[str, str] = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "alt": "alt",
    "option": "alt",
    "shift": "shift",
    "cmd": "cmd",
    "command": "cmd",
    "win": "win",
    "windows": "win",
}


@dataclass(frozen=True)
class Hotkey:
    """Parsed global keyboard shortcut."""

    modifiers: tuple[str, ...]
    key: str


@dataclass(frozen=True)
class MenuItem:
    """Menu entry definition shared by macOS menu bar and Windows tray."""

    id: str
    label: str
    checked: bool = False


def parse_hotkey(raw: str) -> Hotkey:
    """Parse a hotkey string such as 'ctrl+alt+m' into modifiers and key."""
    parts = [part.strip().lower() for part in raw.split("+") if part.strip()]
    if len(parts) < 2:
        raise ValueError(f"Hotkey must include at least one modifier and one key: {raw!r}")

    key = parts[-1]
    if len(key) != 1 or not (key.isascii() and key.isalnum()):
        raise ValueError(f"Hotkey key must be a single ASCII letter or digit: {raw!r}")

    modifiers: list[str] = []
    for part in parts[:-1]:
        canonical = _MODIFIER_ALIASES.get(part)
        if canonical is None:
            raise ValueError(f"Unknown hotkey modifier {part!r} in {raw!r}")
        if canonical not in modifiers:
            modifiers.append(canonical)

    return Hotkey(modifiers=tuple(modifiers), key=key)


def hotkeys_from_env(environ: Mapping[str, str] | None = None) -> tuple[Hotkey, Hotkey]:
    """Read open and stop hotkeys from the environment with defaults."""
    env: Mapping[str, str] = os.environ if environ is None else environ
    raw_open = env.get("MAXSE_HOTKEY_OPEN", "").strip() or DEFAULT_HOTKEY_OPEN
    raw_stop = env.get("MAXSE_HOTKEY_STOP", "").strip() or DEFAULT_HOTKEY_STOP
    return parse_hotkey(raw_open), parse_hotkey(raw_stop)


def menu_items(*, login_enabled: bool = False) -> tuple[MenuItem, ...]:
    """Return the standard menu items for the menu bar or tray."""
    return (
        MenuItem(id="open", label="Open Maxse"),
        MenuItem(id="stop", label="Stop current task"),
        MenuItem(id="login", label="Start at login", checked=login_enabled),
        MenuItem(id="quit", label="Quit Maxse"),
    )


class AppController:
    """Dispatches menu and hotkey actions for the desktop app shell."""

    def __init__(
        self,
        *,
        on_open: Callable[[], None] | None = None,
        on_stop: Callable[[], None] | None = None,
        login_status: Callable[[], bool] | None = None,
        set_login: Callable[[bool], None] | None = None,
        on_quit: Callable[[], None] | None = None,
    ) -> None:
        self._on_open = on_open or (lambda: None)
        self._on_stop = on_stop or (lambda: None)
        self._login_status = login_status or (lambda: False)
        self._set_login = set_login or (lambda _enabled: None)
        self._on_quit = on_quit or (lambda: None)

    def login_enabled(self) -> bool:
        return self._login_status()

    def run_action(self, action: str) -> bool | None:
        if action == "open":
            self._on_open()
            return None
        if action == "stop":
            self._on_stop()
            return None
        if action == "login":
            new_state = not self._login_status()
            self._set_login(new_state)
            return new_state
        if action == "quit":
            self._on_quit()
            return None
        raise ValueError(f"Unknown app action: {action!r}")
