"""Console set-up shared by the command-line entry points.

On Windows, Python writes to a pipe (which is how Claude runs these commands) in the legacy code page,
usually cp1252. Job descriptions are full of characters it can't hold (emoji, curly quotes, accents
from other languages), and one of them is enough to crash a run with UnicodeEncodeError. Every entry
point calls utf8_output() first so output is always UTF-8.
"""

from __future__ import annotations

import sys


def utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and (stream.encoding or "").lower().replace("-", "") != "utf8":
            stream.reconfigure(encoding="utf-8", errors="replace")
