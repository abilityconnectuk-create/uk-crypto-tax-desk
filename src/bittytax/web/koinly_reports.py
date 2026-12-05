# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Koinly-matching outputs for 2024-25 and 2025-26: downloads, SA108 boxes and the pack.

Every figure here comes from the Koinly export pack in ``koinly-mirror/<year label>`` plus
``adjustments.json``. US dollars are converted to pounds at the one indicative rate in
``bridge-reference.json``, the same basis as the Koinly-matching tax-year tiles. Nothing here
changes a desk record. Without the pack or the rate, the desk engine is used as before.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .koinly_mirror import (
    COST_TAGS,
    GIFT_TAGS,
    INCOME_TAGS,
    dec,
    enabled,
    load_pack,
    mirror_tiles,
    reference_rate,
)

LABEL = "Koinly-matching (from Koinly exports), not the desk engine"
ENGINE = "Desk engine, not Koinly-matching: the Koinly exports have no report for this."
_PENCE = Decimal("0.01")
_BOX_LABELS = {
    "13.1": "Number of disposals",
    "13.2": "Disposal proceeds",
    "13.3": "Allowable costs",
    "13.4": "Gains",
    "13.5": "Losses",
}
NOT_FILLED = {
    "13.7": "Not filled: the Koinly exports hold no Real Time Transaction return.",
    "13.8": "Not filled: the Koinly exports hold no Real Time Transaction return.",
    "45": "Not filled: losses brought forward are not in the Koinly exports.",
    "47": "Not filled: losses carried forward are not in the Koinly exports.",
    "53": "Not filled: the Koinly exports do not say whether a value was estimated.",
}
BOX_18 = "Not filled: the Koinly exports do not separate expenses against income."


def year_label(year: int) -> str:
    """2026 -> '2025-26'."""
    return f"{year - 1}-{str(year)[-2:]}"


def mirror_data(root: Path, year: int) -> Optional[Dict[str, Any]]:
    """Koinly rows for a whole mirror tax year, in pounds, or None to keep the desk engine."""
    if not enabled(year):
        return None
    label = year_label(year)
    pack = load_pack(root, label)
    rate = reference_rate(root, label)
    if pack is None or rate is None:
        return None
    adjustments = list(pack["adjustments"])
    tiles = mirror_tiles(pack["history"], pack["gains"], pack["income"], adjustments)
    disposals = [_disposal(row, rate) for row in pack["gains"]]
    return {
        "label": label,
        "rate": rate,
        "disposals": disposals,
        "income": _income(pack, rate),
        "other": [_other(row, rate) for row in pack["gains"] if _external(row)],
        "gifts": _gifts(pack["history"], rate),
        "costs": _costs(pack["history"], rate),
        "adjustments": [
            {
                "label": str(item.get("label") or ""),
                "usd": dec(item.get("usd")),
                "gbp": _gbp(dec(item.get("usd")) * rate),
                "tiles": [str(key) for key in item.get("tiles") or ()],
                "source": str(item.get("source") or ""),
            }
            for item in adjustments
        ],
        "boxes": sa108_boxes(pack["gains"], adjustments, rate),
        "tiles_usd": tiles,
        "method": method_text(label, rate),
        "notes": notes(label, rate, adjustments),
    }


def sa108_boxes(
    gains: Sequence[Mapping[str, str]], adjustments: Sequence[Mapping[str, Any]], rate: Decimal
) -> Dict[str, str]:
    """Boxes 13.1 to 13.5 from the Koinly capital gains rows, in pounds.

    A disposal is one sale time, asset and wallet; its Koinly rows are netted before box 13.4
    or 13.5. A net negative adjustment adds to losses and a positive one to gains. Proceeds,
    costs and the count come from the rows only, since an adjustment has no proceeds or cost.
    """
    groups: Dict[Tuple[str, str, str], Decimal] = {}
    proceeds = Decimal(0)
    costs = Decimal(0)
    for row in gains:
        key = (
            str(row.get("Date Sold") or ""),
            str(row.get("Asset") or ""),
            str(row.get("Wallet Name") or ""),
        )
        groups[key] = groups.get(key, Decimal(0)) + dec(row.get("Gain / loss"))
        proceeds += dec(row.get("Proceeds (USD)"))
        costs += dec(row.get("Cost (USD)"))
    gains_usd = sum((net for net in groups.values() if net > 0), Decimal(0))
    losses_usd = sum((-net for net in groups.values() if net < 0), Decimal(0))
    for item in adjustments:
        if "capital_gains" not in (item.get("tiles") or ()):
            continue
        amount = dec(item.get("usd"))
        if amount >= 0:
            gains_usd += amount
        else:
            losses_usd += -amount
    return {
        "13.1": str(len(groups)),
        "13.2": _gbp(proceeds * rate),
        "13.3": _gbp(costs * rate),
        "13.4": _gbp(gains_usd * rate),
        "13.5": _gbp(losses_usd * rate),
    }


