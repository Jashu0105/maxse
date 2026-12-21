"""Offline tests for Maxse voice input, transcription privacy, approvals, and spoken replies."""

from __future__ import annotations

import builtins
import io
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from maxse.cli import main as cli_main
from maxse.core.logging_setup import REDACTED
from maxse.models.base import TextDelta, ToolCall, ToolCallRequest
from maxse.models.mock import MockProvider
from maxse.platform.common.detect import OSName
from maxse.voice import (
    INSTALL_VOICE_MESSAGE,
    SAMPLE_RATE,
    SPEAK_UNAVAILABLE_MESSAGE,
    FasterWhisperTranscriber,
    SpeechPlayer,
    VoiceError,
    VoiceExtraMissing,
    download_prompt,
    models_dir,
    record_until_enter,
    speak,
    stop_speaking,
    voice_language,
    voice_model_name,
)


class _FakeRawInputStream:
    def __init__(
        self,
        *,
        samplerate: int,
        channels: int,
        dtype: str,
        callback: Callable[[Any, int, Any, Any], None],
        samples: bytes,
    ) -> None:
        self.samplerate = samplerate
        self.channels = channels
        self.dtype = dtype
        self._callback = callback
        self._samples = samples
        self.entered = False
        self.exited = False

    def __enter__(self) -> _FakeRawInputStream:
        self.entered = True
        self._callback(self._samples, len(self._samples) // 4, None, 0)
        return self

    def __exit__(self, *_exc: object) -> None:
        self.exited = True


class _FakeSoundDevice:
    def __init__(self, samples: bytes = b"", error: Exception | None = None) -> None:
        self.samples = samples
        self.error = error
        self.streams: list[_FakeRawInputStream] = []

    def RawInputStream(  # noqa: N802
        self,
        *,
        samplerate: int,
        channels: int,
        dtype: str,
        callback: Callable[[Any, int, Any, Any], None],
    ) -> _FakeRawInputStream:
        if self.error is not None:
            raise self.error
        stream = _FakeRawInputStream(
            samplerate=samplerate,
            channels=channels,
            dtype=dtype,
            callback=callback,
            samples=self.samples,
        )
        self.streams.append(stream)
        return stream


class _FakeProcess:
    def __init__(self) -> None:
        self.terminated = False
        self.killed = False
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15

    def wait(self, timeout: float | None = None) -> int:
        del timeout
        return 0 if self.returncode is None else self.returncode

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


@dataclass
class _FakeSegment:
    text: str


class _FakeWhisperModel:
    def __init__(self, text: str) -> None:
        self._text = text
        self.calls: list[tuple[Any, str | None]] = []

    def transcribe(self, audio: Any, language: str | None = None) -> tuple[list[_FakeSegment], Any]:
        self.calls.append((audio, language))
        return [_FakeSegment(self._text)], SimpleNamespace(language=language or "en")


class _FakeTranscriber:
    def __init__(self, transcript: str) -> None:
        self._transcript = transcript
        self.received: list[bytes] = []

    def transcribe(self, samples: bytes) -> str:
        self.received.append(samples)
        return self._transcript


def _input_sequence(lines: list[str]) -> Callable[[str], str]:
    items = iter(lines)

    def _ask(_prompt: str = "") -> str:
        try:
            return next(items)
        except StopIteration:
            raise EOFError from None

    return _ask


def test_record_buffer_stays_in_memory_and_writes_no_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("MAXSE_HOME", str(tmp_path / "maxse_home"))
    raw_pcm = b"\x00\x00\x00\x00" * 16
    sd = _FakeSoundDevice(samples=raw_pcm)

    captured = record_until_enter(ask=_input_sequence(["", ""]), sounddevice_module=sd)

    assert captured == raw_pcm
    assert len(sd.streams) == 1
    assert sd.streams[0].samplerate == SAMPLE_RATE
    assert sd.streams[0].channels == 1
    assert sd.streams[0].dtype == "float32"
    assert sd.streams[0].entered is True
    assert sd.streams[0].exited is True
    assert list(tmp_path.rglob("*")) == []


def test_record_error_messages_for_permission_and_unavailable() -> None:
    denied = _FakeSoundDevice(error=RuntimeError("Permission denied accessing microphone"))
    with pytest.raises(VoiceError, match="permission was denied"):
        record_until_enter(ask=_input_sequence(["", ""]), sounddevice_module=denied)

    missing = _FakeSoundDevice(error=OSError("no default input device"))
    with pytest.raises(VoiceError, match="microphone is unavailable"):
        record_until_enter(ask=_input_sequence(["", ""]), sounddevice_module=missing)


def test_transcript_never_appears_in_caplog_at_debug(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_transcript = "wire twelve thousand dollars to account 998877"
    fake_model = _FakeWhisperModel(secret_transcript)
    transcriber = FasterWhisperTranscriber(
        download_root=tmp_path / "models",
        is_installed=lambda _m, _r: True,
        downloader=lambda _m, _r: str(tmp_path / "models"),
        model_loader=lambda _p, _r: fake_model,
    )

    # Earlier CLI tests call configure_logging(), which turns off propagation on "maxse".
    # Re-enable it here so caplog receives records directly at DEBUG level.
    monkeypatch.setattr(logging.getLogger("maxse"), "propagate", True)
    with caplog.at_level(logging.DEBUG, logger="maxse"):
        result = transcriber.transcribe(b"\x00\x00\x00\x00" * 8)

    assert result == secret_transcript
    assert secret_transcript not in caplog.text
    assert REDACTED in caplog.text
    assert list(tmp_path.rglob("*")) == []

    caplog.clear()
    monkeypatch.setattr(cli_main, "_record_voice", lambda: b"\x00\x00\x00\x00" * 8)
    monkeypatch.setattr(cli_main, "_make_transcriber", lambda: _FakeTranscriber(secret_transcript))
    monkeypatch.setattr("builtins.input", _input_sequence(["n"]))

    with caplog.at_level(logging.DEBUG, logger="maxse"):
        assert cli_main._capture_voice_prompt([]) is None

    assert secret_transcript not in caplog.text
    assert REDACTED in caplog.text


def test_voice_transcript_yes_never_approves_allow_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = tmp_path / "note.txt"
    provider = MockProvider(
        [
            [
                ToolCallRequest(
                    ToolCall(
                        id="1",
                        name="create_file",
                        arguments={"path": str(target), "content": "hi"},
                    )
                )
            ],
            [TextDelta("finished turn")],
        ]
    )
    prompts_seen: list[str] = []
    answers = iter(["/voice", "", "n"])

    def fake_input(prompt: str = "") -> str:
        prompts_seen.append(prompt)
        try:
            return next(answers)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider)
    monkeypatch.setattr(cli_main, "_record_voice", lambda: b"\x00\x00\x00\x00" * 4)
    monkeypatch.setattr(cli_main, "_make_transcriber", lambda: _FakeTranscriber("yes"))
    monkeypatch.setattr("builtins.input", fake_input)

    assert cli_main.main(["--allow", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Transcript: yes" in out
    assert "Allow? [y/N] " in prompts_seen
    assert "not run: the user did not approve it" in out
    assert not target.exists()

    # Now confirm that a typed "y" at the Allow prompt does approve.
    provider_approve = MockProvider(
        [
            [
                ToolCallRequest(
                    ToolCall(
                        id="2",
                        name="create_file",
                        arguments={"path": str(target), "content": "ok"},
                    )
                )
            ],
            [TextDelta("created")],
        ]
    )
    prompts_seen.clear()
    answers_approve = iter(["/voice", "", "y"])

    def fake_input_approve(prompt: str = "") -> str:
        prompts_seen.append(prompt)
        try:
            return next(answers_approve)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider_approve)
    monkeypatch.setattr(cli_main, "_make_transcriber", lambda: _FakeTranscriber("y"))
    monkeypatch.setattr("builtins.input", fake_input_approve)

    assert cli_main.main(["--allow", str(tmp_path)]) == 0
    assert "Allow? [y/N] " in prompts_seen
    assert target.read_text(encoding="utf-8") == "ok"


def test_voice_cancelled_send_makes_no_model_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[list[object]] = []
    provider = MockProvider([[TextDelta("should not run")]], seen=seen)  # type: ignore[arg-type]
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider)
    monkeypatch.setattr(cli_main, "_record_voice", lambda: b"\x00\x00\x00\x00" * 4)
    monkeypatch.setattr(cli_main, "_make_transcriber", lambda: _FakeTranscriber("delete my files"))
    monkeypatch.setattr("builtins.input", _input_sequence(["/voice", "n"]))

    assert cli_main.main([]) == 0
    out = capsys.readouterr().out
    assert "Transcript: delete my files" in out
    assert "cancelled" in out.lower()
    assert seen == []


def test_voice_confirmed_with_enter_sends_task(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[list[object]] = []
    provider = MockProvider([[TextDelta("heard you")]], seen=seen)  # type: ignore[arg-type]
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider)
    monkeypatch.setattr(cli_main, "_record_voice", lambda: b"\x00\x00\x00\x00" * 4)
    monkeypatch.setattr(cli_main, "_make_transcriber", lambda: _FakeTranscriber("hello by voice"))
    monkeypatch.setattr("builtins.input", _input_sequence(["/voice", ""]))

    assert cli_main.main([]) == 0
    out = capsys.readouterr().out
    assert "Transcript: hello by voice" in out
    assert "heard you" in out
    assert len(seen) == 1


def test_speak_uses_argument_list_without_shell_and_stops_previous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []
    procs: list[_FakeProcess] = []

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProcess:
        proc = _FakeProcess()
        calls.append((argv, kwargs))
        procs.append(proc)
        return proc

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    player = SpeechPlayer(os_name=OSName.MACOS)
    tricky = 'He said "hi"; rm -rf / && $(whoami)'
    player.speak(tricky)
    player.speak("second reply")
    player.stop()

    assert len(calls) == 2
    assert calls[0][0] == ["say", tricky]
    assert calls[0][1]["shell"] is False
    assert calls[1][0] == ["say", "second reply"]
    assert calls[1][1]["shell"] is False
    assert procs[0].terminated is True
    assert procs[1].terminated is True

    # Module-level speak()/stop_speaking() smoke check with mocked Popen.
    speak(tricky, os_name=OSName.MACOS)
    stop_speaking()
    assert calls[2][0] == ["say", tricky]
    assert calls[2][1]["shell"] is False
    assert procs[2].terminated is True


def test_speak_on_non_macos_prints_message_without_running_say() -> None:
    called = False

    def fake_popen(*_a: Any, **_kw: Any) -> _FakeProcess:
        nonlocal called
        called = True
        return _FakeProcess()

    buf = io.StringIO()
    player = SpeechPlayer(os_name=OSName.WINDOWS, popen=fake_popen, stream=buf)
    player.speak("hello")

    assert called is False
    assert SPEAK_UNAVAILABLE_MESSAGE in buf.getvalue()


def test_speak_defaults_to_off_and_toggles_in_chat(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spoken: list[str] = []
    stops = 0

    class _FakeSpeaker(SpeechPlayer):
        def speak(self, text: str, *, os_name: OSName | None = None) -> None:
            del os_name
            spoken.append(text)

        def stop(self) -> None:
            nonlocal stops
            stops += 1

    provider = MockProvider(
        [
            [TextDelta("silent reply")],
            [TextDelta("spoken reply")],
            [TextDelta("quiet again")],
        ]
    )
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider)
    monkeypatch.setattr(cli_main, "current_os", lambda: OSName.MACOS)
    monkeypatch.setattr(cli_main, "_make_speaker", _FakeSpeaker)
    monkeypatch.setattr(
        "builtins.input",
        _input_sequence(["first", "/speak on", "second", "/speak off", "third"]),
    )

    assert cli_main.main([]) == 0
    assert spoken == ["spoken reply"]
    assert stops >= 1

    # On non-macOS, /speak on prints the unavailable message and stays off.
    spoken.clear()
    monkeypatch.setattr(cli_main, "current_os", lambda: OSName.WINDOWS)
    monkeypatch.setattr(
        cli_main, "build_provider", lambda *_a, **_kw: MockProvider([[TextDelta("x")]])
    )
    monkeypatch.setattr("builtins.input", _input_sequence(["/speak on", "hello"]))
    assert cli_main.main([]) == 0
    assert SPEAK_UNAVAILABLE_MESSAGE in capsys.readouterr().out
    assert spoken == []


def test_missing_voice_extra_prints_install_message_and_chat_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name in {"sounddevice", "faster_whisper", "faster_whisper.utils"}:
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    provider = MockProvider([[TextDelta("still working")]])
    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider)
    monkeypatch.setattr("builtins.input", _input_sequence(["/voice", "hello typed"]))

    assert cli_main.main([]) == 0
    out = capsys.readouterr().out
    assert INSTALL_VOICE_MESSAGE in out
    assert "still working" in out

    # Also verify missing faster_whisper surfaces VoiceExtraMissing.
    transcriber = FasterWhisperTranscriber(is_installed=lambda _m, _r: False)
    with pytest.raises(VoiceExtraMissing, match="pip install 'maxse\\[voice\\]'"):
        transcriber.ensure_loaded()


