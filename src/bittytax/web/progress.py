# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Progress messages for one calculation, and the fingerprint of a desk folder.

This module stays free of the report and filing imports so those modules can
call it without a loop.
"""

from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path
from typing import Any, Callable, Optional

_LOCAL = threading.local()
_SKIP_DIRS = {"report-cache", "health-cache", "calc-cache", "backups"}
_SKIP_FILES = {"effective-records.csv", "tax-records.csv"}


def bind_progress(callback: Optional[Callable[..., None]]) -> None:
    """Progress for this thread only, so one year cannot overwrite another."""
    _LOCAL.callback = callback


def emit_progress(desk: Any, message: str, percent: Optional[int] = None) -> None:
    """Tell the page which step is running. A percentage is shown when we know one."""
    callback = getattr(_LOCAL, "callback", None)
    if callback is None:
        callback = getattr(desk, "note_progress", None)
    if callback is None:
        return
    if percent is None:
        callback(message)
        return
    try:
        callback(message, percent)
    except TypeError:
        callback(message)


def fingerprint(root: Path) -> str:
    """Stamp of the source files. Derived reports and caches are left out."""
    lines = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in _SKIP_DIRS]
        for name in filenames:
            if name in _SKIP_FILES or name.startswith("tax-rules-") or name.endswith(".tmp"):
                continue
            path = Path(dirpath) / name
            try:
                stat = path.stat()
            except OSError:
                continue
            rel = path.relative_to(root).as_posix()
            lines.append(f"{rel}:{stat.st_mtime_ns}:{stat.st_size}")
    lines.sort()
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
