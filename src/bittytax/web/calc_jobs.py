# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
# pylint: disable=protected-access
"""Background tax work for a large ledger, and a quiet handling of a dropped client.

A small ledger still calculates on the request. Tests and the sample files stay
on that path. A large ledger returns a page that reloads itself, and the
calculation continues on another thread.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Tuple

from . import DEFAULT_TAX_YEAR, filing
from .errors import DeskError
from .present import build_home

_HEAVY_BYTES = 1_500_000
_SKIP_DIRS = {"report-cache", "health-cache", "calc-cache", "backups"}
_SKIP_FILES = {"effective-records.csv", "tax-records.csv"}
_GUARD = threading.Lock()
_JOBS: Dict[Tuple[str, str, int, str], "_Job"] = {}
_DISCONNECT = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)


class _Job:
    def __init__(self, key: Tuple[str, str, int, str]) -> None:
        self.key = key
        self.phase = "Starting"
        self.error = ""
        self.done = False
        self.result: Any = None
        self._lock = threading.Lock()

    def set_phase(self, phase: str) -> None:
        with self._lock:
            self.phase = phase

    def finish(self, result: Any, phase: str) -> None:
        with self._lock:
            self.result = result
            self.phase = phase
            self.done = True

    def fail(self, error: str) -> None:
        with self._lock:
            self.error = error
            self.phase = "The calculation stopped."
            self.done = True

    def view(self) -> Tuple[bool, str, str, Any]:
        with self._lock:
            return self.done, self.phase, self.error, self.result


def heavy_ledger(root: Path) -> bool:
    """True when the ledger is large enough that a request should not wait."""
    forced = os.environ.get("UK_CRYPTO_TAX_DESK_BACKGROUND", "")
    if forced == "1":
        return True
    if forced == "0":
        return False
    path = root / "ledger.json"
    if not path.is_file():
        return False
    return path.stat().st_size >= _HEAVY_BYTES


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


def nav_count(desk: Any) -> int:
    """Health badge. A large ledger does not start the calculator for the badge."""
    if heavy_ledger(desk.root):
        found = desk.peek_health_count(DEFAULT_TAX_YEAR)
        return 0 if found is None else found
    return int(desk.health_count(DEFAULT_TAX_YEAR))


def disconnected() -> bool:
    """True when the client has gone away."""
    return isinstance(sys.exc_info()[1], _DISCONNECT)


def write_quietly(stream: Any, body: bytes) -> None:
    """Write the body. A dropped client is not an error."""
    try:
        stream.write(body)
    except _DISCONNECT:
        pass


def serve_ready(handler: Any, desk: Any, year: int, printable: bool) -> None:
    """Ready-to-file page. A large ledger calculates away from this request."""

    def render(view: Any) -> None:
        handler._page(
            "ready.html",
            "Ready to file",
            section="ready",
            tax_year=year,
            view=view,
            printable=printable,
        )

    serve(
        handler,
        desk,
        "ready",
        year,
        lambda: filing.readiness(desk, year),
        render,
        title="Ready to file",
        section="ready",
    )


def serve_ready_csv(handler: Any, desk: Any, year: int) -> None:
    """CSV of the checklist. While a large ledger calculates, this asks for a reload."""

    def render(view: Any) -> None:
        body = filing.items_csv(view).encode("utf-8")
        handler._send(200, body, "text/csv; charset=utf-8", f"ready-to-file-{year}.csv")

    serve(
        handler,
        desk,
        "ready",
        year,
        lambda: filing.readiness(desk, year),
        render,
        title="Ready to file",
        section="ready",
    )


def serve_home(
    handler: Any,
    desk: Any,
    year: int,
    span: str,
    query: str,
    sort: str,
    direction: str,
    as_at: str,
    path: str,
) -> None:
    """Home page. A large ledger shows progress instead of blocking the request."""

    def render(view: Any) -> None:
        handler._page("home.html", "Home", section="home", view=view, tax_year=view["tax_year"])

    serve(
        handler,
        desk,
        "home-" + path,
        year,
        lambda: build_home(desk, year, span, query, sort, direction, as_at=as_at),
        render,
        title="Home",
        section="home",
    )


def defer_report(handler: Any, desk: Any, year: int) -> bool:
    """True when the report page was answered with the calculating page."""
    if not heavy_ledger(desk.root):
        return False
    return _claim(
        handler,
        desk,
        "report",
        year,
        lambda: _warm_report(desk, year),
        title="Report",
        section="report",
    )


def serve(
    handler: Any,
    desk: Any,
    kind: str,
    year: int,
    load: Callable[[], Any],
    render: Callable[[Any], None],
    *,
    title: str,
    section: str,
) -> None:
    """Render ``load()`` now, from the cache, or after showing the progress page."""
    if not heavy_ledger(desk.root):
        render(load())
        return
    if _claim(handler, desk, kind, year, load, title=title, section=section):
        return
    cached = _read_store(desk.root, kind, year, fingerprint(desk.root))
    if cached is not None:
        render(cached)
        return
    _done, _phase, error, result = _job_for(desk, kind, year).view()
    if error:
        _send_calculating(handler, title, section, year, _job_for(desk, kind, year))
        return
    render(result)


def _claim(
    handler: Any,
    desk: Any,
    kind: str,
    year: int,
    load: Callable[[], Any],
    *,
    title: str,
    section: str,
) -> bool:
    """True when the response is the calculating page."""
    fp = fingerprint(desk.root)
    if _read_store(desk.root, kind, year, fp) is not None:
        return False
    job = _start(desk, kind, year, fp, load)
    done, _phase, error, result = job.view()
    if done and error == "" and result is not None:
        return False
    _send_calculating(handler, title, section, year, job)
    return True


def _job_for(desk: Any, kind: str, year: int) -> _Job:
    key = (str(desk.root), kind, year, fingerprint(desk.root))
    with _GUARD:
        found = _JOBS.get(key)
    if found is None:
        raise RuntimeError("Missing calculation")
    return found


def _warm_report(desk: Any, year: int) -> Dict[str, bool]:
    desk.report(year)
    try:
        desk.health_count(year)
    except DeskError:
        pass
    return {"ok": True}


def _start(desk: Any, kind: str, year: int, fp: str, load: Callable[[], Any]) -> _Job:
    key = (str(desk.root), kind, year, fp)
    with _GUARD:
        job = _JOBS.get(key)
        if job is None:
            job = _Job(key)
            _JOBS[key] = job
            threading.Thread(
                target=_execute, args=(desk, job, fp, load, kind, year), daemon=True
            ).start()
        return job


def _execute(desk: Any, job: _Job, fp: str, load: Callable[[], Any], kind: str, year: int) -> None:
    def note(message: str) -> None:
        job.set_phase(message)

    previous = getattr(desk, "note_progress", None)
    desk.note_progress = note
    try:
        note("Starting")
        result = load()
        if fingerprint(desk.root) != fp:
            job.set_phase("The ledger changed. Reload to start again.")
            job.finish(None, "The ledger changed. Reload to start again.")
            with _GUARD:
                _JOBS.pop(job.key, None)
            return
        _write_store(desk.root, kind, year, fp, result)
        job.finish(result, "Finished")
    except Exception as exc:  # pylint: disable=broad-except
        job.fail(str(exc))
    finally:
        if getattr(desk, "note_progress", None) is note:
            desk.note_progress = previous


def _send_calculating(handler: Any, title: str, section: str, year: int, job: _Job) -> None:
    path = handler.path.split("?", 1)[0]
    if path.endswith(".csv") or path.endswith(".pdf"):
        handler._plain(200, "Still calculating. Reload this file in a moment.")
        return
    _done, phase, error, _result = job.view()
    handler._page(
        "calculating.html",
        title,
        section=section,
        tax_year=year,
        printable=False,
        progress={"phase": phase, "error": error},
    )


def _cache_path(root: Path, kind: str, year: int, fp: str) -> Path:
    token = hashlib.sha256(f"{kind}|{year}|{fp}".encode("utf-8")).hexdigest()
    return root / "calc-cache" / f"{token}.json"


def _read_store(root: Path, kind: str, year: int, fp: str) -> Any:
    path = _cache_path(root, kind, year, fp)
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(loaded, dict) or loaded.get("fingerprint") != fp:
        return None
    return loaded.get("payload")


def _write_store(root: Path, kind: str, year: int, fp: str, payload: Any) -> None:
    try:
        body = json.dumps(
            {"fingerprint": fp, "kind": kind, "year": year, "payload": payload},
            sort_keys=True,
        )
    except (TypeError, ValueError):
        return
    path = _cache_path(root, kind, year, fp)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_bytes((body + "\n").encode("utf-8"))
    temporary.replace(path)
