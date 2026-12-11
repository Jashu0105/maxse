"""Path and command guardrails."""

from __future__ import annotations

import re
import shlex
from collections.abc import Sequence
from pathlib import Path

from maxse.platform.common.detect import OSName

MACOS_DENIED: tuple[str, ...] = (
    "/System",
    "/Library",
    "/usr",
    "/bin",
    "/sbin",
    "/private/etc",
)

WINDOWS_DENIED: tuple[str, ...] = (
    "C:\\Windows",
    "C:\\Program Files",
    "C:\\Program Files (x86)",
    "C:\\ProgramData",
)

_BLOCKED_RM_TARGETS: frozenset[str] = frozenset(
    {
        "/",
        "/*",
        "~",
        "~/",
        "~/*",
        "$HOME",
        "$HOME/",
        "$HOME/*",
        "${HOME}",
        "${HOME}/",
        "${HOME}/*",
        "*",
        ".",
        "./",
        "./*",
    }
)

_DANGEROUS_COMMAND_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\bdd\b[^\n;|&]*\bof\s*=\s*/dev/", re.IGNORECASE),
        "writing directly to a device with dd is blocked",
    ),
    (
        re.compile(r"\bdiskutil\s+(?:erase\w*|partitiondisk)\b", re.IGNORECASE),
        "erasing or partitioning disks with diskutil is blocked",
    ),
    (
        re.compile(r"\bdiskpart\b", re.IGNORECASE),
        "diskpart is blocked",
    ),
    (
        re.compile(r"\bmkfs(?:\.\w+)?\b", re.IGNORECASE),
        "formatting a filesystem with mkfs is blocked",
    ),
    (
        re.compile(
            r"(?:^|(?:&&|\|\||[;|&(\n])\s*(?:cmd(?:\.exe)?\s+/c\s+)?)format(?:\.com)?\s+[a-z]:",
            re.IGNORECASE,
        ),
        "formatting a drive with format is blocked",
    ),
    (
        re.compile(
            r"\breg(?:\.exe)?\s+(?:add|delete|import)\b[^\n;|&]*\b(?:hklm|hkey_local_machine)\b",
            re.IGNORECASE,
        ),
        "modifying HKLM in the Windows registry is blocked",
    ),
    (
        re.compile(r"\bset-mppreference\b", re.IGNORECASE),
        "changing Windows Defender preferences is blocked",
    ),
    (
        re.compile(r"\bcsrutil\s+(?:disable|enable|clear)\b", re.IGNORECASE),
        "changing System Integrity Protection is blocked",
    ),
    (
        re.compile(r"\bspctl\b[^\n;|&]*(?:--master-disable|--global-disable)\b", re.IGNORECASE),
        "disabling macOS Gatekeeper is blocked",
    ),
    (
        re.compile(
            r"\bsocketfilterfw\b[^\n;|&]*--(?:set\w*|add|remove|blockapp|unblockapp)\b",
            re.IGNORECASE,
        ),
        "changing the macOS application firewall is blocked",
    ),
    (
        re.compile(
            r"\bnetsh\s+advfirewall\s+set\b[^\n;|&]*\bstate\s+off\b",
            re.IGNORECASE,
        ),
        "turning off the Windows firewall is blocked",
    ),
)

_SEPARATORS: frozenset[str] = frozenset({";", "&&", "||", "|", "&"})


class ToolDenied(Exception):
    """A safety guardrail refused the action. The message is safe to show."""


def _normalize_prefix(value: Path | str) -> str:
    text = str(value).replace("\\", "/").lower()
    if len(text) > 1 and text.endswith("/") and not (len(text) == 3 and text[1] == ":"):
        text = text.rstrip("/")
    return text


def under(path: Path | str, root: Path | str) -> bool:
    """Case-insensitive and separator-insensitive prefix test."""
    norm_path = _normalize_prefix(path)
    norm_root = _normalize_prefix(root)
    if norm_root == "/":
        return norm_path.startswith("/")
    if norm_root.endswith("/"):
        return norm_path.startswith(norm_root)
    return norm_path == norm_root or norm_path.startswith(f"{norm_root}/")


