# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Import perpetual-futures CSV exports into draft basis adjustments.

Reads CSV exports from three venues (Aster, Pacifica, Variational) and turns
them into dated US-dollar rows, then into a DRAFT ``adjustments.json`` item for
the Koinly-matching basis.

IMPORTANT: the venue column names in :data:`VENUES` are ASSUMED. No sample
export files were available when this module was written, so every header
alias must be confirmed against the real export headers before use. Keep the
edits confined to the :data:`VENUES` table.

Only real row dates are used. A row with no date of its own, or only a
period-end/month date, is placed on the ``needs_date`` list and is never
lumped into a total.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from datetime import datetime, timedelta, timezone, tzinfo
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .errors import DeskError

# ---------------------------------------------------------------------------
# Venue column table. ASSUMED headers: confirm against real exports.
# Each field maps to a tuple of accepted header names (case-insensitive).
# ---------------------------------------------------------------------------
VENUES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "aster": {
        "time": ("time", "date(utc)", "date"),
        "kind": ("type", "income type"),
        "asset": ("asset", "coin"),
        "amount": ("amount", "income"),
        "txid": ("transaction id", "tranid", "id"),
        "symbol": ("symbol",),
    },
    "pacifica": {
        "time": ("timestamp", "time", "created at"),
        "kind": ("event", "type"),
        "asset": ("asset", "token"),
        "amount": ("pnl", "amount", "amount (usd)"),
        "txid": ("id", "trade id", "tx id", "signature"),
        "symbol": ("market", "symbol"),
    },
    "variational": {
        "time": ("timestamp", "created_at", "time"),
        "kind": ("type", "transfer type", "category"),
        "asset": ("asset", "currency"),
        "amount": ("amount", "amount_usdc", "qty"),
        "txid": ("id", "transaction_id", "tx_hash"),
        "symbol": ("instrument", "market"),
    },
}

REQUIRED_FIELDS: Tuple[str, ...] = ("time", "kind", "amount")

KINDS: Dict[str, str] = {
    "realized_pnl": "realised_pnl",
    "realized pnl": "realised_pnl",
    "realised pnl": "realised_pnl",
    "pnl": "realised_pnl",
    "trade": "realised_pnl",
    "close": "realised_pnl",
    "funding_fee": "funding",
    "funding fee": "funding",
    "funding": "funding",
    "commission": "commission",
    "fee": "commission",
    "trading fee": "commission",
}

SKIP_KINDS = frozenset({"deposit", "withdraw", "withdrawal", "transfer"})


def _london() -> tzinfo:
    """Europe/London, for the UK calendar date of each row (Python 3.9 or later)."""
    try:
        from zoneinfo import ZoneInfo  # pylint: disable=import-outside-toplevel
    except ImportError as exc:  # pragma: no cover - Python 3.7 and 3.8
        raise DeskError("The futures import needs Python 3.9 or later.") from exc
    return ZoneInfo("Europe/London")