def sa108_totals(mirror: Mapping[str, Any]) -> List[Tuple[str, str, str]]:
    """The (box, label, amount) lines the downloads use."""
    boxes = mirror["boxes"]
    return [(box, label, boxes[box]) for box, label in _BOX_LABELS.items()]


def apply_boxes(view: Optional[Dict[str, Any]], mirror: Mapping[str, Any]) -> None:
    """Put the Koinly-matching values into an SA108 view in place.

    Boxes 13.1 to 13.5 and 54 come from the Koinly exports. Boxes the exports cannot fill
    honestly are blanked with a note. Box 13.6 (the claim code) stays as the desk set it.
    """
    if not view:
        return
    for box in view.get("boxes") or []:
        number = str(box.get("box") or "")
        if number in mirror["boxes"]:
            box["value"] = mirror["boxes"][number]
            box["note"] = LABEL
        elif number in NOT_FILLED:
            box["value"] = ""
            box["note"] = NOT_FILLED[number]
        elif number == "54":
            box["value"] = mirror["method"]
            box["note"] = LABEL
        elif number == "13.6":
            box["note"] = (
                str(box.get("note") or "") + " Desk engine, not Koinly-matching."
            ).strip()
    view["banner"] = f"{view.get('banner') or ''} {LABEL}.".strip()


def summary(mirror: Mapping[str, Any]) -> Dict[str, str]:
    """The report summary fields the pack narrative and cover read."""
    boxes = mirror["boxes"]
    return {
        "disposals": boxes["13.1"],
        "proceeds": boxes["13.2"],
        "allowable_costs": boxes["13.3"],
        "total_gain": boxes["13.4"],
        "losses": boxes["13.5"],
    }


def tile_gbp(mirror: Mapping[str, Any], key: str) -> str:
    """A tile total in pounds, from the Koinly US dollars before rounding, as on the tile."""
    return _gbp(mirror["tiles_usd"][key] * mirror["rate"])


def income_total(mirror: Mapping[str, Any]) -> str:
    return tile_gbp(mirror, "income")


def method_text(label: str, rate: Decimal) -> str:
    return (
        f"{LABEL}. Koinly's US dollar figures for {label}, converted to pounds at one"
        f" indicative rate of \u00a3{rate} per US$1 for the year. This is not the Bank of"
        " England daily rate on each transaction date that the desk engine uses."
    )


def notes(label: str, rate: Decimal, adjustments: Sequence[Mapping[str, Any]]) -> List[str]:
    lines = [
        f"{LABEL}.",
        f"Koinly US$ converted at \u00a3{rate} per US$1 for {label}, indicative.",
        "As in Koinly, capital gains include its external (other) gains.",
    ]
    if adjustments:
        lines.append(
            "Includes changes made in Koinly after the export, from adjustments.json: "
            + "; ".join(str(item.get("label") or "") for item in adjustments)
            + "."
        )
    return lines


