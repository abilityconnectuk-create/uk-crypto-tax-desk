# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""One dated zip of the records for a tax year, with a digest for each file.

The zip is stored in the desk data directory. The offshore time limit is an
accountant item. This module does not give tax advice.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from .errors import DeskError
from .events import append_event, read_events
from .report_files import load_bundle, render_csv
from .report_io import write_bytes, write_text
from .reports_desk import resolve_period
from .year_pack import PACK_ERRORS, csv_bytes, year_exports

RETENTION = (
    "Keep this bundle for 12 years. "
    "The record-keeping duty is TMA 1970 s12B. "
    "CRYPTO10400 is the HMRC cryptoasset records manual. "
    "The offshore time limit is an ACCOUNTANT item. "
    "This bundle is stored on this computer. It is not tax advice. "
    "AWAITING TAX REVIEW."
)
_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{6}Z\.zip$")


def build_bundle(
    desk: Any,
    tax_year: int,
    today: Optional[date] = None,
    now: Optional[datetime] = None,
    who: str = "local",
) -> Dict[str, str]:
    """Write one zip and a digest of that zip beside it. Returns the stored name."""
    moment = today or date.today()
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H%M%SZ")
    files = _contents(desk, tax_year, moment)
    files["RETENTION.txt"] = (RETENTION + "\n").encode("utf-8")
    files["MANIFEST.txt"] = _manifest(files)
    payload = _zip(files)
    folder = desk.root / "enquiry" / str(tax_year)
    path = folder / f"{stamp}.zip"
    digest = hashlib.sha256(payload).hexdigest()
    write_bytes(path, payload)
    write_text(path.with_suffix(".sha256"), digest + "\n")
    append_event(
        desk.root,
        "enquiry",
        who,
        f"Stored the enquiry bundle for {tax_year}.",
        {"file": path.name, "sha256": digest},
    )
    return {"name": path.name, "year": str(tax_year), "sha256": digest, "path": str(path)}


def list_bundles(root: Path, tax_year: int) -> List[Dict[str, str]]:
    """Zips already stored for one tax year, oldest first."""
    folder = root / "enquiry" / str(tax_year)
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob("*.zip")):
        sidecar = path.with_suffix(".sha256")
        digest = sidecar.read_text(encoding="utf-8").strip() if sidecar.is_file() else ""
        found.append({"name": path.name, "sha256": digest.split()[0] if digest else ""})
    return found


def bundle_path(root: Path, tax_year: int, name: str) -> Path:
    """The stored zip, or an error when the name is not one this desk wrote."""
    if not _NAME.match(name):
        raise DeskError("That bundle was not found.")
    folder = (root / "enquiry" / str(tax_year)).resolve()
    path = (folder / name).resolve()
    if folder not in path.parents or not path.is_file():
        raise DeskError("That bundle was not found.")
    return path


def verify(path: Path) -> Dict[str, Any]:
    """Re-check the zip digest and the digest of every file named in the manifest."""
    sidecar = path.with_suffix(".sha256")
    actual_zip = hashlib.sha256(path.read_bytes()).hexdigest()
    expected_zip = ""
    if sidecar.is_file():
        expected_zip = sidecar.read_text(encoding="utf-8").strip().split()[0]
    zip_ok = bool(expected_zip) and actual_zip == expected_zip
    with zipfile.ZipFile(path) as archive:
        try:
            manifest = archive.read("MANIFEST.txt").decode("utf-8")
        except KeyError as exc:
            raise DeskError("The bundle has no manifest.") from exc
        expected = _parse_manifest(manifest)
        names = [item for item in archive.namelist() if item != "MANIFEST.txt"]
        files = []
        for name in sorted(set(names) | set(expected)):
            present = name in archive.namelist()
            digest = hashlib.sha256(archive.read(name)).hexdigest() if present else ""
            files.append(
                {
                    "name": name,
                    "ok": present and digest == expected.get(name, ""),
                    "expected": expected.get(name, ""),
                    "actual": digest,
                }
            )
    complete = set(names) == set(expected)
    return {
        "ok": zip_ok and complete and all(item["ok"] for item in files),
        "zip_ok": zip_ok,
        "expected_zip": expected_zip,
        "actual_zip": actual_zip,
        "files": files,
        "retention": RETENTION,
    }


