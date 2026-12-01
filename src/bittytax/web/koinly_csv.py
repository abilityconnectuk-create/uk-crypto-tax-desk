# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Read a Koinly report CSV that starts with a title line.

Exports such as the capital gains, income, other gains and expenses reports
put a title on the first line, then a blank line, then the column names.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Dict, List, Optional, Sequence

_HEADER_NAMES = {
    "date",
    "date sold",
    "date acquired",
    "datetime",
    "asset",
    "currency",
    "currency name",
    "sent currency",
    "received currency",
    "type",
    "tag",
    "label",
    "amount",
    "quantity",
    "sent amount",
    "received amount",
    "cost",
    "cost basis",
    "sent cost basis",
    "received cost basis",
    "proceeds",
    "gain",
    "value",
    "net value",
    "description",
    "note",
    "box",
    "box number",
    "wallet",
    "sending wallet",
    "receiving wallet",
    "holding period",
    "rate",
    "fx rate",
    "gbp rate",
    "reviewed",
    "status",
}


def report_body(text: str) -> str:
    """The CSV from the real header row, with a leading byte-order mark removed.

    A file that already starts on the header is returned unchanged, apart from
    that mark. A title and any blank lines before the header are left out.
    """
    cleaned = text.lstrip("\ufeff")
    if not cleaned.strip():
        return ""
    try:
        rows = list(csv.reader(io.StringIO(cleaned)))
    except csv.Error:
        return cleaned
    header_at = _header_at(rows)
    if header_at in (None, 0):
        return cleaned
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(rows[header_at:])
    return buffer.getvalue()


def read_report_rows(text: str) -> List[Dict[str, str]]:
    """One dict per data row. Column names are the header, not the title."""
    reader = csv.DictReader(io.StringIO(report_body(text)))
    if not reader.fieldnames:
        return []
    rows = []
    for raw in reader:
        packed = {}
        for key, value in raw.items():
            if key is None:
                continue
            packed[canon(key)] = "" if value is None else value.strip()
        if any(packed.values()):
            rows.append(packed)
    return rows


def canon(name: str) -> str:
    """A column name without the currency in brackets.

    A Koinly "Gain / loss" column, with or without spaces around the slash, is read as "gain".
    """
    text = name.strip().lstrip("\ufeff").casefold()
    text = re.sub(r"\s*\([a-z]{3}\)", "", text)
    text = " ".join(text.split())
    if re.fullmatch(r"gain ?/ ?loss", text):
        return "gain"
    return text


def _header_at(rows: Sequence[Sequence[str]]) -> Optional[int]:
    for index, raw in enumerate(rows):
        if _is_header(raw):
            return index
    return None


def _is_header(raw: Sequence[str]) -> bool:
    names = {canon(cell) for cell in raw if cell.strip()}
    if names & _HEADER_NAMES:
        return True
    return any(name.startswith("date ") for name in names)
