"""Console sink for streaming agent output to stdout."""

from __future__ import annotations

import sys
from typing import TextIO


class ConsoleSink:
    """Streams model text and tool step updates to a text stream."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream
        self._mid_line = False

    def _out(self) -> TextIO:
        return sys.stdout if self._stream is None else self._stream

    def on_text(self, text: str) -> None:
        if not text:
            return
        out = self._out()
        out.write(text)
        out.flush()
        self._mid_line = not text.endswith("\n")

    def on_step(self, message: str) -> None:
        out = self._out()
        if self._mid_line:
            out.write("\n")
            self._mid_line = False
        out.write(f"[{message}]\n")
        out.flush()

    def finish(self) -> None:
        if self._mid_line:
            out = self._out()
            out.write("\n")
            out.flush()
            self._mid_line = False