def _contents(desk: Any, tax_year: int, today: date) -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    files.update(_history(desk, tax_year, today))
    files.update(_imports(desk))
    files.update(_prices(desk, tax_year, today))
    files["review-decisions.json"] = _json_file(desk.root / "review.json", {"imports": {}})
    files.update(_overrides(desk.root))
    files["audit-log.jsonl"] = _audit(desk)
    try:
        exported = year_exports(desk, tax_year, today)
    except PACK_ERRORS as exc:
        exported = {"reports/note.txt": f"{exc}\n".encode("utf-8")}
    for name, payload in exported.items():
        if name.startswith("reports/") or name.startswith("koinly-comparison"):
            files[name] = payload
    return files


def _history(desk: Any, tax_year: int, today: date) -> Dict[str, bytes]:
    try:
        period = resolve_period(today, str(tax_year))
        bundle = load_bundle(desk, period["start"], period["end"], tax_year)
        text = render_csv("transactions", bundle)
        return {"transaction-history.csv": text.encode("utf-8")}
    except PACK_ERRORS:
        path = desk.records_path
        if path.is_file():
            return {"transaction-history.csv": path.read_bytes()}
        return {"transaction-history.csv": b"none\n"}


def _imports(desk: Any) -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    rows = []
    for item in desk.imports():
        raw = str(item.get("raw_path") or "")
        source = desk.root / raw
        name = _safe(str(item.get("filename") or "import.csv"))
        stored = f"source-imports/{item.get('id', 'import')}-{name}"
        payload = source.read_bytes() if source.is_file() else b""
        files[stored] = payload
        rows.append(
            {
                "id": str(item.get("id") or ""),
                "filename": name,
                "sha256": str(item.get("sha256") or ""),
                "stored": stored,
            }
        )
    files["source-imports.csv"] = csv_bytes(rows)
    return files


def _prices(desk: Any, tax_year: int, today: date) -> Dict[str, bytes]:
    try:
        period = resolve_period(today, str(tax_year))
        start, end = period["start"].isoformat(), period["end"].isoformat()
    except PACK_ERRORS:
        start, end = "", ""
    cache = _read_json(desk.root / "price-cache.json")
    prices: List[Dict[str, str]] = []
    rates: List[Dict[str, str]] = []
    for key in sorted(cache):
        entry = cache[key]
        if "|" not in key or not isinstance(entry, dict):
            continue
        asset, day = key.split("|", 1)
        row = {
            "asset": asset,
            "day": day,
            "price": str(entry.get("price") or ""),
            "source": str(entry.get("source") or ""),
            "label": str(entry.get("label") or ""),
            "at": str(entry.get("at") or ""),
        }
        if asset.upper() == "USD" or "usd" in row["label"].casefold():
            rates.append(row)
        elif not start or start <= day <= end:
            prices.append(row)
    current = _read_json(desk.root / "current-prices.json")
    for asset in sorted(current):
        entry = current[asset]
        if not isinstance(entry, dict):
            continue
        prices.append(
            {
                "asset": str(asset),
                "day": str(entry.get("day") or ""),
                "price": str(entry.get("price") or ""),
                "source": str(entry.get("source") or ""),
                "label": "Current portfolio price. Not a tax figure.",
                "at": str(entry.get("at") or ""),
            }
        )
    return {"prices-used.csv": csv_bytes(prices), "fx-rates.csv": csv_bytes(rates)}


def _overrides(root: Path) -> Dict[str, bytes]:
    files = {}
    found = False
    for name in ("value-overrides.jsonl", "reclassifications.jsonl"):
        path = root / name
        if path.is_file():
            files[f"overrides/{name}"] = path.read_bytes()
            found = True
    if not found:
        files["overrides/none.txt"] = b"No overrides.\n"
    return files


def _audit(desk: Any) -> bytes:
    rows = read_events(desk.root)
    if not rows:
        return b"No audit events.\n"
    return "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode("utf-8")


def _manifest(files: Mapping[str, bytes]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["file", "sha256"])
    for name in sorted(files):
        writer.writerow([name, hashlib.sha256(files[name]).hexdigest()])
    return buffer.getvalue().encode("utf-8")


def _parse_manifest(text: str) -> Dict[str, str]:
    found = {}
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        name = str(row.get("file") or "")
        if name:
            found[name] = str(row.get("sha256") or "")
    return found


def _zip(files: Mapping[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name)
            info.date_time = (2026, 1, 1, 0, 0, 0)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            archive.writestr(info, files[name])
    return buffer.getvalue()


def _json_file(path: Path, fallback: Mapping[str, Any]) -> bytes:
    if not path.is_file():
        return (json.dumps(fallback, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return path.read_bytes()


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _safe(name: str) -> str:
    cleaned = name.replace("\\", "/").split("/")[-1]
    return cleaned or "import.csv"
