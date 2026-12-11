"""Windows Recycle Bin backend via SHFileOperationW."""

from __future__ import annotations

import ctypes
from collections.abc import Callable
from pathlib import Path

from maxse.platform.common.trash import TrashError

FO_DELETE = 0x0003
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040


class SHFILEOPSTRUCTW(ctypes.Structure):
    """Win32 SHFILEOPSTRUCTW structure for SHFileOperationW."""

    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", ctypes.c_int),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


def double_null_path(path: Path) -> str:
    """Format a path with the trailing double null required by SHFileOperationW."""
    return f"{path}\0\0"


FileOp = Callable[[SHFILEOPSTRUCTW], int]


def _default_file_op(op: SHFILEOPSTRUCTW) -> int:
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        raise TrashError("Windows could not move that item to the Recycle Bin.")
    return int(windll.shell32.SHFileOperationW(ctypes.byref(op)))


class WindowsTrasher:
    """Moves files and directories to the Windows Recycle Bin."""

    def __init__(self, file_op: FileOp | None = None) -> None:
        self._file_op = _default_file_op if file_op is None else file_op

    def trash(self, path: Path) -> None:
        flags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT
        op = SHFILEOPSTRUCTW(
            hwnd=None,
            wFunc=FO_DELETE,
            pFrom=double_null_path(path),
            pTo=None,
            fFlags=flags,
            fAnyOperationsAborted=0,
            hNameMappings=None,
            lpszProgressTitle=None,
        )
        status = self._file_op(op)
        if status != 0 or op.fAnyOperationsAborted:
            raise TrashError("Windows could not move that item to the Recycle Bin.")
