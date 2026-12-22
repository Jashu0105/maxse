"""Command-line entry point for Maxse."""

from __future__ import annotations

import argparse
import getpass
import importlib.metadata
import logging
import os
import signal
import sys
import time
import webbrowser
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from maxse import __version__
from maxse.connectors.google import GoogleError, GoogleSession, google_tools
from maxse.connectors.oauth import OAuthError
from maxse.connectors.outlook import OutlookError, OutlookSession, outlook_tools
from maxse.core.agent import TaskResult, run_task
from maxse.core.cancel import Cancelled, CancelToken
from maxse.core.logging_setup import RedactUserContent, UserContent, configure_logging
from maxse.core.settings import SUPPORTED_PROVIDERS, Settings, SettingsError
from maxse.models.base import Message, Provider, ProviderError
from maxse.models.factory import build_provider
from maxse.platform.common.app import AppController, hotkeys_from_env
from maxse.platform.common.detect import OSName, current_os
from maxse.platform.common.system import SystemActionError
from maxse.platform.macos.app import launch_agent_enabled, run_menubar, set_launch_agent
from maxse.platform.windows.app import (
    login_enabled as win_login_enabled,
)
from maxse.platform.windows.app import (
    run_tray,
)
from maxse.platform.windows.app import (
    set_login as win_set_login,
)
from maxse.safety.approval import ConsoleGate
from maxse.safety.policy import Guard
from maxse.tools.browser import BrowserSession, browser_tools
from maxse.tools.desktop import DesktopControl, sync_desktop_tools
from maxse.tools.documents import document_tools
from maxse.tools.files import file_tools
from maxse.tools.registry import ToolRegistry
from maxse.tools.screen import ScreenControl, is_loopback_provider, sync_screen_tools
from maxse.tools.shell import shell_tools
from maxse.tools.system import system_tools
from maxse.tools.web import web_tools
from maxse.ui.console import ConsoleSink
from maxse.ui.web.server import WebApp, WebServer
from maxse.voice import (
    SPEAK_UNAVAILABLE_MESSAGE,
    FasterWhisperTranscriber,
    SpeechPlayer,
    Transcriber,
    VoiceError,
    VoiceExtraMissing,
    is_stop_phrase,
    record_until_enter,
    record_utterance_vad,
)

DRY_RUN_NOTE = "dry run: no actions taken"
CHAT_HELP = (
    "Commands:\n"
    "  /help              show this help\n"
    "  /allow FOLDER      allow an extra folder for this session\n"
    "  /desktop on|off    toggle desktop mouse/keyboard control\n"
    "  /voice             record a voice message (Enter to start/stop)\n"
    "  /voice live        hands-free continuous voice loop (say 'stop listening' or Ctrl+C)\n"
    "  /speak on|off      toggle spoken replies (macOS and Windows; off by default)\n"
    "  /google signin|signout\n"
    "  /outlook signin|signout"
)
_DESKTOP_TRUE: frozenset[str] = frozenset({"1", "true", "yes", "on"})

logger = logging.getLogger(__name__)
logger.addFilter(RedactUserContent())


def _package_version() -> str:
    try:
        return importlib.metadata.version("maxse")
    except importlib.metadata.PackageNotFoundError:
        return __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="maxse",
        description="Maxse: a local-first personal AI assistant.",
    )
    parser.add_argument("--version", action="version", version=f"maxse {_package_version()}")
    parser.add_argument(
        "--allow",
        action="append",
        default=[],
        metavar="PATH",
        help="allow an extra folder for this session (repeatable)",
    )
    _add_shared_flags(parser, suppress_defaults=False)

    subcommands = parser.add_subparsers(dest="command", metavar="COMMAND")

    run_p = subcommands.add_parser("run", help="run one task and exit")
    run_p.add_argument("task", help="the task, in plain language")
    _add_shared_flags(run_p, suppress_defaults=True)

    gui_p = subcommands.add_parser("gui", help="start the local web interface")
    _add_shared_flags(gui_p, suppress_defaults=True)

    menubar_p = subcommands.add_parser("menubar", help="start the macOS menu bar app")
    _add_shared_flags(menubar_p, suppress_defaults=True)

    tray_p = subcommands.add_parser("tray", help="start the Windows system tray app")
    _add_shared_flags(tray_p, suppress_defaults=True)

    login_p = subcommands.add_parser("login", help="manage starting Maxse at login")
    login_p.add_argument("action", choices=["on", "off", "status"])
    _add_shared_flags(login_p, suppress_defaults=True)

    return parser


