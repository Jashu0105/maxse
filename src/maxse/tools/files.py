"""Sandboxed filesystem tools routed through Guard and the OS Trasher."""

from __future__ import annotations

import fnmatch
import os
import shutil
import zipfile
from pathlib import Path
from typing import Any

from maxse.core.cancel import CancelToken
from maxse.platform.common.trash import Trasher, TrashError, default_trasher
from maxse.safety.policy import Guard, ToolDenied, under
from maxse.tools.registry import Tool

MAX_ENTRIES = 200
MAX_READ_BYTES = 200_000
MAX_SEARCH_FILE_BYTES = 1_000_000
BINARY_PROBE_BYTES = 4096


def _safe_walk(root: Path, guard: Guard) -> list[Path]:
    results: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            candidate = current_dir / dname
            if candidate.is_symlink():
                continue
            try:
                guard.check(candidate, write=False)
            except ToolDenied:
                continue
            kept_dirs.append(dname)
            results.append(candidate)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            candidate = current_dir / fname
            if candidate.is_symlink():
                continue
            try:
                guard.check(candidate, write=False)
            except ToolDenied:
                continue
            results.append(candidate)
    return results


def file_tools(guard: Guard, trasher: Trasher | None = None) -> list[Tool]:
    """Create the filesystem tools bound to guard and trasher."""
    active_trasher = default_trasher() if trasher is None else trasher

    def list_folder(args: dict[str, Any], _cancel: CancelToken) -> str:
        folder = guard.check(str(args["path"]), write=False)
        if not folder.exists():
            return "error: that folder does not exist"
        if not folder.is_dir():
            return "error: that path is not a folder"
        entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
        lines: list[str] = []
        for entry in entries[:MAX_ENTRIES]:
            suffix = "/" if entry.is_dir() else ""
            lines.append(f"{entry.name}{suffix}")
        if not lines:
            return "(empty folder)"
        if len(entries) > MAX_ENTRIES:
            lines.append(f"... ({len(entries) - MAX_ENTRIES} more items)")
        return "\n".join(lines)

    def search_names(args: dict[str, Any], cancel: CancelToken) -> str:
        folder = guard.check(str(args["path"]), write=False)
        pattern = str(args["pattern"])
        if not folder.is_dir():
            return "error: that path is not a folder"
        matches: list[str] = []
        for item in _safe_walk(folder, guard):
            cancel.check()
            if fnmatch.fnmatch(item.name, pattern):
                rel = item.relative_to(folder)
                matches.append(str(rel))
                if len(matches) >= MAX_ENTRIES:
                    break
        return "\n".join(matches) if matches else "no matches"

    def search_text(args: dict[str, Any], cancel: CancelToken) -> str:
        folder = guard.check(str(args["path"]), write=False)
        query = str(args["query"]).lower()
        if not folder.is_dir():
            return "error: that path is not a folder"
        if not query:
            return "error: query must not be empty"
        matches: list[str] = []
        for item in _safe_walk(folder, guard):
            cancel.check()
            if not item.is_file():
                continue
            try:
                if item.stat().st_size > MAX_SEARCH_FILE_BYTES:
                    continue
                with item.open("rb") as handle:
                    head = handle.read(BINARY_PROBE_BYTES)
                    if b"\x00" in head:
                        continue
                    rest = handle.read()
                text = (head + rest).decode("utf-8", errors="replace")
            except OSError:
                continue
            rel = item.relative_to(folder)
            for lineno, line in enumerate(text.splitlines(), start=1):
                if query in line.lower():
                    matches.append(f"{rel}:{lineno}: {line}")
                    if len(matches) >= MAX_ENTRIES:
                        return "\n".join(matches)
        return "\n".join(matches) if matches else "no matches"

    def read_file(args: dict[str, Any], _cancel: CancelToken) -> str:
        target = guard.check(str(args["path"]), write=False)
        if not target.exists():
            return "error: that file does not exist"
        if not target.is_file():
            return "error: that path is not a file"
        with target.open("rb") as handle:
            raw = handle.read(MAX_READ_BYTES + 1)
        truncated = len(raw) > MAX_READ_BYTES
        text = raw[:MAX_READ_BYTES].decode("utf-8", errors="replace")
        if truncated:
            return f"{text}\n[file truncated]"
        return text

    def create_file(args: dict[str, Any], _cancel: CancelToken) -> str:
        raw_path = str(args["path"])
        target = guard.check(raw_path, write=True)
        if target.exists() or guard.is_link(raw_path):
            return "error: that file already exists"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(args["content"]), encoding="utf-8")
        return f"created {target}"

    def move_item(args: dict[str, Any], _cancel: CancelToken) -> str:
        src = guard.check(str(args["source"]), write=True)
        dst = guard.check(str(args["destination"]), write=True)
        if not src.exists():
            return "error: source does not exist"
        if dst.exists():
            return "error: destination already exists"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return f"moved to {dst}"

    def copy_item(args: dict[str, Any], _cancel: CancelToken) -> str:
        src = guard.check(str(args["source"]), write=False)
        dst = guard.check(str(args["destination"]), write=True)
        if not src.exists():
            return "error: source does not exist"
        if dst.exists():
            return "error: destination already exists"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
        return f"copied to {dst}"

    def rename_item(args: dict[str, Any], _cancel: CancelToken) -> str:
        src = guard.check(str(args["path"]), write=True)
        new_name = str(args["new_name"]).strip()
        if not new_name or "/" in new_name or "\\" in new_name or new_name in {".", ".."}:
            return "error: new_name must be a plain file or folder name"
        if not src.exists():
            return "error: that item does not exist"
        dst = guard.check(src.parent / new_name, write=True)
        if dst.exists():
            return "error: an item with that name already exists"
        src.rename(dst)
        return f"renamed to {dst}"

    def zip_folder(args: dict[str, Any], cancel: CancelToken) -> str:
        folder = guard.check(str(args["folder"]), write=False)
        archive = guard.check(str(args["archive"]), write=True)
        if not folder.is_dir():
            return "error: folder does not exist"
        if archive == folder or under(archive, folder):
            return "error: archive must be outside the folder being zipped"
        if archive.exists():
            return "error: archive already exists"
        archive.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in _safe_walk(folder, guard):
                cancel.check()
                if item.is_file():
                    zf.write(item, arcname=str(item.relative_to(folder)))
                    count += 1
        return f"created {archive} ({count} files)"

    def unzip_archive(args: dict[str, Any], cancel: CancelToken) -> str:
        archive = guard.check(str(args["archive"]), write=False)
        dest = guard.check(str(args["destination"]), write=True)
        if not archive.is_file():
            return "error: archive does not exist"

        zip_err = "error: the archive has a path outside its folder, so nothing was extracted"
        with zipfile.ZipFile(archive, "r") as zf:
            members = zf.infolist()
            for info in members:
                member_path = Path(info.filename)
                if member_path.is_absolute():
                    return zip_err
                resolved_target = (dest / member_path).resolve()
                if resolved_target != dest and not under(resolved_target, dest):
                    return zip_err

            dest.mkdir(parents=True, exist_ok=True)
            for info in members:
                cancel.check()
                target = (dest / info.filename).resolve()
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src_stream, target.open("wb") as dst_stream:
                        shutil.copyfileobj(src_stream, dst_stream)
        return f"extracted {len(members)} entries to {dest}"

    def delete_item(args: dict[str, Any], _cancel: CancelToken) -> str:
        raw_path = str(args["path"])
        # Validate the link path itself (without resolving through it) against denied/allowed roots.
        raw_obj = Path(raw_path).expanduser()
        if not raw_obj.is_absolute():
            raw_obj = guard.cwd / raw_obj
        if guard.is_link(raw_path):
            guard.check(raw_obj.parent, write=True)
            return "error: refusing to move a link. Move the item it points to instead."

        target = guard.check(raw_path, write=True)
        if not target.exists():
            return "error: that item does not exist"
        try:
            active_trasher.trash(target)
        except TrashError as exc:
            return f"error: {exc}"
        return f"moved to trash: {target}"

    return [
        Tool(
            name="list_folder",
            description="List files and subfolders in a folder (up to 200 entries).",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
            risk="read",
            handler=list_folder,
        ),
        Tool(
            name="search_names",
            description="Search for files and folders matching a filename pattern.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "pattern": {"type": "string"},
                },
                "required": ["path", "pattern"],
                "additionalProperties": False,
            },
            risk="read",
            handler=search_names,
        ),
        Tool(
            name="search_text",
            description="Search text inside non-binary files in a folder.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "query": {"type": "string"},
                },
                "required": ["path", "query"],
                "additionalProperties": False,
            },
            risk="read",
            handler=search_text,
        ),
        Tool(
            name="read_file",
            description="Read a text file (up to 200,000 bytes).",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
            risk="read",
            handler=read_file,
        ),
        Tool(
            name="create_file",
            description="Create a new file without overwriting an existing one.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
                "additionalProperties": False,
            },
            risk="write",
            handler=create_file,
        ),
        Tool(
            name="move_item",
            description="Move a file or folder to a new location.",
            parameters={
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "destination": {"type": "string"},
                },
                "required": ["source", "destination"],
                "additionalProperties": False,
            },
            risk="write",
            handler=move_item,
        ),
        Tool(
            name="copy_item",
            description="Copy a file or folder to a new location.",
            parameters={
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "destination": {"type": "string"},
                },
                "required": ["source", "destination"],
                "additionalProperties": False,
            },
            risk="write",
            handler=copy_item,
        ),
        Tool(
            name="rename_item",
            description="Rename a file or folder in place.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "new_name": {"type": "string"},
                },
                "required": ["path", "new_name"],
                "additionalProperties": False,
            },
            risk="write",
            handler=rename_item,
        ),
        Tool(
            name="zip_folder",
            description="Create a zip archive from a folder.",
            parameters={
                "type": "object",
                "properties": {
                    "folder": {"type": "string"},
                    "archive": {"type": "string"},
                },
                "required": ["folder", "archive"],
                "additionalProperties": False,
            },
            risk="write",
            handler=zip_folder,
        ),
        Tool(
            name="unzip_archive",
            description="Extract a zip archive into a destination folder.",
            parameters={
                "type": "object",
                "properties": {
                    "archive": {"type": "string"},
                    "destination": {"type": "string"},
                },
                "required": ["archive", "destination"],
                "additionalProperties": False,
            },
            risk="write",
            handler=unzip_archive,
        ),
        Tool(
            name="delete_item",
            description="Move a file or folder to the OS Trash or Recycle Bin.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
            risk="destructive",
            handler=delete_item,
        ),
    ]
