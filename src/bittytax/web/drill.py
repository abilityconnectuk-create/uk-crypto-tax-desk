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


def pennies(value: Decimal) -> str:
    """A pounds amount to the penny for display, with no exponent and no minus zero."""
    rounded = value.quantize(_CENT)
    return str(rounded if rounded != 0 else _ZERO.quantize(_CENT))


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


def reconcile(rows: Sequence[Mapping[str, str]], shown: str, exact: str = "") -> Dict[str, str]:
    """Say exactly how the lines meet the capital gains total.

    ``shown`` is the total in pence as the report shows it, ``exact`` the exact total.
    Each line keeps its exact pounds in its ``exact`` field. The difference between the pence lines
    and the shown total is the sum of rounding each line, rounding the total, and anything else.
    The three parts are shown to the penny; the ``*_exact`` keys keep the exact values.
    """
    lines = sum((_money(row.get("gain", "")) for row in rows), _ZERO)
    line_sum = sum((_money(row.get("exact", row.get("gain", ""))) for row in rows), _ZERO)
    total = _money(shown)
    whole = _parse(exact) if exact else total
    whole = total if whole is None else whole
    return {
        "lines": _fmt(lines),
        "shown": _fmt(total),
        "difference": _fmt(lines - total),
        "line_rounding": pennies(lines - line_sum),
        "total_rounding": pennies(whole - total),
        "unexplained": pennies(line_sum - whole),
        "line_rounding_exact": str(lines - line_sum),
        "total_rounding_exact": str(whole - total),
        "unexplained_exact": str(line_sum - whole),
        "count": str(len(rows)),
        "adjustments": str(sum(1 for row in rows if row.get("kind") == "adjustment")),
    }
