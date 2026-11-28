# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""The enquiry bundle is a dated zip in the data directory, and Verify checks it."""

from __future__ import annotations

import hashlib
import io
import re
import threading
import zipfile
from datetime import date, datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from bittytax.web.enquiry_bundle import build_bundle, verify
from bittytax.web.server import bind_server
from bittytax.web.store import Desk

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = (ROOT / "examples" / "web-sample-koinly.csv").read_bytes()
_CSRF = re.compile(r'name="csrf-token" content="([^"]*)"')


def test_the_bundle_is_stored_and_the_digests_match(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.import_bytes("web-sample-koinly.csv", SAMPLE)
    (desk.root / "price-cache.json").write_text(
        '{"BTC|2025-08-01": {"price": "40000", "source": "sample-source"},'
        ' "USD|2025-08-01": {"price": "0.79", "source": "Frankfurter",'
        ' "label": "USD converted to GBP"}}\n',
        encoding="utf-8",
    )
    (desk.root / "value-overrides.jsonl").write_bytes(b'{"row":"sample","field":"buy_value"}\n')
    built = build_bundle(desk, 2026, date(2026, 11, 28), datetime(2026, 11, 28, 12, 0, 0))
    path = Path(built["path"])
    assert path.is_file()
    assert str(desk.root) in str(path.resolve())
    assert path.parent == desk.root / "enquiry" / "2026"
    assert (path.with_suffix(".sha256")).read_text(encoding="utf-8").strip() == built["sha256"]
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        assert "MANIFEST.txt" in names
        assert "RETENTION.txt" in names
        assert "transaction-history.csv" in names
        assert "prices-used.csv" in names
        assert "fx-rates.csv" in names
        assert "review-decisions.json" in names
        assert "audit-log.jsonl" in names
        assert any(name.startswith("source-imports/") for name in names)
        assert any(name.startswith("reports/") for name in names)
        assert any(name.startswith("koinly-comparison") for name in names)
        assert "overrides/value-overrides.jsonl" in names
        history = archive.read("transaction-history.csv")
        assert b"\r" not in history
        retention = archive.read("RETENTION.txt").decode("utf-8")
        assert "12 years" in retention
        assert "ACCOUNTANT" in retention
        assert "offshore" in retention
        assert "TMA 1970 s12B" in retention
        assert "CRYPTO10400" in retention
        prices = archive.read("prices-used.csv").decode("utf-8")
        assert "sample-source" in prices
        rates = archive.read("fx-rates.csv").decode("utf-8")
        assert "0.79" in rates
        manifest = archive.read("MANIFEST.txt").decode("utf-8")
        digest = hashlib.sha256(history).hexdigest()
        assert digest in manifest
    checked = verify(path)
    assert checked["ok"] is True
    assert checked["zip_ok"] is True
    _tamper(path)
    broken = verify(path)
    assert broken["zip_ok"] is True
    assert broken["ok"] is False
    assert any(item["name"] == "RETENTION.txt" and item["ok"] is False for item in broken["files"])


def test_the_page_builds_and_verifies(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.import_bytes("web-sample-koinly.csv", SAMPLE)
    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = int(httpd.server_address[1])
    browser = _Client(f"http://127.0.0.1:{port}")
    try:
        page = browser.get("/enquiry?tax_year=2026")
        assert "12 years" in page
        assert "ACCOUNTANT" in page
        assert "offshore" in page
        built = browser.post("/enquiry/build", {"tax_year": "2026"})
        assert "Stored" in built
        assert "Verify" in built
        checked = browser.post("/enquiry/verify", {"tax_year": "2026", "name": _name(built)})
        assert "The checksums match" in checked
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()


def _tamper(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    files["RETENTION.txt"] = b"changed\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    payload = buffer.getvalue()
    path.write_bytes(payload)
    path.with_suffix(".sha256").write_text(
        hashlib.sha256(payload).hexdigest() + "\n", encoding="utf-8"
    )


def _name(page: str) -> str:
    found = re.search(r"(20\d\d-\d\d-\d\dT\d{6}Z\.zip)", page)
    assert found is not None
    return found.group(1)


class _Client:
    """Sends the session cookie and the form token."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.cookie = ""
        self.csrf = ""

    def get(self, path: str) -> str:
        return self._open(Request(self.base + path))

    def post(self, path: str, fields: dict) -> str:
        payload = dict(fields)
        payload["csrf"] = self.csrf
        request = Request(self.base + path, data=urlencode(payload).encode("utf-8"))
        return self._open(request)

    def _open(self, request: Request) -> str:
        if self.cookie:
            request.add_header("Cookie", self.cookie)
        with urlopen(request, timeout=120) as response:
            cookie = response.headers.get("Set-Cookie")
            if cookie:
                self.cookie = cookie.split(";", 1)[0]
            text = response.read().decode("utf-8")
        token = _CSRF.search(text)
        if token:
            self.csrf = token.group(1)
        return text