_ISO_FULL = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?"
    r"(Z|[+-]\d{2}:?\d{2})?$"
)
_ISO_MONTH = re.compile(r"^\d{4}-\d{2}$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EPOCH = re.compile(r"^\d{10}$|^\d{13}$")


def _norm(name: str) -> str:
    """Normalise a header name for alias matching."""
    return name.strip().lower()


def _find_columns(venue: str, headers: Sequence[str]) -> Dict[str, Optional[str]]:
    """Map each logical field to the actual header name, or ``None``."""
    table = VENUES[venue]
    lookup = {_norm(h): h for h in headers if h is not None}
    found: Dict[str, Optional[str]] = {}
    for field, aliases in table.items():
        found[field] = next((lookup[a] for a in aliases if a in lookup), None)
    return found


def _parse_time(value: str) -> Optional[datetime]:
    """Parse a time value to an aware UTC datetime, or ``None`` if unusable."""
    text = value.strip()
    if not text:
        return None
    if _EPOCH.match(text):
        seconds = int(text) / (1000 if len(text) == 13 else 1)
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    match = _ISO_FULL.match(text)
    if not match:
        return None
    year, month, day, hour, minute = (int(match.group(i)) for i in range(1, 6))
    second = int(match.group(6) or 0)
    micro = int((match.group(7) or "0").ljust(6, "0")[:6])
    tz_text = match.group(8)
    if tz_text and tz_text != "Z":
        sign = 1 if tz_text[0] == "+" else -1
        digits = tz_text[1:].replace(":", "")
        offset = sign * (int(digits[:2]) * 60 + int(digits[2:]))
        tz = timezone.utc if offset == 0 else _fixed_offset(offset)
    else:
        tz = timezone.utc
    try:
        return datetime(year, month, day, hour, minute, second, micro, tzinfo=tz).astimezone(
            timezone.utc
        )
    except ValueError:
        return None


def _fixed_offset(minutes: int) -> timezone:
    """Build a fixed-offset timezone from a signed minute count."""
    return timezone(timedelta(minutes=minutes))


def _needs_date_reason(value: str) -> str:
    """Explain why a time value cannot be used as a real row date."""
    text = value.strip()
    if not text:
        return "empty time"
    if _ISO_MONTH.match(text):
        return "month only (possible period-end lump); confirm the real date"
    if _ISO_DATE.match(text):
        return "date only (possible period-end lump); confirm the real date"
    return "unparseable time"


def _parse_amount(value: str) -> Optional[Decimal]:
    """Parse a US-dollar amount, stripping ``$``, commas and spaces."""
    text = value.strip().replace("$", "").replace(",", "").replace(" ", "")
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def parse(venue: str, text: str) -> Dict[str, Any]:
    """Parse a venue CSV export into dated US-dollar rows and issue lists."""
    if venue not in VENUES:
        known = ", ".join(sorted(VENUES))
        raise DeskError(f"Unknown venue {venue!r}. Known venues: {known}.")

    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames or []
    columns = _find_columns(venue, headers)
    for field in REQUIRED_FIELDS:
        if columns[field] is None:
            expected = ", ".join(VENUES[venue][field])
            raise DeskError(
                f"{venue} export: missing column for {field}. "
                f"Expected one of: {expected}. "
                "Confirm the headers against the venue's export."
            )

    london = _london()
    rows: List[Dict[str, Any]] = []
    needs_date: List[Dict[str, Any]] = []
    unknown_kind: List[Dict[str, Any]] = []
    bad_amount: List[Dict[str, Any]] = []
    skipped = 0
    duplicates = 0
    no_id = 0
    seen: Set[Tuple[str, str]] = set()

    def cell(record: Mapping[str, Any], field: str) -> str:
        name = columns[field]
        if name is None:
            return ""
        return (record.get(name) or "").strip()

    for index, record in enumerate(reader, start=1):
        kind_text = cell(record, "kind").lower()
        if kind_text in SKIP_KINDS:
            skipped += 1
            continue

        when = _parse_time(cell(record, "time"))
        if when is None:
            needs_date.append({"row": index, "reason": _needs_date_reason(cell(record, "time"))})
            continue

        kind = KINDS.get(kind_text)
        if kind is None:
            unknown_kind.append({"row": index, "kind": cell(record, "kind")})
            continue

        amount = _parse_amount(cell(record, "amount"))
        if amount is None:
            bad_amount.append({"row": index})
            continue

        txid = cell(record, "txid")
        if txid:
            key = (venue, txid)
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
        else:
            no_id += 1

        rows.append(
            {
                "row": index,
                "venue": venue,
                "time_utc": when.isoformat(),
                "date": when.astimezone(london).date().isoformat(),
                "kind": kind,
                "asset": cell(record, "asset") or "USD",
                "symbol": cell(record, "symbol"),
                "usd": str(amount),
                "txid": txid,
            }
        )

    return {
        "venue": venue,
        "rows": rows,
        "needs_date": needs_date,
        "unknown_kind": unknown_kind,
        "bad_amount": bad_amount,
        "skipped": skipped,
        "duplicates": duplicates,
        "no_id": no_id,
    }


def to_adjustment(
    parsed: Mapping[str, Any],
    label: str,
    tiles: Sequence[str],
    source: str,
) -> Dict[str, Any]:
    """Build a DRAFT adjustment item, summing rows per UK calendar date."""
    if not tiles:
        raise DeskError(
            "Choose the tiles: which tiles futures count in is a tax treatment Mark decides."
        )

    per_date: Dict[str, Decimal] = {}
    for row in parsed["rows"]:
        date = row["date"]
        per_date[date] = per_date.get(date, Decimal(0)) + Decimal(row["usd"])

    rows = [{"date": date, "usd": str(per_date[date])} for date in sorted(per_date)]
    total = sum(per_date.values(), Decimal(0))

    return {
        "label": label,
        "usd": str(total),
        "tiles": list(tiles),
        "source": source,
        "rows": rows,
        "draft": True,
    }


def _counts(parsed: Mapping[str, Any]) -> Dict[str, int]:
    """Summarise the parse result as counts only (no amounts)."""
    return {
        "rows": len(parsed["rows"]),
        "needs_date": len(parsed["needs_date"]),
        "unknown_kind": len(parsed["unknown_kind"]),
        "bad_amount": len(parsed["bad_amount"]),
        "skipped": int(parsed["skipped"]),
        "duplicates": int(parsed["duplicates"]),
        "no_id": int(parsed["no_id"]),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Command-line entry point: parse a CSV and write a draft adjustment."""
    parser = argparse.ArgumentParser(description="Import a futures CSV as a draft adjustment.")
    parser.add_argument("venue", choices=sorted(VENUES))
    parser.add_argument("csv_path")
    parser.add_argument("--label", required=True)
    parser.add_argument("--tiles", required=True)
    parser.add_argument("--source", default="")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    out_path = Path(args.out)
    if out_path.name == "adjustments.json":
        print("Refusing to write a draft over the live adjustments.json.", file=sys.stderr)
        return 2

    tiles = [tile.strip() for tile in args.tiles.split(",") if tile.strip()]
    text = Path(args.csv_path).read_text(encoding="utf-8")
    parsed = parse(args.venue, text)
    adjustment = to_adjustment(parsed, args.label, tiles, args.source)

    payload = {
        "adjustment": adjustment,
        "needs_date": parsed["needs_date"],
        "unknown_kind": parsed["unknown_kind"],
        "bad_amount": parsed["bad_amount"],
        "counts": _counts(parsed),
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    counts = payload["counts"]
    print(
        "rows={rows} needs_date={needs_date} unknown_kind={unknown_kind} "
        "bad_amount={bad_amount} skipped={skipped} duplicates={duplicates} "
        "no_id={no_id}".format(**counts)
    )

    if parsed["needs_date"] or parsed["unknown_kind"]:
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