def _add_shared_flags(parser: argparse.ArgumentParser, *, suppress_defaults: bool) -> None:
    default: Any = argparse.SUPPRESS if suppress_defaults else None
    bool_default: Any = argparse.SUPPRESS if suppress_defaults else False
    parser.add_argument(
        "--verbose",
        action="store_true",
        default=bool_default,
        help="show INFO logs on stderr",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=bool_default,
        help="plan only; run no actions",
    )
    parser.add_argument(
        "--provider",
        choices=sorted(SUPPORTED_PROVIDERS),
        default=default,
        help="override MAXSE_PROVIDER for this run",
    )


def build_tools(
    extra_roots: Sequence[Path],
    desktop: DesktopControl,
    browser: BrowserSession,
    google: GoogleSession,
    outlook: OutlookSession,
    screen: ScreenControl | None = None,
    vision_provider_factory: Callable[[], Provider] | None = None,
) -> tuple[ToolRegistry, Guard]:
    """Build the single session ToolRegistry and Guard."""
    cwd = Path.cwd()
    home = Path.home()
    guard = Guard.for_os(cwd=cwd, home=home, os_name=current_os(), extra=extra_roots)
    registry = ToolRegistry()
    for pack in (
        file_tools(guard),
        document_tools(guard),
        shell_tools(guard),
        system_tools(),
        web_tools(),
        browser_tools(browser),
        google_tools(google),
        outlook_tools(outlook),
    ):
        for tool in pack:
            registry.register(tool)
    sync_desktop_tools(registry, desktop)
    if screen is not None and vision_provider_factory is not None:
        sync_screen_tools(registry, screen, vision_provider_factory)
    return registry, guard


def _make_vision_provider_factory(settings: Settings) -> Callable[[], Provider]:
    vision_settings = (
        replace(settings, model=settings.vision_model) if settings.vision_model else settings
    )

    def _factory() -> Provider:
        return build_provider(
            vision_settings,
            confirm_pull=_confirm_pull,
            ask_secret=_ask_secret,
        )

    return _factory


def _confirm_pull(model: str) -> bool:
    try:
        reply = input(f"The model '{model}' is not installed. Download it now? [y/N] ")
    except EOFError:
        return False
    return reply.strip().lower() in {"y", "yes"}


def _ask_secret(prompt: str) -> str:
    return getpass.getpass(prompt)


def _desktop_from_env() -> DesktopControl:
    raw = os.environ.get("MAXSE_DESKTOP_CONTROL", "").strip().lower()
    return DesktopControl(enabled=raw in _DESKTOP_TRUE)


