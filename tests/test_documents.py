"""Tests for the read_document tool."""

from __future__ import annotations

from pathlib import Path

import pytest

from maxse.core.cancel import CancelToken
from maxse.platform.common.detect import OSName
from maxse.safety.policy import Guard
from maxse.tools.documents import MAX_DOC_CHARS, document_tools
from maxse.tools.registry import ToolRegistry


def _setup(tmp_path: Path) -> tuple[Path, Path, ToolRegistry]:
    home = tmp_path / "home"
    home.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    guard = Guard.for_os(cwd=home, home=home, os_name=OSName.MACOS)
    reg = ToolRegistry()
    for t in document_tools(guard):
        reg.register(t)
    return home, outside, reg


def test_text_markdown_csv_and_capping(tmp_path: Path) -> None:
    home, outside, reg = _setup(tmp_path)
    tool = reg.get("read_document")
    assert tool is not None

    (home / "a.txt").write_text("plain", encoding="utf-8")
    (home / "b.md").write_text("# heading", encoding="utf-8")
    (home / "c.csv").write_text("col1,col2\n1,2", encoding="utf-8")
    (home / "long.txt").write_text("z" * (MAX_DOC_CHARS + 500), encoding="utf-8")
    (home / "weird.xyz").write_text("?", encoding="utf-8")
    (outside / "secret.txt").write_text("no", encoding="utf-8")

    assert reg.run(tool, {"path": str(home / "a.txt")}, CancelToken()) == "plain"
    assert reg.run(tool, {"path": str(home / "b.md")}, CancelToken()) == "# heading"
    assert "col1,col2" in reg.run(tool, {"path": str(home / "c.csv")}, CancelToken())
    raw_long = tool.handler({"path": str(home / "long.txt")}, CancelToken())
    assert len(raw_long) == MAX_DOC_CHARS
    assert reg.run(tool, {"path": str(home / "long.txt")}, CancelToken()).endswith(
        "\n[output truncated]"
    )
    assert "cannot be read" in reg.run(tool, {"path": str(home / "weird.xyz")}, CancelToken())
    assert reg.run(tool, {"path": str(outside / "secret.txt")}, CancelToken()).startswith("denied:")


def test_images_require_tesseract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home, _out, reg = _setup(tmp_path)
    img = home / "scan.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    tool = reg.get("read_document")
    assert tool is not None

    monkeypatch.setattr("shutil.which", lambda _name: None)
    out = reg.run(tool, {"path": str(img)}, CancelToken())
    assert "tesseract" in out.lower()


def test_word_and_excel_documents(tmp_path: Path) -> None:
    docx = pytest.importorskip("docx")
    openpyxl = pytest.importorskip("openpyxl")

    home, _out, reg = _setup(tmp_path)
    tool = reg.get("read_document")
    assert tool is not None

    doc_path = home / "memo.docx"
    doc = docx.Document()
    doc.add_paragraph("Quarterly update")
    doc.save(str(doc_path))
    assert "Quarterly update" in reg.run(tool, {"path": str(doc_path)}, CancelToken())

    xlsx_path = home / "sheet.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["Item", "Cost"])
    ws.append(["Hosting", 42])
    wb.save(str(xlsx_path))
    wb.close()
    out = reg.run(tool, {"path": str(xlsx_path)}, CancelToken())
    assert "[sheet Budget]" in out
    assert "Item\tCost" in out
    assert "Hosting\t42" in out


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/report.pdf",
        "https://www.meta.ai/",
        "HTTPS://example.com/doc.txt",
        "  https://example.com/spaced.md  ",
        "ftp://example.com/data.csv",
        "file:///etc/passwd",
    ],
)
def test_read_document_rejects_urls(tmp_path: Path, url: str) -> None:
    _home, _out, reg = _setup(tmp_path)
    tool = reg.get("read_document")
    assert tool is not None

    out = reg.run(tool, {"path": url}, CancelToken())
    assert "local file paths, not URLs" in out


def test_read_document_does_not_treat_windows_drive_as_url(tmp_path: Path) -> None:
    _home, _out, reg = _setup(tmp_path)
    tool = reg.get("read_document")
    assert tool is not None

    out = reg.run(tool, {"path": r"C:\Users\Alice\note.txt"}, CancelToken())
    assert "not URLs" not in out
