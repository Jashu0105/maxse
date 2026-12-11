"""Tool registry and built-in tool packs."""

from maxse.tools.browser import BrowserDriver, BrowserSession, PlaywrightDriver, browser_tools
from maxse.tools.desktop import DesktopControl, desktop_tools
from maxse.tools.documents import document_tools
from maxse.tools.files import file_tools
from maxse.tools.registry import MAX_OUTPUT_CHARS, RISK_LEVELS, Handler, Tool, ToolRegistry
from maxse.tools.shell import shell_tools
from maxse.tools.system import as_handler, system_tools
from maxse.tools.web import readable_text, web_tools

__all__ = [
    "BrowserDriver",
    "BrowserSession",
    "DesktopControl",
    "Handler",
    "MAX_OUTPUT_CHARS",
    "PlaywrightDriver",
    "RISK_LEVELS",
    "Tool",
    "ToolRegistry",
    "as_handler",
    "browser_tools",
    "desktop_tools",
    "document_tools",
    "file_tools",
    "readable_text",
    "shell_tools",
    "system_tools",
    "web_tools",
]