def _run_with_sigint_cancel(fn: Callable[[CancelToken], Any]) -> Any:
    cancel = CancelToken()
    prev_handler = signal.getsignal(signal.SIGINT)

    def _on_sigint(_signum: int, _frame: Any) -> None:
        cancel.cancel()

    installed = False
    try:
        signal.signal(signal.SIGINT, _on_sigint)
        installed = True
    except ValueError:
        # Not on the main thread (e.g. certain test harnesses).
        installed = False

    try:
        return fn(cancel)
    finally:
        if installed:
            signal.signal(signal.SIGINT, prev_handler)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(verbose=bool(getattr(args, "verbose", False)))
    dry_run = bool(getattr(args, "dry_run", False))
    provider_override = getattr(args, "provider", None)

    if args.command == "login":
        return _handle_login(args.action)

    try:
        settings = Settings.from_env(provider_override=provider_override)
    except SettingsError as exc:
        print(f"maxse: configuration error: {exc}", file=sys.stderr)
        return 2

    logger.info(
        "settings: provider=%s model=%s step_limit=%d",
        settings.provider,
        settings.model,
        settings.step_limit,
    )
    if current_os() is OSName.OTHER:
        logger.warning("Maxse is built for macOS and Windows. This system is not supported yet.")

    if args.command == "run" and not args.task.strip():
        print("maxse: the task must not be empty", file=sys.stderr)
        return 2

    extra_roots = [Path(p) for p in args.allow]
    desktop = _desktop_from_env()
    browser = BrowserSession()
    google = GoogleSession.from_env()
    outlook = OutlookSession.from_env()
    screen = ScreenControl(allowed=is_loopback_provider(settings))
    vision_provider_factory = _make_vision_provider_factory(settings)
    registry, guard = build_tools(
        extra_roots,
        desktop,
        browser,
        google,
        outlook,
        screen=screen,
        vision_provider_factory=vision_provider_factory,
    )

    if args.command == "menubar":
        return _run_menubar(
            settings,
            desktop,
            browser,
            google,
            outlook,
            registry,
            dry_run=dry_run,
            screen_vision_allowed=screen.allowed,
        )
    if args.command == "tray":
        return _run_tray(
            settings,
            desktop,
            browser,
            google,
            outlook,
            registry,
            dry_run=dry_run,
            screen_vision_allowed=screen.allowed,
        )

    try:
        provider = build_provider(
            settings,
            confirm_pull=_confirm_pull,
            ask_secret=_ask_secret,
        )
    except ProviderError as exc:
        print(f"maxse: {exc}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130

    try:
        if args.command == "run":
            return _run_single_task(
                args.task,
                settings=settings,
                provider=provider,
                registry=registry,
                browser=browser,
                dry_run=dry_run,
            )
        if args.command == "gui":
            return _run_gui(
                settings=settings,
                provider=provider,
                registry=registry,
                desktop=desktop,
                browser=browser,
                google=google,
                outlook=outlook,
                screen_vision_allowed=screen.allowed,
                dry_run=dry_run,
            )
        return _chat(
            settings=settings,
            provider=provider,
            registry=registry,
            guard=guard,
            desktop=desktop,
            browser=browser,
            google=google,
            outlook=outlook,
            dry_run=dry_run,
        )
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


def _run_single_task(
    task: str,
    *,
    settings: Settings,
    provider: Provider,
    registry: ToolRegistry,
    browser: BrowserSession,
    dry_run: bool,
) -> int:
    logger.info("task received: %s", UserContent(task))
    if dry_run:
        print(DRY_RUN_NOTE)

    history: list[Message] = []
    sink = ConsoleSink()
    gate = ConsoleGate()
    cancel = CancelToken()
    try:
        result: TaskResult = run_task(
            task,
            history=history,
            provider=provider,
            registry=registry,
            gate=gate,
            sink=sink,
            cancel=cancel,
            step_limit=settings.step_limit,
            dry_run=dry_run,
        )
        sink.finish()
        if result.stopped == "cancelled":
            return 130
        if result.stopped == "step_limit":
            print("[stopped: reached step limit]")
        return 0
    except ProviderError as exc:
        print(f"maxse: {exc}", file=sys.stderr)
        return 3
    finally:
        browser.close()


def _record_voice() -> bytes:
    return record_until_enter()


def _record_voice_vad(cancel: CancelToken) -> bytes:
    return record_utterance_vad(cancel=cancel)


def _make_transcriber() -> Transcriber:
    return FasterWhisperTranscriber()


def _make_speaker() -> SpeechPlayer:
    return SpeechPlayer()


def _capture_voice_prompt(transcriber_holder: list[Transcriber]) -> str | None:
    audio = b""
    try:
        audio = _record_voice()
        if not transcriber_holder:
            transcriber_holder.append(_make_transcriber())
        transcript = transcriber_holder[0].transcribe(audio)
    except VoiceExtraMissing as exc:
        print(str(exc))
        return None
    except VoiceError as exc:
        print(f"maxse: {exc}")
        return None
    except KeyboardInterrupt:
        print("\nVoice recording cancelled.")
        return None
    finally:
        del audio

    if not transcript.strip():
        print("No speech detected.")
        return None

    logger.info("voice transcript received: %s", UserContent(transcript))
    print(f"Transcript: {transcript}")
    try:
        confirm = input("Send? [Y/n] ")
    except (EOFError, KeyboardInterrupt):
        print("\nVoice message cancelled.")
        return None
    if confirm.strip().lower() not in {"", "y", "yes"}:
        print("Voice message cancelled.")
        return None
    return transcript


def _execute_chat_task(
    text: str,
    *,
    settings: Settings,
    provider: Provider,
    registry: ToolRegistry,
    gate: ConsoleGate,
    browser: BrowserSession,
    speaker: SpeechPlayer,
    speak_enabled: bool,
    history: list[Message],
    dry_run: bool,
) -> bool:
    """Run one task turn. Returns True if the task was cancelled."""
    logger.info("chat message received: %s", UserContent(text))
    sink = ConsoleSink()
    snapshot = len(history)

    def _exec_task(
        cancel: CancelToken,
        *,
        msg: str = text,
        task_sink: ConsoleSink = sink,
    ) -> TaskResult:
        return run_task(
            msg,
            history=history,
            provider=provider,
            registry=registry,
            gate=gate,
            sink=task_sink,
            cancel=cancel,
            step_limit=settings.step_limit,
            dry_run=dry_run,
        )

    try:
        result: TaskResult = _run_with_sigint_cancel(_exec_task)
        sink.finish()
        if result.stopped == "cancelled":
            speaker.stop()
            print("Task cancelled.")
            return True
        if result.stopped == "step_limit":
            print("[stopped: reached step limit]")
        if speak_enabled and result.text.strip():
            try:
                speaker.speak(result.text)
            except VoiceError as exc:
                print(f"maxse: {exc}", file=sys.stderr)
        return False
    except KeyboardInterrupt:
        speaker.stop()
        del history[snapshot:]
        print("\nTask cancelled.")
        return True
    except ProviderError as exc:
        del history[snapshot:]
        print(f"maxse: {exc}", file=sys.stderr)
        return False
    finally:
        browser.close()


def _run_voice_live(
    *,
    settings: Settings,
    provider: Provider,
    registry: ToolRegistry,
    gate: ConsoleGate,
    browser: BrowserSession,
    speaker: SpeechPlayer,
    transcriber_holder: list[Transcriber],
    history: list[Message],
    dry_run: bool,
) -> None:
    """Hands-free VAD voice loop with typed-only approvals (Decision V3)."""
    can_speak = speaker.supported(os_name=current_os())
    if not can_speak:
        print(SPEAK_UNAVAILABLE_MESSAGE)
    print("Live voice mode active. Say 'stop listening' or press Ctrl+C to exit.")

    try:
        while True:
            speaker.wait()
            audio = b""
            was_cancelled = False
            try:

                def _capture(cancel: CancelToken) -> bytes:
                    nonlocal was_cancelled
                    data = _record_voice_vad(cancel)
                    was_cancelled = cancel.cancelled
                    return data

                audio = _run_with_sigint_cancel(_capture)
                if was_cancelled:
                    print("Live voice mode stopped.")
                    return
                if not audio:
                    continue
                if not transcriber_holder:
                    transcriber_holder.append(_make_transcriber())
                transcript = transcriber_holder[0].transcribe(audio)
            except VoiceExtraMissing as exc:
                print(str(exc))
                return
            except VoiceError as exc:
                print(f"maxse: {exc}")
                return
            except KeyboardInterrupt:
                print("\nLive voice mode stopped.")
                return
            finally:
                del audio

            cleaned = transcript.strip()
            if not cleaned:
                continue

            logger.info("voice transcript received: %s", UserContent(cleaned))
            print(f"You (voice): {cleaned}")

            if is_stop_phrase(cleaned):
                speaker.stop()
                print("Live voice mode stopped.")
                return

            cancelled = _execute_chat_task(
                cleaned,
                settings=settings,
                provider=provider,
                registry=registry,
                gate=gate,
                browser=browser,
                speaker=speaker,
                speak_enabled=can_speak,
                history=history,
                dry_run=dry_run,
            )
            if cancelled:
                print("Live voice mode stopped.")
                return
    except KeyboardInterrupt:
        speaker.stop()
        print("\nLive voice mode stopped.")
    finally:
        speaker.stop()


def _chat(
    *,
    settings: Settings,
    provider: Provider,
    registry: ToolRegistry,
    guard: Guard,
    desktop: DesktopControl,
    browser: BrowserSession,
    google: GoogleSession,
    outlook: OutlookSession,
    dry_run: bool,
) -> int:
    print(
        "Maxse chat. Type a message and press Enter. Type /help for commands. Press Ctrl+D to quit."
    )
    if dry_run:
        print(DRY_RUN_NOTE)

    history: list[Message] = []
    gate = ConsoleGate(ask=lambda prompt: input(prompt))
    speaker = _make_speaker()
    speak_enabled = False
    transcriber_holder: list[Transcriber] = []

    try:
        while True:
            try:
                line = input("maxse> ")
            except EOFError:
                print()
                return 0

            # Stop any active spoken reply as soon as the user sends a new line.
            speaker.stop()

            text = line.strip()
            if not text:
                continue

            if text == "/voice live":
                _run_voice_live(
                    settings=settings,
                    provider=provider,
                    registry=registry,
                    gate=gate,
                    browser=browser,
                    speaker=speaker,
                    transcriber_holder=transcriber_holder,
                    history=history,
                    dry_run=dry_run,
                )
                continue

            if text.startswith("/"):
                voice_prompt, speak_enabled = _handle_chat_command(
                    text,
                    registry=registry,
                    guard=guard,
                    desktop=desktop,
                    google=google,
                    outlook=outlook,
                    speaker=speaker,
                    speak_enabled=speak_enabled,
                    transcriber_holder=transcriber_holder,
                )
                if voice_prompt is None:
                    continue
                text = voice_prompt

            _execute_chat_task(
                text,
                settings=settings,
                provider=provider,
                registry=registry,
                gate=gate,
                browser=browser,
                speaker=speaker,
                speak_enabled=speak_enabled,
                history=history,
                dry_run=dry_run,
            )
    finally:
        speaker.stop()


def _handle_chat_command(
    command: str,
    *,
    registry: ToolRegistry,
    guard: Guard,
    desktop: DesktopControl,
    google: GoogleSession,
    outlook: OutlookSession,
    speaker: SpeechPlayer,
    speak_enabled: bool,
    transcriber_holder: list[Transcriber],
) -> tuple[str | None, bool]:
    if command == "/help":
        print(CHAT_HELP)
        return None, speak_enabled

    if command == "/voice":
        return _capture_voice_prompt(transcriber_holder), speak_enabled

    if command == "/speak on":
        if not speaker.supported(os_name=current_os()):
            print(SPEAK_UNAVAILABLE_MESSAGE)
            return None, False
        print("Spoken replies are on for this session.")
        return None, True

    if command == "/speak off":
        speaker.stop()
        print("Spoken replies are off.")
        return None, False

    if command.startswith("/allow "):
        folder = command[len("/allow ") :].strip()
        if not folder:
            print("Usage: /allow FOLDER")
            return None, speak_enabled
        added = guard.allow(folder)
        print(f"Allowed for this session: {added}")
        return None, speak_enabled

    if command == "/desktop on":
        desktop.enabled = True
        sync_desktop_tools(registry, desktop)
        print("Desktop control is on for this session.")
        return None, speak_enabled

    if command == "/desktop off":
        desktop.enabled = False
        sync_desktop_tools(registry, desktop)
        print("Desktop control is off.")
        return None, speak_enabled

    if command == "/google signin":
        _sign_in_connector("Google", google.sign_in)
        return None, speak_enabled

    if command == "/google signout":
        google.sign_out()
        print("Signed out of Google.")
        return None, speak_enabled

    if command == "/outlook signin":
        _sign_in_connector("Outlook", outlook.sign_in)
        return None, speak_enabled

    if command == "/outlook signout":
        outlook.sign_out()
        print("Signed out of Outlook.")
        return None, speak_enabled

    print(f"Unknown command: {command}")
    return None, speak_enabled


def _sign_in_connector(
    label: str,
    sign_in_fn: Callable[[Callable[[str], Any], CancelToken | None], None],
) -> None:
    def _do(cancel: CancelToken) -> None:
        sign_in_fn(webbrowser.open, cancel)

    try:
        _run_with_sigint_cancel(_do)
        print(f"Signed in to {label}.")
    except (Cancelled, KeyboardInterrupt):
        print(f"{label} sign-in cancelled.")
    except (GoogleError, OutlookError, OAuthError) as exc:
        print(f"maxse: {exc}", file=sys.stderr)


def _run_gui(
    *,
    settings: Settings,
    provider: Provider,
    registry: ToolRegistry,
    desktop: DesktopControl,
    browser: BrowserSession,
    google: GoogleSession,
    outlook: OutlookSession,
    screen_vision_allowed: bool = False,
    dry_run: bool,
) -> int:
    app = WebApp(
        settings=settings,
        provider=provider,
        registry=registry,
        desktop=desktop,
        google=google,
        outlook=outlook,
        speaker=_make_speaker(),
        screen_vision_allowed=screen_vision_allowed,
        browser=browser,
        dry_run=dry_run,
    )
    server = WebServer(app)
    url = server.start()
    print(f"Maxse web interface: {url}", flush=True)
    webbrowser.open(url)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130
    finally:
        app.stop()
        server.close()


def _handle_login(action: str) -> int:
    os_name = current_os()
    if os_name is OSName.MACOS:
        if action == "on":
            path = set_launch_agent(True)
            print(f"Start at login enabled ({path}).")
        elif action == "off":
            set_launch_agent(False)
            print("Start at login disabled.")
        else:
            print("on" if launch_agent_enabled() else "off")
        return 0

    if os_name is OSName.WINDOWS:
        if action == "on":
            win_set_login(True)
            print("Start at login enabled.")
        elif action == "off":
            win_set_login(False)
            print("Start at login disabled.")
        else:
            print("on" if win_login_enabled() else "off")
        return 0

    print("starting at login is only available on macOS and Windows", file=sys.stderr)
    return 2


def _make_app_controller(
    settings: Settings,
    desktop: DesktopControl,
    browser: BrowserSession,
    google: GoogleSession,
    outlook: OutlookSession,
    registry: ToolRegistry,
    *,
    dry_run: bool,
    is_macos: bool,
    screen_vision_allowed: bool = False,
) -> tuple[AppController, Callable[[], None]]:
    server_holder: list[WebServer] = []
    app_holder: list[WebApp] = []

    def _ensure_server() -> WebServer:
        if server_holder:
            return server_holder[0]
        provider = build_provider(settings, confirm_pull=_confirm_pull, ask_secret=_ask_secret)
        web_app = WebApp(
            settings=settings,
            provider=provider,
            registry=registry,
            desktop=desktop,
            google=google,
            outlook=outlook,
            speaker=_make_speaker(),
            screen_vision_allowed=screen_vision_allowed,
            browser=browser,
            dry_run=dry_run,
        )
        srv = WebServer(web_app)
        srv.start()
        app_holder.append(web_app)
        server_holder.append(srv)
        return srv

    def _on_open() -> None:
        srv = _ensure_server()
        webbrowser.open(srv.url)

    def _on_stop() -> None:
        if app_holder:
            app_holder[0].stop()

    def _cleanup() -> None:
        if app_holder:
            app_holder[0].stop()
        if server_holder:
            server_holder[0].close()

    def _set_login(enabled: bool) -> None:
        if is_macos:
            set_launch_agent(enabled)
        else:
            win_set_login(enabled)

    controller = AppController(
        on_open=_on_open,
        on_stop=_on_stop,
        login_status=launch_agent_enabled if is_macos else win_login_enabled,
        set_login=_set_login,
        on_quit=_cleanup,
    )
    return controller, _cleanup


def _run_menubar(
    settings: Settings,
    desktop: DesktopControl,
    browser: BrowserSession,
    google: GoogleSession,
    outlook: OutlookSession,
    registry: ToolRegistry,
    *,
    dry_run: bool,
    screen_vision_allowed: bool = False,
) -> int:
    if current_os() is not OSName.MACOS:
        print("the menu bar app is for macOS", file=sys.stderr)
        return 1
    controller, cleanup = _make_app_controller(
        settings,
        desktop,
        browser,
        google,
        outlook,
        registry,
        dry_run=dry_run,
        is_macos=True,
        screen_vision_allowed=screen_vision_allowed,
    )
    try:
        return run_menubar(controller)
    except SystemActionError as exc:
        print(f"maxse: {exc}", file=sys.stderr)
        return 1
    finally:
        cleanup()


def _run_tray(
    settings: Settings,
    desktop: DesktopControl,
    browser: BrowserSession,
    google: GoogleSession,
    outlook: OutlookSession,
    registry: ToolRegistry,
    *,
    dry_run: bool,
    screen_vision_allowed: bool = False,
) -> int:
    if current_os() is not OSName.WINDOWS:
        print("the tray app is for Windows", file=sys.stderr)
        return 1
    try:
        hotkeys = hotkeys_from_env()
    except ValueError as exc:
        print(f"maxse: {exc}", file=sys.stderr)
        return 1
    controller, cleanup = _make_app_controller(
        settings,
        desktop,
        browser,
        google,
        outlook,
        registry,
        dry_run=dry_run,
        is_macos=False,
        screen_vision_allowed=screen_vision_allowed,
    )
    try:
        return run_tray(controller, hotkeys=hotkeys)
    except SystemActionError as exc:
        print(f"maxse: {exc}", file=sys.stderr)
        return 1
    finally:
        cleanup()
