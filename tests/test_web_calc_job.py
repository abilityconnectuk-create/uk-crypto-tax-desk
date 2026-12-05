# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""A large ledger answers at once, and a closed client does not raise."""

from __future__ import annotations

import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from bittytax.web import calc_jobs
from bittytax.web.server import bind_server


def test_a_dropped_client_write_is_quiet() -> None:
    class _Gone:  # pylint: disable=too-few-public-methods
        def write(self, _body: bytes) -> None:
            raise BrokenPipeError("closed")

    calc_jobs.write_quietly(_Gone(), b"hello")


def test_ready_page_answers_while_the_year_is_calculating(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(calc_jobs, "heavy_ledger", lambda _root: True)
    started = threading.Event()
    release = threading.Event()

    def slow(_desk: Any, _year: int, today: Any = None, threshold: Any = None) -> dict:
        del today, threshold
        started.set()
        release.wait(5)
        return {
            "label": "2023/24",
            "status": "Not ready",
            "status_class": "bad",
            "summary": "synthetic checklist",
            "threshold": "1.00",
            "counts": [],
            "items": [],
        }

    monkeypatch.setattr("bittytax.web.filing.readiness", slow)
    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = int(httpd.server_address[1])
    try:
        started_at = time.perf_counter()
        with urlopen(f"http://127.0.0.1:{port}/ready?tax_year=2024", timeout=5) as response:
            first = response.read().decode("utf-8")
        elapsed = time.perf_counter() - started_at
        assert elapsed < 1
        assert "Calculating" in first
        assert 'http-equiv="refresh"' in first
        assert started.wait(2)
        again = time.perf_counter()
        with urlopen(f"http://127.0.0.1:{port}/about", timeout=5) as response:
            about = response.read().decode("utf-8")
        assert time.perf_counter() - again < 1
        assert "About" in about
        release.set()
        page = ""
        for _ in range(20):
            with urlopen(f"http://127.0.0.1:{port}/ready?tax_year=2024", timeout=5) as response:
                page = response.read().decode("utf-8")
            if "synthetic checklist" in page:
                break
            time.sleep(0.1)
        assert "synthetic checklist" in page
    finally:
        release.set()
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()


def test_each_year_keeps_its_own_step(tmp_path: Path, monkeypatch: Any) -> None:
    """Years run one at a time, and a waiting year does not show the other year's step."""
    monkeypatch.setattr(calc_jobs, "heavy_ledger", lambda _root: True)
    monkeypatch.setattr(calc_jobs, "fingerprint", lambda _root: "same")
    started = threading.Event()
    release = threading.Event()

    def slow() -> dict:
        started.set()
        release.wait(5)
        return {"label": "first"}

    def later() -> dict:
        return {"label": "second"}

    desk = type("Desk", (), {"root": tmp_path})()
    try:
        # pylint: disable=protected-access
        first = calc_jobs._start(desk, "ready", 2025, "same", slow)
        assert started.wait(2)
        second = calc_jobs._start(desk, "ready", 2026, "same", later)
        assert second.view()["phase"] == "Waiting for another year"
        first.set_phase("Calculating the tax year", 15)
        assert first.view()["phase"] == "Calculating the tax year"
        assert first.view()["percent"] == 15
        assert second.view()["phase"] == "Waiting for another year"
        assert "sec" in first.view()["elapsed"] or "min" in first.view()["elapsed"]
        release.set()
        for _ in range(50):
            if second.view()["done"]:
                break
            time.sleep(0.05)
        assert second.view()["result"] == {"label": "second"}
    finally:
        release.set()


def test_quiet_server_ignores_a_closed_pipe(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        calc_jobs.sys,
        "exc_info",
        lambda: (BrokenPipeError, BrokenPipeError("closed"), None),
    )
    assert calc_jobs.disconnected()


def test_health_page_answers_while_the_year_is_calculating(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setattr(calc_jobs, "heavy_ledger", lambda _root: True)
    release = threading.Event()

    def slow(_self: Any, _year: int) -> dict:
        release.wait(5)
        return {"issues": [], "counts": {}, "total": 0, "calculator_note": "", "tax_year": 2024}

    monkeypatch.setattr("bittytax.web.store.Desk.health", slow)
    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = int(httpd.server_address[1])
    try:
        with urlopen(f"http://127.0.0.1:{port}/health?tax_year=2024", timeout=5) as response:
            assert "Calculating" in response.read().decode("utf-8")
        release.set()
        page = ""
        for _ in range(20):
            with urlopen(f"http://127.0.0.1:{port}/health?tax_year=2024", timeout=5) as response:
                page = response.read().decode("utf-8")
            if "Calculating" not in page:
                break
            time.sleep(0.1)
        assert "Calculating" not in page
    finally:
        release.set()
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