def path_problem(
    resolved: Path,
    *,
    write: bool,
    allowed: Sequence[Path],
    denied: Sequence[Path],
) -> str | None:
    """Return a refusal reason if resolved is disallowed, else None."""
    if write and any(under(resolved, root) for root in denied):
        return "changing things in system folders is never allowed"
    if not any(under(resolved, root) for root in allowed):
        return "that location is outside the folders Maxse may use"
    return None


class Guard:
    """Enforces allowed and denied filesystem locations for a session."""

    def __init__(
        self,
        cwd: Path,
        allowed: Sequence[Path],
        denied: Sequence[Path],
    ) -> None:
        self.cwd = cwd.resolve()
        self._allowed: list[Path] = list(allowed)
        self._denied: list[Path] = list(denied)

    @property
    def allowed(self) -> tuple[Path, ...]:
        return tuple(self._allowed)

    @property
    def denied(self) -> tuple[Path, ...]:
        return tuple(self._denied)

    @classmethod
    def for_os(
        cls,
        cwd: Path,
        home: Path,
        os_name: OSName,
        extra: Sequence[Path] = (),
    ) -> Guard:
        base_allowed = [
            home,
            home / "Desktop",
            home / "Documents",
            home / "Downloads",
            *extra,
        ]
        resolved_allowed: list[Path] = []
        for folder in base_allowed:
            resolved = folder.expanduser().resolve()
            if resolved not in resolved_allowed:
                resolved_allowed.append(resolved)

        if os_name is OSName.WINDOWS:
            denied = [Path(item) for item in WINDOWS_DENIED]
        else:
            denied = [Path(item) for item in MACOS_DENIED]

        return cls(cwd=cwd, allowed=resolved_allowed, denied=denied)

    def resolve(self, raw: str | Path) -> Path:
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = self.cwd / path
        return path.resolve()

    def is_link(self, raw: str | Path) -> bool:
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = self.cwd / path
        return path.is_symlink()

    def check(self, raw: str | Path, *, write: bool = False) -> Path:
        resolved = self.resolve(raw)
        problem = path_problem(
            resolved,
            write=write,
            allowed=self._allowed,
            denied=self._denied,
        )
        if problem is not None:
            raise ToolDenied(problem)
        return resolved

    def allow(self, raw: str | Path) -> Path:
        resolved = self.resolve(raw)
        if resolved not in self._allowed:
            self._allowed.append(resolved)
        return resolved


def _split_shell_segments(command: str) -> list[list[str]]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()

    segments: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if token in _SEPARATORS:
            if current:
                segments.append(current)
                current = []
        else:
            current.append(token)
    if current:
        segments.append(current)
    return segments


def _is_recursive_rm_flag(token: str) -> bool:
    if token == "--recursive":
        return True
    if token.startswith("-") and not token.startswith("--") and len(token) > 1:
        flags = token[1:]
        return "r" in flags or "R" in flags
    return False


def _rm_problem(command: str) -> str | None:
    for segment in _split_shell_segments(command):
        idx = 0
        while idx < len(segment) and "=" in segment[idx] and not segment[idx].startswith("-"):
            idx += 1
        while idx < len(segment) and segment[idx] in {"sudo", "command", "env"}:
            idx += 1
        if idx >= len(segment):
            continue
        cmd_name = Path(segment[idx]).name.lower()
        if cmd_name != "rm":
            continue

        recursive = False
        targets: list[str] = []
        after_double_dash = False
        for arg in segment[idx + 1 :]:
            if after_double_dash:
                targets.append(arg)
            elif arg == "--":
                after_double_dash = True
            elif arg.startswith("-") and len(arg) > 1:
                if _is_recursive_rm_flag(arg):
                    recursive = True
            else:
                targets.append(arg)

        if recursive:
            for target in targets:
                if target in _BLOCKED_RM_TARGETS:
                    return "recursive rm on a root, home, or wildcard target is blocked"
    return None


def command_problem(command: str) -> str | None:
    """Return a block reason if a shell command matches a dangerous pattern, else None."""
    for pattern, reason in _DANGEROUS_COMMAND_PATTERNS:
        if pattern.search(command):
            return reason
    return _rm_problem(command)
