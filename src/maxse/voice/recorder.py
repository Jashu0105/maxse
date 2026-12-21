"""In-memory microphone recording for Maxse voice input."""

from __future__ import annotations

import contextlib
import importlib
import logging
from collections.abc import Callable
from typing import Any, Final

SAMPLE_RATE: Final[int] = 16_000
CHANNELS: Final[int] = 1
INSTALL_VOICE_MESSAGE: Final[str] = "voice input needs the voice extra: pip install 'maxse[voice]'"

_PERMISSION_MARKERS: Final[tuple[str, ...]] = (
    "permission",
    "denied",
    "not authorized",
    "access",
)

logger = logging.getLogger(__name__)


class VoiceError(RuntimeError):
    """A recoverable problem with voice input, transcription, or speech output."""


class VoiceExtraMissing(VoiceError):
    """Raised when an optional dependency in maxse[voice] is not installed."""


def _import_sounddevice() -> Any:
    try:
        return importlib.import_module("sounddevice")
    except ImportError as exc:
        raise VoiceExtraMissing(INSTALL_VOICE_MESSAGE) from exc


def _classify_mic_error(exc: Exception) -> VoiceError:
    detail = str(exc).lower()
    if any(marker in detail for marker in _PERMISSION_MARKERS):
        return VoiceError(
            "microphone permission was denied. Open System Settings > Privacy & Security > "
            "Microphone and allow your terminal app."
        )
    return VoiceError(
        "microphone is unavailable. Check that a microphone is connected and enabled in "
        "System Settings > Privacy & Security > Microphone."
    )


def record_until_enter(
    *,
    ask: Callable[[str], str] = input,
    sounddevice_module: Any = None,
) -> bytes:
    """Record 16 kHz mono float32 PCM into memory between two Enter presses.

    Audio samples stay strictly in memory, are never written to disk, and are
    never logged.
    """
    sd = _import_sounddevice() if sounddevice_module is None else sounddevice_module

    try:
        ask("Press Enter to start recording... ")
    except EOFError as exc:
        raise VoiceError("voice recording cancelled.") from exc

    chunks: list[bytes] = []

    def _callback(indata: Any, _frames: int, _time_info: Any, status: Any) -> None:
        if status:
            logger.debug("microphone stream reported a status flag")
        chunks.append(bytes(indata))

    try:
        stream = sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="float32",
            callback=_callback,
        )
        with stream, contextlib.suppress(EOFError):
            ask("Recording... Press Enter to stop. ")
    except KeyboardInterrupt:
        chunks.clear()
        raise
    except VoiceError:
        chunks.clear()
        raise
    except Exception as exc:
        chunks.clear()
        raise _classify_mic_error(exc) from exc

    audio = b"".join(chunks)
    chunks.clear()
    logger.debug("voice audio captured in memory: %d bytes", len(audio))
    return audio
