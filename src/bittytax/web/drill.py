# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Drill-down helpers from a tax total to its individual disposals."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Sequence

_CENT = Decimal("0.01")
_ZERO = Decimal("0")


def _parse(text: object) -> Optional[Decimal]:
    """Parse a money string, returning None when empty or unreadable."""
    cleaned = str(text).replace(",", "").replace("£", "").strip()
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _money(text: object) -> Decimal:
    """Parse a money string, treating bad or empty values as zero."""
    value = _parse(text)
    return value if value is not None else _ZERO


def _fmt(value: Decimal) -> str:
    """Format a Decimal to a string with two decimal places."""
    return str(value.quantize(_CENT))


def rule_of(row: Mapping[str, str]) -> str:
    """Return the matching rule or disposal type recorded against a row."""
    return str(row.get("matching_rule") or row.get("disposal_type") or "Unknown")


def by_asset(rows: Sequence[Mapping[str, str]]) -> List[Dict[str, Any]]:
    """Aggregate disposal rows per asset with totals and distinct rules."""
    assets: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        name = str(row["asset"])
        info = assets.setdefault(
            name,
            {
                "count": 0,
                "proceeds": _ZERO,
                "cost": _ZERO,
                "gain": _ZERO,
                "gains": _ZERO,
                "losses": _ZERO,
                "rules": set(),
            },
        )
        gain = _money(row.get("gain", ""))
        info["count"] += 1
        info["proceeds"] += _money(row.get("proceeds", ""))
        info["cost"] += _money(row.get("cost", ""))
        info["gain"] += gain
        if gain >= 0:
            info["gains"] += gain
        else:
            info["losses"] -= gain
        info["rules"].add(rule_of(row))
    return [
        {
            "asset": name,
            "count": assets[name]["count"],
            "proceeds": _fmt(assets[name]["proceeds"]),
            "cost": _fmt(assets[name]["cost"]),
            "gain": _fmt(assets[name]["gain"]),
            "gains": _fmt(assets[name]["gains"]),
            "losses": _fmt(assets[name]["losses"]),
            "rules": sorted(assets[name]["rules"]),
        }
        for name in sorted(assets)
    ]


def asset_rows(rows: Sequence[Mapping[str, str]], asset: str) -> List[Dict[str, str]]:
    """Return one asset's rows sorted by date then gain, each with a rule key."""
    picked = [dict(row) for row in rows if row["asset"] == asset]
    picked.sort(key=lambda row: (row["date"], _money(row.get("gain", ""))))
    for row in picked:
        row["rule"] = rule_of(row)
    return picked


def by_rule(rows: Sequence[Mapping[str, str]]) -> List[Dict[str, Any]]:
    """Aggregate disposal rows per matching rule, sorted by rule name."""
    totals: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        name = rule_of(row)
        entry = totals.setdefault(name, {"count": 0, "gain": _ZERO})
        entry["count"] += 1
        entry["gain"] += _money(row.get("gain", ""))
    return [
        {"rule": name, "count": totals[name]["count"], "gain": _fmt(totals[name]["gain"])}
        for name in sorted(totals)
    ]


def check_total(rows: Sequence[Mapping[str, str]], expected: str) -> Dict[str, str]:
    """Compare the summed gains of the rows against an expected total."""
    total = _ZERO
    for row in rows:
        total += _money(row.get("gain", ""))
    expected_value = _parse(expected)
    difference = _fmt(total - expected_value) if expected_value is not None else ""
    return {"sum": _fmt(total), "expected": expected, "difference": difference}
