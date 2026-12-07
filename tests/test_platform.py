"""Tests for operating-system detection."""

import pytest

from maxse.platform.common import OSName, current_os


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("darwin", OSName.MACOS), ("win32", OSName.WINDOWS), ("linux", OSName.OTHER)],
)
def test_current_os_maps_platform_names(raw: str, expected: OSName) -> None:
    assert current_os(raw) is expected


def test_current_os_reports_a_value_for_this_machine() -> None:
    assert isinstance(current_os(), OSName)