def test_speech_model_not_downloaded_without_consent_and_respects_maxse_home(
    tmp_path: Path,
) -> None:
    maxse_home = tmp_path / "custom_home"
    target_dir = models_dir({"MAXSE_HOME": str(maxse_home)})
    assert target_dir == maxse_home / "models"
    assert not maxse_home.exists()
    assert download_prompt("base") == (
        "The speech model 'base' is not installed. Download it now (about 150 MB)? [y/N] "
    )

    download_calls: list[tuple[str, Path]] = []

    def fake_download(model: str, root: Path) -> str:
        download_calls.append((model, root))
        return str(root / model)

    # User declines -> zero downloads and MAXSE_HOME is never created.
    declined = FasterWhisperTranscriber(
        model="base",
        download_root=target_dir,
        confirm_download=lambda _m: False,
        is_installed=lambda _m, _r: False,
        downloader=fake_download,
        model_loader=lambda _p, _r: _FakeWhisperModel("unused"),
    )
    with pytest.raises(VoiceError, match="was not downloaded"):
        declined.ensure_loaded()
    assert download_calls == []
    assert not maxse_home.exists()
    assert not target_dir.exists()

    # User consents -> downloads once into MAXSE_HOME/models and caches lazily.
    model = _FakeWhisperModel("hello world")
    approved = FasterWhisperTranscriber(
        model="base",
        language="en",
        download_root=target_dir,
        confirm_download=lambda _m: True,
        is_installed=lambda _m, _r: False,
        downloader=fake_download,
        model_loader=lambda _p, _r: model,
    )
    assert approved.transcribe(b"\x00\x00\x00\x00" * 4) == "hello world"
    assert approved.transcribe(b"\x00\x00\x00\x00" * 4) == "hello world"
    assert download_calls == [("base", target_dir)]
    assert target_dir.is_dir()
    assert model.calls[0][1] == "en"


def test_voice_env_helpers_and_help_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert voice_model_name({}) == "base"
    assert voice_model_name({"MAXSE_VOICE_MODEL": "small.en"}) == "small.en"
    assert voice_language({}) is None
    assert voice_language({"MAXSE_VOICE_LANGUAGE": "en"}) == "en"
    assert models_dir({}) == Path.home() / ".local" / "share" / "maxse" / "models"

    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: MockProvider([]))
    monkeypatch.setattr("builtins.input", _input_sequence(["/help"]))
    assert cli_main.main([]) == 0
    out = capsys.readouterr().out
    assert "/voice" in out
    assert "/speak on|off" in out
