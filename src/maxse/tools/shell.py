"""Shell command tool with policy checks, timeout, and process-group kill."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import threading
import time
from typing import Any

from maxse.core.cancel import CancelToken
from maxse.platform.common.detect import OSName, current_os
from maxse.platform.common.shell import shell_argv
from maxse.safety.policy import Guard, ToolDenied, command_problem
from maxse.tools.registry import Tool

POLL_INTERVAL = 0.2
DEFAULT_TIMEOUT_SECONDS = 120


def _kill_process_tree(proc: subprocess.Popen[str], os_name: OSName) -> None:
    if proc.poll() is not None:
        return
    if os_name is OSName.WINDOWS:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def shell_tools(guard: Guard, os_name: OSName | None = None) -> list[Tool]:
    """Create the run_command tool bound to guard."""
    target_os = current_os() if os_name is None else os_name

    def run_command(args: dict[str, Any], cancel: CancelToken) -> str:
        command = str(args["command"])
        problem = command_problem(command)
        if problem is not None:
            raise ToolDenied(f"this command is blocked: {problem}")

        raw_dir = args.get("working_dir")
        workdir = guard.check(str(raw_dir) if raw_dir else guard.cwd, write=False)
        if not workdir.is_dir():
            return "error: working_dir is not an existing folder"

        timeout_seconds = int(args.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS))
        argv = shell_argv(command, target_os)

        popen_kwargs: dict[str, Any] = {
            "cwd": workdir,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "errors": "replace",
        }
        if target_os is OSName.WINDOWS:
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            popen_kwargs["start_new_session"] = True

        proc = subprocess.Popen(argv, **popen_kwargs)
        chunks: list[str] = []

        def _drain() -> None:
            if proc.stdout is not None:
                chunks.append(proc.stdout.read())

        reader = threading.Thread(target=_drain, daemon=True)
        reader.start()

        deadline = time.monotonic() + timeout_seconds
        timed_out = False

        while True:
            if cancel.cancelled:
                _kill_process_tree(proc, target_os)
                reader.join(timeout=2)
                cancel.check()

            try:
                proc.wait(timeout=POLL_INTERVAL)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() >= deadline:
                    timed_out = True
                    _kill_process_tree(proc, target_os)
                    break

        reader.join(timeout=2)
        output = "".join(chunks).rstrip("\n")
        exit_code = proc.returncode if proc.returncode is not None else -1
        if timed_out:
            return (
                f"exit code {exit_code}\n{output}\n[stopped: the command ran past its time limit]"
            )
        return f"exit code {exit_code}\n{output}"

    return [
        Tool(
            name="run_command",
            description="Run a shell command in an allowed folder.",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "working_dir": {"type": "string"},
                    "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 600},
                },
                "required": ["command"],
                "additionalProperties": False,
            },
            risk="system",
            handler=run_command,
        )
    ]
