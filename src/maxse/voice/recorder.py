"""In-memory microphone recording for Maxse voice input."""

from __future__ import annotations

import contextlib
import importlib
import logging
import math
import os
import struct
import threading
import time
import unicodedata
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any, Final

from maxse.core.cancel import CancelToken

SAMPLE_RATE: Final[int] = 16_000
CHANNELS: Final[int] = 1
INSTALL_VOICE_MESSAGE: Final[str] = "voice input needs the voice extra: pip install 'maxse[voice]'"
DEFAULT_SILENCE_THRESHOLD: Final[float] = 0.015
DEFAULT_SILENCE_SECONDS: Final[float] = 1.2
DEFAULT_MAX_UTTERANCE_SECONDS: Final[float] = 30.0
PRE_ROLL_CHUNKS: Final[int] = 5

_POLL_INTERVAL_SECONDS: Final[float] = 0.05
_STOP_PHRASES: Final[frozenset[str]] = frozenset(
    {
        "stop listening",
        "exit voice mode",
        "exit voice",
        "quit voice",
        "stop voice",
        "goodbye maxse",
    }
)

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


def pcm_float32_rms(chunk: bytes) -> float:
    """Compute root-mean-square amplitude for little-endian float32 PCM bytes."""
    usable = len(chunk) - (len(chunk) % 4)
    if usable == 0:
        return 0.0
    total = 0.0
    count = 0
    for (sample,) in struct.iter_unpack("<f", memoryview(chunk)[:usable]):
        if math.isfinite(sample):
            total += sample * sample
            count += 1
    if count == 0:
        return 0.0
    return math.sqrt(total / count)


def _parse_positive_float(raw: str | None, default: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        return default
    if not math.isfinite(value) or value <= 0.0:
        return default
    return value


def voice_vad_settings(environ: Mapping[str, str] | None = None) -> tuple[float, float, float]:
    """Return (silence_threshold, silence_seconds, max_seconds) from environment with defaults."""
    env = os.environ if environ is None else environ
    threshold = _parse_positive_float(
        env.get("MAXSE_VOICE_SILENCE_THRESHOLD"),
        DEFAULT_SILENCE_THRESHOLD,
    )
    silence = _parse_positive_float(
        env.get("MAXSE_VOICE_SILENCE_SECONDS"),
        DEFAULT_SILENCE_SECONDS,
    )
    max_seconds = _parse_positive_float(
        env.get("MAXSE_VOICE_MAX_SECONDS"),
        DEFAULT_MAX_UTTERANCE_SECONDS,
    )
    return threshold, silence, max_seconds


def is_stop_phrase(transcript: str) -> bool:
    """Return True if transcript matches a hands-free voice mode stop phrase."""
    cleaned = "".join(
        " " if unicodedata.category(ch).startswith("P") else ch for ch in transcript.lower()
    )
    normalized = " ".join(cleaned.split())
    return normalized in _STOP_PHRASES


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


def record_utterance_vad(
    *,
    cancel: CancelToken | None = None,
    silence_threshold: float | None = None,
    silence_seconds: float | None = None,
    max_seconds: float | None = None,
    max_wait_seconds: float | None = None,
    sounddevice_module: Any = None,
    environ: Mapping[str, str] | None = None,
) -> bytes:
    """Record one utterance of 16 kHz mono float32 PCM using energy-based VAD.

    Audio samples stay strictly in memory, are never written to disk, and are
    never logged. Returns b"" when cancelled or when max_wait_seconds expires
    before speech begins.
    """
    if cancel is not None and cancel.cancelled:
        return b""

    default_threshold, default_silence, default_max = voice_vad_settings(environ)
    threshold = default_threshold if silence_threshold is None else silence_threshold
    silence_limit = default_silence if silence_seconds is None else silence_seconds
    max_limit = default_max if max_seconds is None else max_seconds

    sd = _import_sounddevice() if sounddevice_module is None else sounddevice_module

    lock = threading.Lock()
    done = threading.Event()
    pre_roll: deque[bytes] = deque(maxlen=PRE_ROLL_CHUNKS)
    chunks: list[bytes] = []
    started_speaking = False
    speech_start: float | None = None
    last_voice: float | None = None
    wait_start = time.monotonic()
    cancelled = False

    def _callback(indata: Any, _frames: int, _time_info: Any, status: Any) -> None:
        nonlocal started_speaking, speech_start, last_voice, cancelled
        if status:
            logger.debug("microphone stream reported a status flag")
        data = bytes(indata)
        if cancel is not None and cancel.cancelled:
            with lock:
                cancelled = True
                done.set()
            return
        rms = pcm_float32_rms(data)
        now = time.monotonic()
        with lock:
            if done.is_set():
                return
            if not started_speaking:
                if rms >= threshold:
                    started_speaking = True
                    speech_start = now
                    last_voice = now
                    chunks.extend(pre_roll)
                    pre_roll.clear()
                    chunks.append(data)
                else:
                    pre_roll.append(data)
                    if max_wait_seconds is not None and now - wait_start >= max_wait_seconds:
                        done.set()
            else:
                chunks.append(data)
                if rms >= threshold:
                    last_voice = now
                elif last_voice is not None and now - last_voice >= silence_limit:
                    done.set()
                if speech_start is not None and now - speech_start >= max_limit:
                    done.set()

    audio = b""
    try:
        stream = sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="float32",
            callback=_callback,
        )
        with stream:
            while not done.is_set():
                if cancel is not None and cancel.cancelled:
                    with lock:
                        cancelled = True
                        done.set()
                    break
                now = time.monotonic()
                with lock:
                    if started_speaking:
                        if last_voice is not None and now - last_voice >= silence_limit:
                            done.set()
                            break
                        if speech_start is not None and now - speech_start >= max_limit:
                            done.set()
                            break
                    elif max_wait_seconds is not None and now - wait_start >= max_wait_seconds:
                        done.set()
                        break
                done.wait(timeout=_POLL_INTERVAL_SECONDS)
        with lock:
            if not cancelled and not (cancel is not None and cancel.cancelled) and started_speaking:
                audio = b"".join(chunks)
    except KeyboardInterrupt:
        raise
    except VoiceError:
        raise
    except Exception as exc:
        raise _classify_mic_error(exc) from exc
    finally:
        with lock:
            done.set()
            chunks.clear()
            pre_roll.clear()

    logger.debug("voice audio captured in memory: %d bytes", len(audio))
    return audio
