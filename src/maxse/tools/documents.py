"""Document reading tool for text, PDF, Word, Excel, and OCR images."""

from __future__ import annotations

import importlib
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from maxse.core.cancel import CancelToken
from maxse.safety.policy import Guard
from maxse.tools.registry import Tool

MAX_TEXT_BYTES = 80_000
MAX_DOC_CHARS = 20_000

_TEXT_SUFFIXES: frozenset[str] = frozenset({".txt", ".md", ".csv", ".tsv", ".json", ".log"})
_IMAGE_SUFFIXES: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"})

_MISSING_DOCS_MSG = (
    "reading this file type needs the documents extra: pip install 'maxse[documents]'"
)
_MISSING_TESSERACT_MSG = (
    "reading text in images needs the tesseract program. Install it "
    "(macOS: brew install tesseract; Windows: the UB Mannheim installer), then try again."
)
_URL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_URL_NOT_ALLOWED_MSG = (
    "read_document only accepts local file paths, not URLs (use fetch_page for web pages)"
)


def _read_plain_text(path: Path) -> str:
    with path.open("rb") as handle:
        raw = handle.read(MAX_TEXT_BYTES)
    return raw.decode("utf-8", errors="replace")[:MAX_DOC_CHARS]


def _read_pdf(path: Path) -> str:
    try:
        pypdf = importlib.import_module("pypdf")
    except ImportError:
        return f"error: {_MISSING_DOCS_MSG}"
    reader = pypdf.PdfReader(str(path))
    pages = [(page.extract_text() or "") for page in reader.pages]
    return "\n".join(pages).strip()[:MAX_DOC_CHARS]


def _read_docx(path: Path) -> str:
    try:
        docx = importlib.import_module("docx")
    except ImportError:
        return f"error: {_MISSING_DOCS_MSG}"
    document = docx.Document(str(path))
    paragraphs = [p.text for p in document.paragraphs if p.text]
    return "\n".join(paragraphs)[:MAX_DOC_CHARS]


def _read_xlsx(path: Path) -> str:
    try:
        openpyxl = importlib.import_module("openpyxl")
    except ImportError:
        return f"error: {_MISSING_DOCS_MSG}"
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        parts: list[str] = []
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            parts.append(f"[sheet {sheet_name}]")
            for row in sheet.iter_rows(values_only=True):
                cells = ["" if cell is None else str(cell) for cell in row]
                if any(cells):
                    parts.append("\t".join(cells))
        return "\n".join(parts)[:MAX_DOC_CHARS]
    finally:
        workbook.close()


def _read_image(path: Path) -> str:
    tesseract = shutil.which("tesseract")
    if tesseract is None:
        return f"error: {_MISSING_TESSERACT_MSG}"
    try:
        result = subprocess.run(
            [tesseract, str(path), "stdout"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "error: tesseract could not read that image"
    if result.returncode != 0:
        return "error: tesseract could not read that image"
    return result.stdout.strip()[:MAX_DOC_CHARS]


def document_tools(guard: Guard) -> list[Tool]:
    """Create the read_document tool bound to guard."""

    def read_document(args: dict[str, Any], _cancel: CancelToken) -> str:
        raw_path = str(args["path"])
        if _URL_SCHEME_RE.match(raw_path.strip()):
            return f"error: {_URL_NOT_ALLOWED_MSG}"
        path = guard.check(raw_path, write=False)
        if not path.exists() or not path.is_file():
            return "error: that file does not exist"

        suffix = path.suffix.lower()
        if suffix in _TEXT_SUFFIXES:
            return _read_plain_text(path)
        if suffix == ".pdf":
            return _read_pdf(path)
        if suffix == ".docx":
            return _read_docx(path)
        if suffix in {".xlsx", ".xlsm"}:
            return _read_xlsx(path)
        if suffix in _IMAGE_SUFFIXES:
            return _read_image(path)
        return "error: that file type cannot be read"

    return [
        Tool(
            name="read_document",
            description=(
                "Read text from a local document file (.txt, .md, .csv, .tsv, .json, .log, "
                ".pdf, .docx, .xlsx, .xlsm, or image). Local file paths only, not URLs."
            ),
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
            risk="read",
            handler=read_document,
        )
    ]
