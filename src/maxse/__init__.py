"""Maxse: a local-first personal AI assistant for macOS and Windows."""

import logging

__version__ = "0.2.0"

# With no configured handler, Maxse's log records go nowhere. The safe default is
# that nothing reaches the console or a file unless the CLI sets logging up.
logging.getLogger(__name__).addHandler(logging.NullHandler())
