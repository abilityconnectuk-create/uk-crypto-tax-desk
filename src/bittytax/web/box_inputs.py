# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""SA108 box values for Real Time Transaction returns and losses carried forward.

Every value here comes from data the user (Mark) has entered or confirmed. The desk
never guesses whether a return was filed, whether losses are carried forward, or
whether a prior-year loss was claimed.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, List, Mapping

from .errors import DeskError
from .losses import allocate, load_claims, load_opening
from .rules import load_rules, parameter

RTT_FILE = "rtt-returns.json"


def _money(value: str) -> Decimal:
    """Parse a user-entered money string, treating blanks and bad input as zero."""
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _two_dp(value: Decimal) -> str:
    """Format a Decimal to two decimal places."""
    return str(value.quantize(Decimal("0.01")))


def load_rtt(root: Path) -> Dict[str, Dict[str, str]]:
    """The Real Time Transaction store, or an empty mapping when absent or unreadable."""
    try:
        with (root / RTT_FILE).open("r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(year): entry for year, entry in data.items() if isinstance(entry, dict)}


def save_rtt(root: Path, year: str, filed: str, result: str = "", tax_paid: str = "") -> None:
    """Record Mark's Real Time Transaction entry for a tax year, keeping other years."""
    if not (isinstance(year, str) and year.isdigit() and len(year) == 4):
        raise DeskError("The tax year must be four digits, e.g. 2027.")
    if filed not in ("yes", "no"):
        raise DeskError("Choose yes or no. The desk does not decide whether a return was filed.")
    if filed == "yes":
        try:
            result_value = Decimal(result)
        except (InvalidOperation, ValueError):
            raise DeskError("Enter the result as a number, e.g. -120.50.") from None
        try:
            paid_value = Decimal(tax_paid) if tax_paid else Decimal("0")
        except (InvalidOperation, ValueError):
            raise DeskError("Enter the tax paid as a number, e.g. 24.60.") from None
        if paid_value < 0:
            raise DeskError("Tax paid cannot be negative.")
        entry = {"filed": "yes", "result": _two_dp(result_value), "tax_paid": _two_dp(paid_value)}
    else:
        entry = {"filed": "no", "result": "", "tax_paid": ""}
    data = load_rtt(root)
    data[year] = entry
    payload = json.dumps(data, indent=2, sort_keys=True)
    fd = os.open(str(root / RTT_FILE), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload.encode("utf-8"))
    finally:
        os.close(fd)


def rtt_boxes(root: Path, year: int) -> Dict[str, Dict[str, str]]:
    """Return SA108 boxes 13.7 and 13.8 from Mark's Real Time Transaction entry for the year."""
    entry = load_rtt(root).get(str(year))
    if entry is None:
        note = "Awaiting Mark's entry: was a Real Time Transaction return filed for this year?"
        return {"13.7": {"value": "", "note": note}, "13.8": {"value": "", "note": note}}
    if entry.get("filed") != "yes":
        note = "No Real Time Transaction return filed (entered by Mark)."
        return {"13.7": {"value": "", "note": note}, "13.8": {"value": "", "note": note}}
    note = "From the Real Time Transaction return Mark entered."
    return {
        "13.7": {"value": entry.get("result", ""), "note": note},
        "13.8": {"value": entry.get("tax_paid", ""), "note": note},
    }


def loss_boxes(root: Path, year: int, gains: str, losses: str) -> Dict[str, Dict[str, str]]:
    """Return SA108 boxes 45 and 47 from the loss ledger and Mark's confirmed decision."""
    rules = load_rules(year) or {}
    carry = rules.get("loss_carry_forward")
    decided = isinstance(carry, dict) and carry.get("confirmed") is True
    if not decided:
        note = (
            "Awaiting Mark's decision: carrying capital losses forward "
            "(boxes 45 and 47) is not confirmed for this year."
        )
        return {"45": {"value": "", "note": note}, "47": {"value": "", "note": note}}
    opening = load_opening(root)
    brought = (
        _money(opening.get("amount", "")) if opening.get("year") == str(year) else Decimal("0")
    )
    if brought > 0 and load_claims(root).get(str(year - 1)) != "claimed":
        note = (
            f"Awaiting the loss claim: the {year - 2}-{str(year - 1)[-2:]} loss "
            "must be claimed on that year's return first."
        )
        return {"45": {"value": "", "note": note}, "47": {"value": "", "note": note}}
    allowance = _money(parameter(year, "annual_exempt_amount") or "0")
    result = allocate(_money(gains or "0"), _money(losses or "0"), brought, allowance)
    note = "From the loss ledger and Mark's confirmed decision."
    return {
        "45": {"value": _two_dp(result["brought_used"]), "note": note},
        "47": {"value": _two_dp(result["carried"]), "note": note},
    }


def filled_boxes(root: Path, year: int, gains: str, losses: str) -> Dict[str, Dict[str, str]]:
    """Boxes 13.7, 13.8, 45 and 47 together."""
    found = rtt_boxes(root, year)
    found.update(loss_boxes(root, year, gains, losses))
    return found


def apply_filled(boxes: List[Dict[str, str]], filled: Mapping[str, Mapping[str, str]]) -> None:
    """Put the filled values and notes into a list of SA108 boxes in place."""
    for box in boxes:
        item = filled.get(str(box.get("box") or ""))
        if item is not None:
            box["value"] = str(item.get("value") or "")
            box["note"] = str(item.get("note") or "")
