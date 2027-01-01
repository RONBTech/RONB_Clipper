"""The parts of RONB Clips written in C, for speed. Built by scripts/build_native.py, and always in the desktop app.

`paint` is None when they have not been built (running from the source code without a C compiler). Everything then still
works, with the same result, only slower: whoever uses `paint` also has the same sums in Python.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

VERSION = 1  # the same number as paint_version() in paint.c
NAME = "paint" + {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")


def load(path: Path) -> ctypes.CDLL | None:
    """The library at `path`, ready to use. None when it is not there, can't be loaded, or is from another version."""
    try:
        library = ctypes.CDLL(str(path))
        if library.paint_version() != VERSION:
            return None
        place, number, part = ctypes.c_void_p, ctypes.c_int, ctypes.c_float
        library.paint_lay.argtypes = [place, number, place, *[number] * 7, *[part] * 4]
        library.paint_lay.restype = None
        library.paint_rgba.argtypes = [place, place, *[number] * 5]
        library.paint_rgba.restype = None
    except (OSError, AttributeError):
        return None
    return library


paint = load(Path(__file__).parent / NAME)
