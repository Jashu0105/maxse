"""macOS menu bar app (rumps) and LaunchAgent login item."""

from __future__ import annotations

import importlib
import plistlib
import sys
from pathlib import Path
from typing import Any

from maxse.platform.common.app import AppController
from maxse.platform.common.system import SystemActionError

LAUNCH_AGENT_LABEL = "com.maxse.agent"


def launch_agent_path(home: Path | None = None) -> Path:
    """Return the LaunchAgent plist path under the user's Library."""
    base = Path.home() if home is None else home
    return base / "Library" / "LaunchAgents" / f"{LAUNCH_AGENT_LABEL}.plist"


def launch_agent_enabled(home: Path | None = None) -> bool:
    """Return True if the LaunchAgent plist is currently installed."""
    return launch_agent_path(home).exists()


def set_launch_agent(
    enabled: bool,
    *,
    home: Path | None = None,
    executable: str | None = None,
) -> Path:
    """Write or remove the macOS LaunchAgent plist for starting at login."""
    path = launch_agent_path(home)
    if enabled:
        exe = sys.executable if executable is None else executable
        payload: dict[str, Any] = {
            "Label": LAUNCH_AGENT_LABEL,
            "ProgramArguments": [exe, "-m", "maxse", "menubar"],
            "RunAtLoad": True,
            "ProcessType": "Interactive",
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(plistlib.dumps(payload))
    else:
        path.unlink(missing_ok=True)
    return path


def run_menubar(controller: AppController) -> int:
    """Start the macOS menu bar app using rumps."""
    try:
        rumps = importlib.import_module("rumps")
    except ImportError as exc:
        raise SystemActionError("the menu bar needs rumps: pip install 'maxse[app]'") from exc

    app = rumps.App("Maxse", quit_button=None)

    open_item = rumps.MenuItem("Open Maxse", callback=lambda _sender: controller.run_action("open"))
    stop_item = rumps.MenuItem(
        "Stop current task", callback=lambda _sender: controller.run_action("stop")
    )
    login_item = rumps.MenuItem("Start at login")
    login_item.state = 1 if controller.login_enabled() else 0

    def _toggle_login(sender: Any) -> None:
        new_state = controller.run_action("login")
        sender.state = 1 if new_state else 0

    login_item.set_callback(_toggle_login)

    def _quit(_sender: Any) -> None:
        controller.run_action("quit")
        rumps.quit_application()

    quit_item = rumps.MenuItem("Quit Maxse", callback=_quit)
    app.menu = [open_item, stop_item, None, login_item, None, quit_item]
    app.run()
    return 0
