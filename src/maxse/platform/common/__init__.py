"""Code shared by every platform backend."""

from maxse.platform.common.app import (
    DEFAULT_HOTKEY_OPEN,
    DEFAULT_HOTKEY_STOP,
    AppController,
    Hotkey,
    MenuItem,
    hotkeys_from_env,
    menu_items,
    parse_hotkey,
)
from maxse.platform.common.detect import OSName, current_os
from maxse.platform.common.shell import shell_argv
from maxse.platform.common.system import (
    CommandRunner,
    SystemActionError,
    SystemBackend,
    UnsupportedSystem,
    default_system,
    validate_target,
)
from maxse.platform.common.trash import (
    Trasher,
    TrashError,
    UnsupportedTrasher,
    default_trasher,
)

__all__ = [
    "AppController",
    "CommandRunner",
    "DEFAULT_HOTKEY_OPEN",
    "DEFAULT_HOTKEY_STOP",
    "Hotkey",
    "MenuItem",
    "OSName",
    "SystemActionError",
    "SystemBackend",
    "TrashError",
    "Trasher",
    "UnsupportedSystem",
    "UnsupportedTrasher",
    "current_os",
    "default_system",
    "default_trasher",
    "hotkeys_from_env",
    "menu_items",
    "parse_hotkey",
    "shell_argv",
    "validate_target",
]
