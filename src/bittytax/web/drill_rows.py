# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Drill-down rows for a Koinly-matching year, built the same way as the capital gains tile.

Each Koinly capital gains row is one line, and so is each dated row of an adjustment that
counts towards capital gains (or the adjustment itself when it has one date or none). The
exact pounds are kept beside the pence shown, so the page can show that the lines add to
the tile and how much of any difference is rounding.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Mapping, Sequence

from .boe_daily import DailyRates
from .koinly_mirror import adjustment_amount, buyback, cost_gbp, dec, gain_gbp

_PENCE = Decimal("0.01")
_DATED = "Dated row of an adjustment"
_APPROX = "Approximate: period-end date, not the row's own date"
_UNDATED = "No date: converted at the indicative rate"


def _gbp(value: Decimal) -> str:
    return str(value.quantize(_PENCE))


def mirror_rows(
    gains: Sequence[Mapping[str, str]],
    adjustments: Sequence[Mapping[str, Any]],
    rates: DailyRates,
) -> List[Dict[str, str]]:
    """Every line behind the capital gains tile, disposals first, then adjustments."""
    found: List[Dict[str, str]] = []
    for row in gains:
        sold = str(row.get("Date Sold") or "")
        exact = gain_gbp(row, rates)
        note = str(row.get("Notes") or "")
        found.append(
            {
                "kind": "disposal",
                "date": sold[:10],
                "asset": str(row.get("Asset") or ""),
                "quantity": str(row.get("Amount") or ""),
                "proceeds": _gbp(rates.convert(dec(row.get("Proceeds (USD)")), sold)),
                "cost": _gbp(cost_gbp(row, rates)),
                "gain": _gbp(exact),
                "exact": str(exact),
                "matching_rule": note or "Koinly",
                "note": "30-day match: cost at the buy-back date rate" if buyback(row) else "",
            }
        )
    for item in adjustments:
        if "capital_gains" not in (item.get("tiles") or ()):
            continue
        found.extend(_adjustment_rows(item, rates))
    return found


def _adjustment_rows(item: Mapping[str, Any], rates: DailyRates) -> List[Dict[str, str]]:
    label = str(item.get("label") or "Adjustment")
    dated = [row for row in item.get("rows") or () if isinstance(row, dict)]
    if dated:
        lines = []
        for row in dated:
            exact = rates.convert_row(label, row)
            note = _APPROX if row.get("approximate") else _DATED
            lines.append(_line(str(row.get("date") or "")[:10], label, exact, note))
        return lines
    if item.get("date"):
        exact = adjustment_amount(item, rates)
        return [_line(str(item.get("date"))[:10], label, exact, "Adjustment")]
    return [_line("", label, adjustment_amount(item, rates), _UNDATED)]


def _line(day: str, label: str, exact: Decimal, note: str) -> Dict[str, str]:
    return {
        "kind": "adjustment",
        "date": day,
        "asset": label,
        "quantity": "",
        "proceeds": "",
        "cost": "",
        "gain": _gbp(exact),
        "exact": str(exact),
        "matching_rule": "Adjustment",
        "note": note,
    }
