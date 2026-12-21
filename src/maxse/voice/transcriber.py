"""Local on-device speech-to-text using faster-whisper."""

from __future__ import annotations

import importlib
import logging
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final, Protocol

from maxse.core.logging_setup import RedactUserContent, UserContent
from maxse.voice.recorder import INSTALL_VOICE_MESSAGE, VoiceError, VoiceExtraMissing

DEFAULT_VOICE_MODEL: Final[str] = "base"

_MODEL_SIZES: Final[dict[str, str]] = {
    "tiny": "about 75 MB",
    "tiny.en": "about 75 MB",
    "base": "about 150 MB",
    "base.en": "about 150 MB",
    "small": "about 500 MB",
    "small.en": "about 500 MB",
    "medium": "about 1.5 GB",
    "medium.en": "about 1.5 GB",
    "large-v3": "about 3 GB",
    "large-v3-turbo": "about 1.6 GB",
}

logger = logging.getLogger(__name__)
logger.addFilter(RedactUserContent())


class Transcriber(Protocol):
    """Converts an in-memory 16 kHz mono float32 PCM buffer into text."""

    def transcribe(self, samples: bytes) -> str:
        """Transcribe audio samples and return the plain-text transcript."""


def voice_model_name(environ: Mapping[str, str] | None = None) -> str:
    """Return the configured Whisper model name (default 'base')."""
    env = os.environ if environ is None else environ
    return env.get("MAXSE_VOICE_MODEL", "").strip() or DEFAULT_VOICE_MODEL


def voice_language(environ: Mapping[str, str] | None = None) -> str | None:
    """Return the configured language code, or None for automatic detection."""
    env = os.environ if environ is None else environ
    value = env.get("MAXSE_VOICE_LANGUAGE", "").strip()
    return value or None


def models_dir(environ: Mapping[str, str] | None = None) -> Path:
    """Return the directory where downloaded speech models live.

    Never creates the directory on disk.
    """
    env = os.environ if environ is None else environ
    raw = env.get("MAXSE_HOME", "").strip()
    if raw:
        return Path(raw).expanduser() / "models"
    return Path.home() / ".local" / "share" / "maxse" / "models"


def download_prompt(model: str) -> str:
    """Format the first-run download consent prompt for a speech model."""
    size = _MODEL_SIZES.get(model)
    if size is not None:
        return f"The speech model '{model}' is not installed. Download it now ({size})? [y/N] "
    return f"The speech model '{model}' is not installed. Download it now? [y/N] "


def confirm_voice_download(model: str, *, ask: Callable[[str], str] = input) -> bool:
    """Ask the user before downloading a speech model from the network."""
    try:
        reply = ask(download_prompt(model))
    except EOFError:
        return False
    return reply.strip().lower() in {"y", "yes"}


def _import_faster_whisper() -> tuple[Any, Any]:
    try:
        fw = importlib.import_module("faster_whisper")
        fw_utils = importlib.import_module("faster_whisper.utils")
    except ImportError as exc:
        raise VoiceExtraMissing(INSTALL_VOICE_MESSAGE) from exc
    return fw, fw_utils


class FasterWhisperTranscriber:
    """Lazy on-device transcriber backed by faster-whisper.

    Downloads the model into MAXSE_HOME (default ~/.local/share/maxse/models)
    only after explicit user confirmation.
    """

    def __init__(
        self,
        *,
        model: str | None = None,
        language: str | None = None,
        download_root: Path | None = None,
        confirm_download: Callable[[str], bool] | None = None,
        model_loader: Callable[[str, Path], Any] | None = None,
        downloader: Callable[[str, Path], str] | None = None,
        is_installed: Callable[[str, Path], bool] | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.model_name = voice_model_name(environ) if model is None else model
        self.language = voice_language(environ) if language is None else language
        self.download_root = models_dir(environ) if download_root is None else download_root
        self._confirm_download = (
            confirm_voice_download if confirm_download is None else confirm_download
        )
        self._model_loader = model_loader
        self._downloader = downloader
        self._is_installed = is_installed
        self._loaded_model: Any = None

    def _find_local_model(self, fw_utils: Any | None) -> str | None:
        if self._is_installed is not None:
            installed = self._is_installed(self.model_name, self.download_root)
            return self.model_name if installed else None
        local_path = Path(self.model_name)
        if local_path.is_dir():
            return str(local_path)
        if not self.download_root.exists():
            return None
        if fw_utils is None:
            return None
        try:
            resolved = fw_utils.download_model(
                self.model_name,
                cache_dir=str(self.download_root),
                local_files_only=True,
            )
        except Exception:
            return None
        return str(resolved)

    def ensure_loaded(self) -> Any:
        """Load the Whisper model lazily, prompting before any network download."""
        if self._loaded_model is not None:
            return self._loaded_model

        fw: Any | None = None
        fw_utils: Any | None = None
        if self._model_loader is None or self._downloader is None:
            fw, fw_utils = _import_faster_whisper()

        model_path = self._find_local_model(fw_utils)
        if model_path is None:
            approved = self._confirm_download(self.model_name)
            if not approved:
                raise VoiceError(f"speech model '{self.model_name}' was not downloaded.")
            self.download_root.mkdir(parents=True, exist_ok=True)
            if self._downloader is not None:
                model_path = self._downloader(self.model_name, self.download_root)
            else:
                if fw_utils is None:
                    raise VoiceError("faster-whisper utilities are not loaded.")
                try:
                    model_path = str(
                        fw_utils.download_model(
                            self.model_name,
                            cache_dir=str(self.download_root),
                            local_files_only=False,
                        )
                    )
                except Exception as exc:
                    raise VoiceError(
                        f"could not download speech model '{self.model_name}'."
                    ) from exc

        if self._model_loader is not None:
            self._loaded_model = self._model_loader(model_path, self.download_root)
        else:
            if fw is None:
                raise VoiceError("faster-whisper is not loaded.")
            try:
                self._loaded_model = fw.WhisperModel(
                    model_path,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(self.download_root),
                    local_files_only=True,
                )
            except Exception as exc:
                raise VoiceError(f"could not load speech model '{self.model_name}'.") from exc

        return self._loaded_model

    def transcribe(self, samples: bytes) -> str:
        """Transcribe raw 16 kHz mono float32 PCM bytes into text."""
        if not samples:
            return ""
        if len(samples) % 4 != 0:
            raise VoiceError("audio buffer is not valid 16 kHz float32 PCM.")

        model = self.ensure_loaded()
        if self._model_loader is None:
            np = importlib.import_module("numpy")
            audio_input: Any = np.frombuffer(samples, dtype=np.float32)
        else:
            audio_input = samples

        try:
            segments, _info = model.transcribe(audio_input, language=self.language)
            parts = [str(segment.text).strip() for segment in segments if str(segment.text).strip()]
        except VoiceError:
            raise
        except Exception as exc:
            raise VoiceError("could not transcribe the recorded audio.") from exc

        transcript = " ".join(parts)
        logger.debug("voice transcript ready: %s", UserContent(transcript))
        return transcript
