# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Shared writers for the tax report page. Files are written in binary mode."""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, List, Mapping, Optional, Sequence

BANNER = "Unconfirmed. Awaiting tax review."
ACCOUNTANT = "ACCOUNTANT"
_PENCE = Decimal("0.01")


def money(value: object) -> Decimal:
    """A decimal amount. Blank and junk become zero."""
    text = str(value or "").strip().replace(",", "").replace("£", "").replace("$", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    if not text or text in {"-", ".", "-."}:
        return Decimal(0)
    try:
        return Decimal(text)
    except InvalidOperation:
        return Decimal(0)


def pence(value: Decimal) -> str:
    """Two decimal places, the same rounding the rest of the desk uses."""
    return f"{value.quantize(_PENCE)}"


def show_rate(value: Decimal) -> str:
    return f"{value}"


def parse_day(value: object) -> str:
    """A calendar day as ``YYYY-MM-DD``. Day-first when the text uses slashes."""
    text = str(value or "").strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        try:
            return date.fromisoformat(text[:10]).isoformat()
        except ValueError:
            return ""
    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def in_span(value: object, start: date, end: date) -> bool:
    day = parse_day(value)
    if not day:
        return False
    when = date.fromisoformat(day)
    return start <= when <= end


def write_bytes(path: Path, payload: bytes) -> None:
    """Create or replace a file. Binary mode keeps Windows from adding a carriage return."""
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
    descriptor = os.open(str(path), flags, 0o600)
    try:
        os.write(descriptor, payload)
    finally:
        os.close(descriptor)
    os.chmod(path, 0o600)


def write_text(path: Path, text: str) -> None:
    write_bytes(path, text.encode("utf-8"))


def write_json(path: Path, payload: object) -> None:
    write_text(path, json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n")


def read_json(path: Path, fallback: Any) -> Any:
    if not path.is_file():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return fallback


def unconfirmed_lines(year: int) -> List[str]:
    """The banner, then each unconfirmed rule for that year."""
    from .rules import (  # pylint: disable=import-outside-toplevel
        load_rules,
        load_sa108,
        slug_for,
        unconfirmed_names,
    )

    slug = slug_for(year)
    names = unconfirmed_names(load_rules(year), f"{slug} rules")
    names += unconfirmed_names(load_sa108(year), f"{slug} SA108")
    lines = [BANNER]
    if names:
        lines.append("Unconfirmed rules: " + "; ".join(names))
    return lines


def table_csv(
    headers: Sequence[str], rows: Sequence[Sequence[object]], notes: Sequence[str]
) -> str:
    """A spreadsheet with the unconfirmed banner on the first rows. New lines are line feeds."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    for note in notes:
        writer.writerow(["note", note])
    writer.writerow(list(headers))
    for row in rows:
        writer.writerow(list(row))
    return buffer.getvalue()


def table_xlsx(
    headers: Sequence[str], rows: Sequence[Sequence[object]], notes: Sequence[str]
) -> bytes:
    """The same rows as a workbook. openpyxl writes the package in binary."""
    from openpyxl import Workbook  # pylint: disable=import-outside-toplevel

    book = Workbook()
    sheet = book.active
    if sheet is None:
        raise RuntimeError("The workbook has no sheet.")
    sheet.title = "Report"
    for note in notes:
        sheet.append(["note", note])
    sheet.append(list(headers))
    for row in rows:
        sheet.append([_cell(value) for value in row])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def render_pdf(lines: Sequence[str]) -> bytes:
    """A text PDF. fpdf2 is used when it is installed. It is pure Python and runs on macOS."""
    body = [str(line) for line in lines] or [BANNER]
    try:
        return _fpdf(body)
    except ImportError:
        return _plain_pdf(body)


def _fpdf(lines: Sequence[str]) -> bytes:
    from fpdf import FPDF  # pylint: disable=import-error,import-outside-toplevel

    document = FPDF()
    document.set_auto_page_break(auto=True, margin=15)
    document.add_page()
    document.set_font("Helvetica", size=10)
    for line in lines:
        document.set_x(document.l_margin)  # fpdf2 leaves x at the right margin
        document.multi_cell(0, 5, _latin(line))
    output = document.output()
    if isinstance(output, str):
        return output.encode("latin-1")
    return bytes(output)


def _plain_pdf(lines: Sequence[str]) -> bytes:
    """A small PDF writer used when fpdf2 is not installed. It is pure Python."""
    chunks = [lines[index : index + 45] for index in range(0, len(lines), 45)] or [[""]]
    objects: List[bytes] = [b"", b"", b""]
    kids: List[str] = []
    for page_lines in chunks:
        content = _stream(page_lines)
        content_id = len(objects) + 1
        page_id = len(objects) + 2
        objects.append(content)
        objects.append(_page_object(page_id, content_id))
        kids.append(f"{page_id} 0 R")
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids_text = " ".join(kids)
    objects[1] = f"<< /Type /Pages /Count {len(chunks)} /Kids [{kids_text}] >>".encode("ascii")
    objects[2] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    return _assemble(objects)


def _page_object(page_id: int, content_id: int) -> bytes:
    del page_id
    body = (
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
    )
    return body.encode("ascii")


def _stream(lines: Sequence[str]) -> bytes:
    commands = ["BT", "/F1 10 Tf", "48 800 Td", "14 TL"]
    for line in lines:
        commands.append(f"({_pdf_text(line)}) Tj")
        commands.append("T*")
    commands.append("ET")
    data = "\n".join(commands).encode("latin-1", errors="replace")
    return (
        b"<< /Length " + str(len(data)).encode("ascii") + b" >>\nstream\n" + data + b"\nendstream"
    )


def _assemble(objects: Sequence[bytes]) -> bytes:
    pieces = [b"%PDF-1.4\n"]
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(sum(len(part) for part in pieces))
        pieces.append(f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    startxref = sum(len(part) for part in pieces)
    xref = [f"xref\n0 {len(objects) + 1}\n".encode("ascii"), b"0000000000 65535 f \n"]
    for offset in offsets[1:]:
        xref.append(f"{offset:010d} 00000 n \n".encode("ascii"))
    pieces.extend(xref)
    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n" f"startxref\n{startxref}\n%%EOF\n"
    )
    pieces.append(trailer.encode("ascii"))
    return b"".join(pieces)


def _pdf_text(value: str) -> str:
    safe = value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return safe.encode("latin-1", errors="replace").decode("latin-1")


def _latin(value: str) -> str:
    return value.encode("latin-1", errors="replace").decode("latin-1")


def _cell(value: object) -> object:
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    return "" if value is None else str(value)


def note_list(year: int, extra: Optional[Sequence[str]] = None) -> List[str]:
    lines = unconfirmed_lines(year)
    for item in extra or []:
        if item and item not in lines:
            lines.append(item)
    return lines


def as_mapping(value: object) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    return {}