def capital_table(mirror: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = [
        "date_sold",
        "asset",
        "quantity",
        "proceeds",
        "cost",
        "gain",
        "proceeds_usd",
        "cost_usd",
        "gain_usd",
        "koinly_note",
        "wallet",
        "box",
        "box_amount",
    ]
    rows = [
        [
            row["date_iso"],
            row["asset"],
            row["quantity"],
            row["proceeds"],
            row["cost"],
            row["gain"],
            row["proceeds_usd"],
            row["cost_usd"],
            row["gain_usd"],
            row["koinly_note"],
            row["wallet"],
            "",
            "",
        ]
        for row in mirror["disposals"]
    ]
    for item in mirror["adjustments"]:
        if "capital_gains" in item["tiles"]:
            usd = _plain(item["usd"])
            rows.append(
                ["adjustment", "", "", "", "", item["gbp"], "", "", usd, item["label"], "", "", ""]
            )
    for box, label, amount in sa108_totals(mirror):
        rows.append(["total", label] + [""] * 9 + [box, amount])
    return headers, rows, list(mirror["notes"])


def income_table(mirror: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["date", "asset", "type", "amount", "amount_usd", "tr3_box", "description", "wallet"]
    rows = [
        [
            row["date"],
            row["asset"],
            row["category"],
            row["amount"],
            row["amount_usd"],
            "17",
            row["description"],
            row["wallet"],
        ]
        for row in mirror["income"]
    ]
    rows.append(["total", "", "", income_total(mirror), "", "17", "Box 17 income", ""])
    rows.append(["total", "", "", "", "", "18", BOX_18, ""])
    rows.append(["total", "", "", "", "", "21", "Cryptoasset miscellaneous income", ""])
    return headers, rows, list(mirror["notes"]) + ["Income is SA100 TR3, not SA108."]


def other_table(mirror: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["date", "asset", "kind", "amount", "capital_gains", "note"]
    rows = [
        [row["date"], row["asset"], row["kind"], row["amount"], "yes", "Included, as in Koinly."]
        for row in mirror["other"]
    ]
    for item in mirror["adjustments"]:
        if "other_gains" in item["tiles"]:
            rows.append(["adjustment", "", item["label"], item["gbp"], "yes", item["source"]])
    rows.append(["total", "", "", tile_gbp(mirror, "other_gains"), "yes", "Other gains tile"])
    return headers, rows, list(mirror["notes"])


def gifts_table(mirror: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["date", "asset", "kind", "value", "value_usd", "wallet", "note"]
    rows = [list(row) for row in mirror["gifts"]]
    rows.append(["total", "", "", tile_gbp(mirror, "gifts"), "", "", "Gifts tile"])
    return headers, rows, list(mirror["notes"])


def costs_table(mirror: Mapping[str, Any]) -> Tuple[List[str], List[List[str]], List[str]]:
    headers = ["date", "asset", "wallet", "amount", "amount_usd", "note"]
    rows = [list(row) for row in mirror["costs"]]
    rows.append(["total", "", "", tile_gbp(mirror, "costs"), "", "Costs tile"])
    return headers, rows, list(mirror["notes"])


def income_lines(mirror: Mapping[str, Any]) -> List[Dict[str, str]]:
    """Income lines in the shape the complete report and HMRC summary read."""
    return [
        {
            "date": row["date"],
            "asset": row["asset"],
            "amount": row["amount"],
            "category": row["category"],
            "expenses": "",
        }
        for row in mirror["income"]
    ]


def hmrc_lines(mirror: Mapping[str, Any], banner: Sequence[str]) -> List[str]:
    lines = (
        list(banner)
        + list(mirror["notes"])
        + [
            "HMRC summary. SA108 and TR3.",
            "Row values are rounded to the penny; totals come from the unrounded Koinly figures.",
        ]
    )
    for box, label, amount in sa108_totals(mirror):
        lines.append(f"SA108 box {box} {label}: {amount}")
    for box in ("13.7", "13.8", "45", "47", "53"):
        lines.append(f"SA108 box {box}: {NOT_FILLED[box]}")
    lines.append(f"SA108 box 54: {mirror['method']}")
    lines.append(f"TR3 box 17 income: {income_total(mirror)}")
    lines.append(f"TR3 box 18 expenses: {BOX_18}")
    lines.append("TR3 box 21: Cryptoasset miscellaneous income")
    lines.append("Allowance elected: no. Mark to decide. Unconfirmed.")
    return lines


def _disposal(row: Mapping[str, str], rate: Decimal) -> Dict[str, str]:
    proceeds = dec(row.get("Proceeds (USD)"))
    cost = dec(row.get("Cost (USD)"))
    gain = dec(row.get("Gain / loss"))
    note = str(row.get("Notes") or "")
    sold = str(row.get("Date Sold") or "")
    return {
        "date_iso": sold,
        "date": sold[:10],
        "asset": str(row.get("Asset") or ""),
        "quantity": str(row.get("Amount") or ""),
        "proceeds": _gbp(proceeds * rate),
        "cost": _gbp(cost * rate),
        "fees": "0.00",
        "gain": _gbp(gain * rate),
        "proceeds_usd": _plain(proceeds),
        "cost_usd": _plain(cost),
        "gain_usd": _plain(gain),
        "matching_rule": note or "Koinly",
        "disposal_type": note or "Koinly",
        "koinly_note": note,
        "wallet": str(row.get("Wallet Name") or ""),
        "date_acquired": str(row.get("Date Acquired") or ""),
    }


def _income(pack: Mapping[str, Any], rate: Decimal) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    if pack["income"] is not None:
        for row in pack["income"]:
            value = dec(row.get("Value (USD)"))
            rows.append(
                {
                    "date": str(row.get("Date") or ""),
                    "asset": str(row.get("Asset") or ""),
                    "category": str(row.get("Type") or ""),
                    "amount": _gbp(value * rate),
                    "amount_usd": _plain(value),
                    "description": str(row.get("Description") or ""),
                    "wallet": str(row.get("Wallet Name") or ""),
                }
            )
        return rows
    for row in pack["history"]:
        tag = str(row.get("Tag") or "").strip()
        if tag.casefold() not in INCOME_TAGS:
            continue
        value = dec(row.get("Net Value (USD)"))
        rows.append(
            {
                "date": str(row.get("Date") or ""),
                "asset": str(row.get("Received Currency") or ""),
                "category": tag,
                "amount": _gbp(value * rate),
                "amount_usd": _plain(value),
                "description": str(row.get("Description") or ""),
                "wallet": str(row.get("Receiving Wallet") or ""),
            }
        )
    return rows


def _external(row: Mapping[str, str]) -> bool:
    return "external gain" in str(row.get("Notes") or "").casefold()


def _other(row: Mapping[str, str], rate: Decimal) -> Dict[str, str]:
    return {
        "date": str(row.get("Date Sold") or ""),
        "asset": str(row.get("Asset") or ""),
        "kind": "Koinly external gain",
        "amount": _gbp(dec(row.get("Gain / loss")) * rate),
    }


def _gifts(history: Sequence[Mapping[str, str]], rate: Decimal) -> List[List[str]]:
    rows = []
    for row in history:
        tag = str(row.get("Tag") or "").strip()
        if tag.casefold() not in GIFT_TAGS:
            continue
        value = dec(row.get("Net Value (USD)"))
        rows.append(
            [
                str(row.get("Date") or ""),
                str(row.get("Sent Currency") or ""),
                tag.casefold(),
                _gbp(value * rate),
                _plain(value),
                str(row.get("Sending Wallet") or ""),
                str(row.get("Description") or ""),
            ]
        )
    return rows


def _costs(history: Sequence[Mapping[str, str]], rate: Decimal) -> List[List[str]]:
    rows = []
    for row in history:
        tag = str(row.get("Tag") or "").strip()
        wallet = str(row.get("Sending Wallet") or "")
        if tag.casefold() in COST_TAGS:
            value = dec(row.get("Net Value (USD)"))
            rows.append(
                [
                    str(row.get("Date") or ""),
                    str(row.get("Sent Currency") or ""),
                    wallet,
                    _gbp(value * rate),
                    _plain(value),
                    tag,
                ]
            )
        if str(row.get("Type") or "").strip().casefold() == "transfer":
            fee = dec(row.get("Fee Value (USD)"))
            if fee:
                rows.append(
                    [
                        str(row.get("Date") or ""),
                        str(row.get("Fee Currency") or ""),
                        wallet,
                        _gbp(fee * rate),
                        _plain(fee),
                        "Fee on a transfer",
                    ]
                )
    return rows


def _gbp(value: Decimal) -> str:
    return f"{value.quantize(_PENCE)}"


def _plain(value: Decimal) -> str:
    return f"{value.quantize(_PENCE)}"
