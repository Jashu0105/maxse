"""Spoken replies using macOS 'say'."""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable
from typing import Any, Final, TextIO

from maxse.platform.common.detect import OSName, current_os
from maxse.voice.recorder import VoiceError

SPEAK_UNAVAILABLE_MESSAGE: Final[str] = "spoken replies are only available on macOS for now"

PopenFactory = Callable[..., Any]


class SpeechPlayer:
    """Runs macOS 'say' without a shell and terminates it on interrupt or new speech."""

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

    def speak(self, text: str, *, os_name: OSName | None = None) -> None:
        """Speak text aloud on macOS using ['say', text] with shell=False."""
        if os_name is not None:
            target_os = os_name
        elif self._os_name is not None:
            target_os = self._os_name
        else:
            target_os = current_os()
        if target_os is not OSName.MACOS:
            if self._stream is None:
                print(SPEAK_UNAVAILABLE_MESSAGE)
            else:
                print(SPEAK_UNAVAILABLE_MESSAGE, file=self._stream)
            return

        if not text.strip():
            self.stop()
            return

        self.stop()
        popen = subprocess.Popen if self._popen is None else self._popen
        try:
            proc = popen(
                ["say", text],
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise VoiceError("macOS could not run 'say' for spoken replies.") from exc

        with self._lock:
            self._process = proc

    def stop(self) -> None:
        """Terminate any active 'say' process."""
        with self._lock:
            proc = self._process
            self._process = None

        if proc is None:
            return
        if proc.poll() is not None:
            return

        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)


_default_player = SpeechPlayer()


def speak(text: str, *, os_name: OSName | None = None) -> None:
    """Speak text aloud using macOS 'say' (stops any prior utterance first)."""
    _default_player.speak(text, os_name=os_name)


def stop_speaking() -> None:
    """Stop any utterance started through speak()."""
    _default_player.stop()
