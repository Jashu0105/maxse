"""Local-first voice input and macOS spoken replies for Maxse."""

from maxse.voice.recorder import (
    CHANNELS,
    INSTALL_VOICE_MESSAGE,
    SAMPLE_RATE,
    VoiceError,
    VoiceExtraMissing,
    record_until_enter,
)
from maxse.voice.speaker import (
    SPEAK_UNAVAILABLE_MESSAGE,
    SpeechPlayer,
    speak,
    stop_speaking,
)
from maxse.voice.transcriber import (
    DEFAULT_VOICE_MODEL,
    FasterWhisperTranscriber,
    Transcriber,
    confirm_voice_download,
    download_prompt,
    models_dir,
    voice_language,
    voice_model_name,
)

__all__ = [
    "CHANNELS",
    "DEFAULT_VOICE_MODEL",
    "FasterWhisperTranscriber",
    "INSTALL_VOICE_MESSAGE",
    "SAMPLE_RATE",
    "SPEAK_UNAVAILABLE_MESSAGE",
    "SpeechPlayer",
    "Transcriber",
    "VoiceError",
    "VoiceExtraMissing",
    "confirm_voice_download",
    "download_prompt",
    "models_dir",
    "record_until_enter",
    "speak",
    "stop_speaking",
    "voice_language",
    "voice_model_name",
]
