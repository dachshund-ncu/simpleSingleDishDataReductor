"""Set the encoding of frozen Windows diagnostics, including redirected output."""

import sys


# PyInstaller ignores PYTHONIOENCODING. This runs before its bundled hooks.
for stream in (sys.stdout, sys.stderr):
    if stream is not None:
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
