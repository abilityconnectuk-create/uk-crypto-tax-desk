# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Files a tax year can hand to an accountant or put in an enquiry bundle."""

from __future__ import annotations

import csv
import io
import json
from datetime import date
from typing import Any, Dict, List, Mapping, Sequence

from .desk_settings import load_settings
from .errors import DeskError
from .events import read_events
from .koinly_compare import compare_desk, comparison_csv, has_imports
from .loss_ledgers import capital_ledger_for, miscellaneous_for, schedule_claims
from .report_files import DOWNLOADS, formats_for, load_bundle, render_download, with_mirror
from .reports_desk import resolve_period
from .rules import config_root, load_rules, slug_for

PACK_ERRORS = (DeskError, OSError, ValueError, KeyError, TypeError, json.JSONDecodeError)


def year_exports(desk: Any, tax_year: int, today: date) -> Dict[str, bytes]:
    """Reports, ledgers, the Koinly comparison, settings, rules and the audit log."""
    files: Dict[str, bytes] = {}
    files.update(_reports(desk, tax_year, today))
    files.update(_ledgers(desk, tax_year))
    files.update(_comparison(desk, tax_year))
    files["settings.json"] = _settings(desk)
    files.update(_rules(tax_year))
    files["audit-log.jsonl"] = _audit(desk)
    return files


def csv_bytes(rows: Sequence[Mapping[str, Any]]) -> bytes:
    """A CSV with line feeds only, so Windows does not insert a carriage return."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    if not rows:
        writer.writerow(["none"])
        return buffer.getvalue().encode("utf-8")
    keys: List[str] = []
    flat: List[Dict[str, str]] = []
    for row in rows:
        packed: Dict[str, str] = {}
        for key, value in row.items():
            name = str(key)
            if name not in keys:
                keys.append(name)
            if isinstance(value, (dict, list)):
                packed[name] = json.dumps(value, sort_keys=True)
            else:
                packed[name] = "" if value is None else str(value)
        flat.append(packed)
    writer.writerow(keys)
    for row in flat:
        writer.writerow([row.get(key, "") for key in keys])
    return buffer.getvalue().encode("utf-8")


def _reports(desk: Any, tax_year: int, today: date) -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    try:
        period = resolve_period(today, str(tax_year))
        bundle = with_mirror(load_bundle(desk, period["start"], period["end"], tax_year), desk.root)
    except PACK_ERRORS as exc:
        files["reports/note.txt"] = f"The reports could not be built. {exc}\n".encode("utf-8")
        return files
    for slug, _title, _formats in DOWNLOADS:
        for fmt in formats_for(slug):
            name = f"reports/{slug}.{fmt}"
            try:
                files[name] = render_download(slug, fmt, bundle, desk.root)
            except PACK_ERRORS as exc:
                files[f"reports/{slug}.{fmt}.txt"] = f"Could not build this report. {exc}\n".encode(
                    "utf-8"
                )
    return files


def _ledgers(desk: Any, tax_year: int) -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    try:
        capital = capital_ledger_for(desk)
        files["ledgers/capital-loss.csv"] = csv_bytes(capital.get("rows") or [])
        files["ledgers/capital-loss-note.txt"] = _text(str(capital.get("note") or ""))
    except PACK_ERRORS as exc:
        files["ledgers/capital-loss.txt"] = _text(str(exc))
    try:
        misc = miscellaneous_for(desk, tax_year)
        files["ledgers/miscellaneous-income.csv"] = csv_bytes(misc.get("rows") or [])
        files["ledgers/miscellaneous-income-note.txt"] = _text(str(misc.get("note") or ""))
    except PACK_ERRORS as exc:
        files["ledgers/miscellaneous-income.txt"] = _text(str(exc))
    try:
        claims = schedule_claims(desk.root, tax_year)
        files["ledgers/negligible-value.csv"] = csv_bytes(claims.get("rows") or [])
    except PACK_ERRORS as exc:
        files["ledgers/negligible-value.txt"] = _text(str(exc))
    return files


def _comparison(desk: Any, tax_year: int) -> Dict[str, bytes]:
    if not has_imports(desk.root, tax_year):
        return {
            "koinly-comparison.txt": _text(
                "No Koinly report has been imported for this year. Nothing was written to Koinly."
            )
        }
    try:
        return {
            "koinly-comparison.csv": comparison_csv(compare_desk(desk, tax_year)).encode("utf-8")
        }
    except PACK_ERRORS as exc:
        return {"koinly-comparison.txt": _text(str(exc))}


def _settings(desk: Any) -> bytes:
    settings = load_settings(desk.root)
    return (json.dumps(settings, indent=2, sort_keys=True, default=str) + "\n").encode("utf-8")


def _rules(tax_year: int) -> Dict[str, bytes]:
    slug = slug_for(tax_year)
    root = config_root()
    files = {}
    rules_path = root / "rules" / f"{slug}.yaml"
    sa_path = root / "sa108" / f"{slug}.yaml"
    files["rules/rules.yaml"] = (
        rules_path.read_bytes() if rules_path.is_file() else _text("No rule file for this year.")
    )
    if sa_path.is_file():
        files["rules/sa108.yaml"] = sa_path.read_bytes()
    rules = load_rules(tax_year) or {}
    lines = _status_lines(rules, "")
    files["rules/rule-status.txt"] = _text("\n".join(lines) if lines else "No rule file.")
    return files


def _status_lines(node: object, prefix: str) -> List[str]:
    lines: List[str] = []
    if isinstance(node, dict):
        if "confirmed" in node:
            flag = "confirmed" if bool(node["confirmed"]) else "unconfirmed"
            lines.append(f"{prefix or 'file'}: {flag}")
        for key, value in node.items():
            if key == "confirmed":
                continue
            child = f"{prefix}.{key}" if prefix else str(key)
            lines.extend(_status_lines(value, child))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            lines.extend(_status_lines(value, f"{prefix}[{index}]"))
    return lines


def _audit(desk: Any) -> bytes:
    rows = read_events(desk.root)
    if not rows:
        return _text("No audit events.")
    return "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode("utf-8")


def _text(value: str) -> bytes:
    if not value.endswith("\n"):
        value = value + "\n"
    return value.encode("utf-8")
