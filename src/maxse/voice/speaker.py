"""Spoken replies using macOS 'say' and Windows SpeechSynthesizer."""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Callable
from typing import Any, Final, TextIO

from maxse.platform.common.detect import OSName, current_os
from maxse.voice.recorder import VoiceError

SPEAK_UNAVAILABLE_MESSAGE: Final[str] = (
    "spoken replies are only available on macOS and Windows for now"
)

_WINDOWS_SPEAK_SCRIPT: Final[str] = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$s.Speak($env:MAXSE_SPEAK_TEXT)"
)

PopenFactory = Callable[..., Any]


class SpeechPlayer:
    """Runs OS speech synthesis without a shell and stops it on interrupt or new speech."""

    def __init__(
        self,
        *,
        os_name: OSName | None = None,
        popen: PopenFactory | None = None,
        stream: TextIO | None = None,
    ) -> None:
        self._os_name = os_name
        self._popen: PopenFactory | None = popen
        self._stream = stream
        self._lock = threading.Lock()
        self._process: Any = None
        self._generation: int = 0

    def _resolve_os(self, os_name: OSName | None = None) -> OSName:
        if os_name is not None:
            return os_name
        if self._os_name is not None:
            return self._os_name
        return current_os()

    def supported(self, *, os_name: OSName | None = None) -> bool:
        """Return True when spoken replies are supported on the target OS."""
        return self._resolve_os(os_name) in {OSName.MACOS, OSName.WINDOWS}

    def is_speaking(self) -> bool:
        """Return True while a speech synthesis subprocess is still running."""
        with self._lock:
            proc = self._process
        if proc is None:
            return False
        if proc.poll() is not None:
            with self._lock:
                if self._process is proc:
                    self._process = None
            return False
        return True

    def wait(self, timeout: float | None = None) -> None:
        """Wait for any active speech synthesis subprocess to finish."""
        with self._lock:
            proc = self._process
        if proc is None:
            return
        if proc.poll() is not None:
            with self._lock:
                if self._process is proc:
                    self._process = None
            return
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return
        with self._lock:
            if self._process is proc:
                self._process = None

    def speak(self, text: str, *, os_name: OSName | None = None) -> None:
        """Speak text aloud on macOS ('say') or Windows (PowerShell SAPI) with shell=False."""
        target_os = self._resolve_os(os_name)
        if target_os not in {OSName.MACOS, OSName.WINDOWS}:
            if self._stream is None:
                print(SPEAK_UNAVAILABLE_MESSAGE)
            else:
                print(SPEAK_UNAVAILABLE_MESSAGE, file=self._stream)
            return

        if not text.strip():
            self.stop()
            return

        self.stop()
        with self._lock:
            gen = self._generation
        popen = subprocess.Popen if self._popen is None else self._popen
        if target_os is OSName.MACOS:
            argv = ["say", text]
            kwargs: dict[str, Any] = {
                "shell": False,
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            error_message = "macOS could not run 'say' for spoken replies."
        else:
            env = dict(os.environ)
            env["MAXSE_SPEAK_TEXT"] = text
            argv = ["powershell.exe", "-NoProfile", "-Command", _WINDOWS_SPEAK_SCRIPT]
            kwargs = {
                "shell": False,
                "env": env,
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            error_message = "Windows could not run PowerShell for spoken replies."

        try:
            proc = popen(argv, **kwargs)
        except (OSError, ValueError) as exc:
            raise VoiceError(error_message) from exc

        with self._lock:
            if self._generation != gen:
                discarded = proc
            else:
                self._process = proc
                discarded = None
        if discarded is not None:
            self._terminate_process(discarded)

    def _terminate_process(self, proc: Any) -> None:
        if proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)

    def stop(self) -> None:
        """Terminate any active speech synthesis process."""
        with self._lock:
            self._generation += 1
            proc = self._process
            self._process = None

        if proc is None:
            return
        self._terminate_process(proc)


_default_player = SpeechPlayer()


def speak(text: str, *, os_name: OSName | None = None) -> None:
    """Speak text aloud on macOS or Windows (stops any prior utterance first)."""
    _default_player.speak(text, os_name=os_name)


def stop_speaking() -> None:
    """Stop any utterance started through speak()."""
    _default_player.stop()
