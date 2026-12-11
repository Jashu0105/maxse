"""Tests for hotkeys, menu items/controller, LaunchAgent, and Windows Run key."""

from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

from maxse.platform.common.app import (
    AppController,
    Hotkey,
    hotkeys_from_env,
    menu_items,
    parse_hotkey,
)
from maxse.platform.macos.app import (
    LAUNCH_AGENT_LABEL,
    launch_agent_enabled,
    set_launch_agent,
)
from maxse.platform.windows.app import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_WIN,
    RUN_VALUE_NAME,
    hotkey_win32,
    login_enabled,
    run_key_command,
    set_login,
)


class _FakeRegistryStore:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get_value(self, name: str) -> str | None:
        return self.values.get(name)

    def set_value(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete_value(self, name: str) -> None:
        self.values.pop(name, None)


def test_hotkey_parsing_aliases_and_env() -> None:
    assert parse_hotkey("Control+Option+m") == Hotkey(modifiers=("ctrl", "alt"), key="m")
    assert parse_hotkey("command+windows+9") == Hotkey(modifiers=("cmd", "win"), key="9")

    for bad in ("m", "ctrl+", "bogus+m", "ctrl+f1", "ctrl+"):
        with pytest.raises(ValueError):
            parse_hotkey(bad)

    open_hk, stop_hk = hotkeys_from_env({})
    assert open_hk == Hotkey(modifiers=("ctrl", "alt"), key="m")
    assert stop_hk == Hotkey(modifiers=("ctrl", "alt"), key="s")

    custom_open, _ = hotkeys_from_env({"MAXSE_HOTKEY_OPEN": "shift+alt+k"})
    assert custom_open == Hotkey(modifiers=("shift", "alt"), key="k")


def test_menu_items_and_controller_dispatch() -> None:
    items = menu_items(login_enabled=True)
    assert [item.label for item in items] == [
        "Open Maxse",
        "Stop current task",
        "Start at login",
        "Quit Maxse",
    ]
    assert items[2].checked is True

    calls: list[str] = []
    login_state = {"on": False}
    ctrl = AppController(
        on_open=lambda: calls.append("open"),
        on_stop=lambda: calls.append("stop"),
        login_status=lambda: login_state["on"],
        set_login=lambda en: login_state.__setitem__("on", en),
        on_quit=lambda: calls.append("quit"),
    )
    ctrl.run_action("open")
    ctrl.run_action("stop")
    assert ctrl.run_action("login") is True
    assert login_state["on"] is True
    assert ctrl.run_action("login") is False
    ctrl.run_action("quit")
    assert calls == ["open", "stop", "quit"]

    with pytest.raises(ValueError):
        ctrl.run_action("unknown")


def test_macos_launch_agent_written_and_removed(tmp_path: Path) -> None:
    assert launch_agent_enabled(home=tmp_path) is False
    plist_path = set_launch_agent(True, home=tmp_path, executable="/usr/bin/python3")
    assert launch_agent_enabled(home=tmp_path) is True
    data = plistlib.loads(plist_path.read_bytes())
    assert data["Label"] == LAUNCH_AGENT_LABEL
    assert data["ProgramArguments"] == ["/usr/bin/python3", "-m", "maxse", "menubar"]
    assert data["RunAtLoad"] is True
    assert data["ProcessType"] == "Interactive"

    set_launch_agent(False, home=tmp_path)
    assert launch_agent_enabled(home=tmp_path) is False


def test_windows_run_key_and_hotkey_flags() -> None:
    store = _FakeRegistryStore()
    assert login_enabled(store) is False
    set_login(True, store=store, executable="C:\\Python312\\python.exe")
    assert login_enabled(store) is True
    assert store.get_value(RUN_VALUE_NAME) == run_key_command("C:\\Python312\\python.exe")
    set_login(False, store=store)
    assert login_enabled(store) is False

    mods, vk = hotkey_win32(Hotkey(modifiers=("ctrl", "alt", "cmd"), key="m"))
    assert mods == (MOD_CONTROL | MOD_ALT | MOD_WIN | MOD_NOREPEAT)
    assert vk == ord("M")
