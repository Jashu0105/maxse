"""macOS platform backend."""

from maxse.platform.macos.app import (
    LAUNCH_AGENT_LABEL,
    launch_agent_enabled,
    launch_agent_path,
    run_menubar,
    set_launch_agent,
)
from maxse.platform.macos.system import MacSystem
from maxse.platform.macos.trash import MacTrasher, finder_delete_argv

__all__ = [
    "LAUNCH_AGENT_LABEL",
    "MacSystem",
    "MacTrasher",
    "finder_delete_argv",
    "launch_agent_enabled",
    "launch_agent_path",
    "run_menubar",
    "set_launch_agent",
]
