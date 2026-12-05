# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tax estimate and rate split on the Koinly-matching figures (2024-25 and 2025-26).

The arithmetic is the desk engine's own: this year's losses, then the annual exempt amount, go
against gains on or after the split date first. The rates, allowance and split date come from
``config/rules/<year>.yaml``; nothing is assumed when a value is missing. No rate band is chosen:
both the basic-rate and the higher-rate figure are shown, as on the desk engine.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .koinly_mirror import dec, gain_gbp
from .rules import parameter

LABEL = "Estimate on the Koinly-matching figures"
_PENCE = Decimal("0.01")


def _param(year: int, name: str) -> Optional[Decimal]:
    try:
        text = parameter(year, name)
        return Decimal(text) if text else None
    except InvalidOperation:
        return None


def _split(year: int) -> Optional[date]:
    text = parameter(year, "split_date")
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def _side(
    taxable: Decimal, allowance_used: Decimal, basic: Decimal, higher: Decimal
) -> Dict[str, str]:
    taxable = max(taxable, Decimal(0))
    return {
        "taxable_gain": _money(taxable),
        "allowance_used": _money(allowance_used),
        "cgt_basic": _money(taxable * basic / 100),
        "cgt_higher": _money(taxable * higher / 100),
        "basic_rate": f"{basic.normalize():f}%",
        "higher_rate": f"{higher.normalize():f}%",
    }


def _money(value: Decimal) -> str:
    return f"{value.quantize(_PENCE)}"


def estimate(
    year: int,
    gains: Sequence[Tuple[str, Decimal]],
    undated: Sequence[str] = (),
    net: Optional[Decimal] = None,
) -> Dict[str, Any]:
    """The estimate for one year from dated gains in pounds (``(YYYY-MM-DD..., gain)``).

    ``undated`` names any capital adjustment with no date. In a year with a split date such an
    amount cannot be placed, so the estimate is not given rather than guessed.
    ``net`` is the year's net capital gain when known (the tile total, before rounding).
    Returns ``{}`` when the rules file lacks a rate or the allowance.
    """
    allowance = _param(year, "annual_exempt_amount")
    basic = _param(year, "basic_rate")
    higher = _param(year, "higher_rate")
    if allowance is None or basic is None or higher is None:
        return {}
    split = _split(year)
    notes = [
        f"{LABEL}. Rates and allowance from the {year - 1}-{str(year)[-2:]} rules file. "
        "Both rates are shown; the desk does not know your rate band."
    ]
    if split is None:
        if net is None:
            net = sum((gain for _day, gain in gains), Decimal(0))
        used = min(allowance, max(net, Decimal(0)))
        return {
            "label": LABEL,
            "before": _side(net - used, used, basic, higher),
            "after": None,
            "allowance": _money(allowance),
            "notes": notes,
        }
    basic_after = _param(year, "basic_rate_after_split")
    higher_after = _param(year, "higher_rate_after_split")
    if basic_after is None or higher_after is None:
        return {}
    if undated:
        return {
            "label": LABEL,
            "unavailable": (
                "Not shown: these adjustments have no date, so they cannot be placed either "
                f"side of {split.isoformat()}: {', '.join(undated)}."
            ),
            "notes": notes,
        }
    sides = _split_totals(gains, split)
    found = _split_estimate(sides, allowance, (basic, higher), (basic_after, higher_after), notes)
    found["split_label"] = f"{split.day} {split.strftime('%B %Y')}"
    return found


def _split_totals(gains: Sequence[Tuple[str, Decimal]], split: date) -> Dict[str, Decimal]:
    totals = {"gains_before": Decimal(0), "gains_after": Decimal(0), "losses": Decimal(0)}
    for day, gain in gains:
        if gain < 0:
            totals["losses"] += -gain
        elif str(day)[:10] < split.isoformat():
            totals["gains_before"] += gain
        else:
            totals["gains_after"] += gain
    return totals


def _split_estimate(
    sides: Mapping[str, Decimal],
    allowance: Decimal,
    before_rates: Tuple[Decimal, Decimal],
    after_rates: Tuple[Decimal, Decimal],
    notes: List[str],
) -> Dict[str, Any]:
    losses = sides["losses"]
    used_after = min(losses, sides["gains_after"])
    after_left = sides["gains_after"] - used_after
    before_left = sides["gains_before"] - min(losses - used_after, sides["gains_before"])
    allowance_after = min(allowance, after_left)
    allowance_before = min(allowance - allowance_after, before_left)
    return {
        "label": LABEL,
        "before": _side(before_left - allowance_before, allowance_before, *before_rates),
        "after": _side(after_left - allowance_after, allowance_after, *after_rates),
        "allowance": _money(allowance),
        "notes": notes,
    }


def mirror_gains(
    gains: Sequence[Mapping[str, str]], adjustments: Sequence[Mapping[str, Any]], rates: Any
) -> Tuple[List[Tuple[str, Decimal]], List[str]]:
    """Dated gains in pounds, before rounding, from the Koinly rows and capital adjustments."""
    found: List[Tuple[str, Decimal]] = [
        (str(row.get("Date Sold") or ""), gain_gbp(row, rates)) for row in gains
    ]
    undated: List[str] = []
    for item in adjustments:
        if "capital_gains" not in [str(key) for key in item.get("tiles") or ()]:
            continue
        label = str(item.get("label") or "")
        rows = [row for row in item.get("rows") or () if isinstance(row, dict)]
        if rows:
            found.extend(
                (str(row.get("date") or ""), rates.convert_row(label, row)) for row in rows
            )
        elif item.get("date"):
            found.append(
                (str(item["date"]), rates.convert(dec(item.get("usd")), str(item["date"])))
            )
        else:
            undated.append(label)
    return found, undated
