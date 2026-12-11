"""Tests for sandboxed file tools, zip-slip protection, and Trash deletion."""

from __future__ import annotations

import zipfile
from pathlib import Path

from maxse.core.cancel import CancelToken
from maxse.platform.common.detect import OSName
from maxse.platform.common.trash import TrashError
from maxse.safety.policy import Guard
from maxse.tools.files import MAX_READ_BYTES, file_tools
from maxse.tools.registry import ToolRegistry


class _FakeTrasher:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.trashed: list[Path] = []

    def trash(self, path: Path) -> None:
        if self.fail:
            raise TrashError("simulated trash failure")
        self.trashed.append(path)


def _setup(
    tmp_path: Path, *, fail_trash: bool = False
) -> tuple[Path, Path, ToolRegistry, _FakeTrasher]:
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside"
    outside.mkdir(parents=True, exist_ok=True)
    denied = home / "denied_sys"
    denied.mkdir(parents=True, exist_ok=True)
    guard = Guard(cwd=home, allowed=[home], denied=[denied])
    trasher = _FakeTrasher(fail=fail_trash)
    reg = ToolRegistry()
    for t in file_tools(guard, trasher=trasher):
        reg.register(t)
    return home, outside, reg, trasher


def _run(reg: ToolRegistry, name: str, args: dict[str, object]) -> str:
    tool = reg.get(name)
    assert tool is not None
    return reg.run(tool, args, CancelToken())


def test_list_search_names_and_search_text_skips_binary(tmp_path: Path) -> None:
    home, _outside, reg, _ = _setup(tmp_path)
    (home / "alpha.txt").write_text("hello Maxse\nline two", encoding="utf-8")
    (home / "sub").mkdir()
    (home / "sub" / "beta.log").write_text("MAXSE log", encoding="utf-8")
    (home / "bin.dat").write_bytes(b"\x00\x01maxse\x02")

    listed = _run(reg, "list_folder", {"path": str(home)})
    assert "alpha.txt" in listed and "sub/" in listed

    names = _run(reg, "search_names", {"path": str(home), "pattern": "*.log"})
    assert "beta.log" in names and "alpha.txt" not in names

    hits = _run(reg, "search_text", {"path": str(home), "query": "maxse"})
    assert "alpha.txt:1:" in hits
    assert "beta.log:1:" in hits
    assert "bin.dat" not in hits


def test_read_truncates_and_outside_refused(tmp_path: Path) -> None:
    home, outside, reg, _ = _setup(tmp_path)
    big = home / "big.txt"
    big.write_text("a" * (MAX_READ_BYTES + 100), encoding="utf-8")
    read_tool = reg.get("read_file")
    assert read_tool is not None
    raw_out = read_tool.handler({"path": str(big)}, CancelToken())
    assert raw_out.endswith("\n[file truncated]")
    out = _run(reg, "read_file", {"path": str(big)})
    assert out.endswith("\n[output truncated]")

    secret = outside / "s.txt"
    secret.write_text("nope", encoding="utf-8")
    assert _run(reg, "read_file", {"path": str(secret)}).startswith("denied:")


def test_create_move_copy_and_rename(tmp_path: Path) -> None:
    home, _outside, reg, _ = _setup(tmp_path)
    f = home / "note.txt"
    assert _run(reg, "create_file", {"path": str(f), "content": "v1"}).startswith("created")
    assert _run(reg, "create_file", {"path": str(f), "content": "v2"}).startswith("error:")
    assert f.read_text(encoding="utf-8") == "v1"

    copied = home / "copy.txt"
    cp_res = _run(reg, "copy_item", {"source": str(f), "destination": str(copied)})
    assert cp_res.startswith("copied")
    assert copied.read_text(encoding="utf-8") == "v1"

    moved = home / "sub" / "moved.txt"
    mv_res = _run(reg, "move_item", {"source": str(copied), "destination": str(moved)})
    assert mv_res.startswith("moved")
    assert moved.exists() and not copied.exists()

    assert _run(reg, "rename_item", {"path": str(moved), "new_name": "../bad"}).startswith("error:")
    assert _run(reg, "rename_item", {"path": str(moved), "new_name": "a/b"}).startswith("error:")
    rn_res = _run(reg, "rename_item", {"path": str(moved), "new_name": "final.txt"})
    assert rn_res.startswith("renamed")
    assert (home / "sub" / "final.txt").exists()


def test_zip_round_trip_and_zip_slip_refused(tmp_path: Path) -> None:
    home, _outside, reg, _ = _setup(tmp_path)
    src_dir = home / "bundle"
    src_dir.mkdir()
    (src_dir / "a.txt").write_text("hello", encoding="utf-8")

    arc = home / "bundle.zip"
    zip_res = _run(reg, "zip_folder", {"folder": str(src_dir), "archive": str(arc)})
    assert zip_res.startswith("created")
    dest = home / "extracted"
    unzip_res = _run(reg, "unzip_archive", {"archive": str(arc), "destination": str(dest)})
    assert unzip_res.startswith("extracted")
    assert (dest / "a.txt").read_text(encoding="utf-8") == "hello"

    evil = home / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("safe.txt", "ok")
        zf.writestr("../escape.txt", "bad")
    evil_dest = home / "evil_out"
    res = _run(reg, "unzip_archive", {"archive": str(evil), "destination": str(evil_dest)})
    assert res == "error: the archive has a path outside its folder, so nothing was extracted"
    assert not evil_dest.exists()


def test_delete_uses_trash_refuses_links_and_reports_failures(tmp_path: Path) -> None:
    home, _outside, reg, trasher = _setup(tmp_path)
    target = home / "old.txt"
    target.write_text("bye", encoding="utf-8")
    link = home / "link.txt"
    link.symlink_to(target)

    assert (
        _run(reg, "delete_item", {"path": str(link)})
        == "error: refusing to move a link. Move the item it points to instead."
    )
    assert trasher.trashed == []

    assert _run(reg, "delete_item", {"path": str(target)}).startswith("moved to trash:")
    assert trasher.trashed == [target.resolve()]
    assert target.exists()

    _home2, _out2, reg_fail, _ = _setup(tmp_path / "f", fail_trash=True)
    t2 = tmp_path / "f" / "home" / "x.txt"
    t2.write_text("x", encoding="utf-8")
    assert _run(reg_fail, "delete_item", {"path": str(t2)}) == "error: simulated trash failure"


def test_writes_into_denied_folder_refused_even_when_allowed(tmp_path: Path) -> None:
    home, _outside, reg, _ = _setup(tmp_path)
    denied = home / "denied_sys"
    res = _run(reg, "create_file", {"path": str(denied / "x.txt"), "content": "hi"})
    assert res == "denied: changing things in system folders is never allowed"
    assert Guard.for_os(cwd=home, home=home, os_name=OSName.MACOS).denied
