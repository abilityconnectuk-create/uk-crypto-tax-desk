# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Koinly-matching outputs for 2024-25 and 2025-26: downloads, SA108 boxes and the pack.

Every figure here comes from the Koinly export pack in ``koinly-mirror/<year label>`` plus
``adjustments.json``. Each row's US dollars are converted to pounds at the Bank of England
daily rate (XUDLUSS) for that row's date, then summed, the same basis as the Koinly-matching
tax-year tiles. The one-rate-per-year figure in ``bridge-reference.json`` is only a cross-check.
Nothing here changes a desk record. Without the pack or a rates file, the desk engine is used.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .boe_daily import DailyRates, load_rates
from .box_inputs import filled_boxes
from .drill_rows import mirror_rows
from .koinly_mirror import (
    BUYBACK_TEXT,
    COST_TAGS,
    GIFT_TAGS,
    INCOME_TAGS,
    adjustment_amount,
    approximate_text,
    cost_gbp,
    dec,
    enabled,
    gain_gbp,
    load_pack,
    mirror_tiles,
    reference_rate,
)
from .mirror_estimate import estimate, mirror_gains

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
    table, source = load_rates(root)
    if pack is None or not table:
        return None
    rate = reference_rate(root, label)

    def fresh() -> DailyRates:
        return DailyRates(table, rate)

    adjustments = list(pack["adjustments"])
    args = (pack["history"], pack["gains"], pack["income"], adjustments)
    tiles = mirror_tiles(*args)
    totals = fresh()
    tiles_gbp = mirror_tiles(*args, rates=totals)
    daily = fresh()
    return {
        "label": label,
        "rate": rate,
        "rates_source": source,
        "rates_report": totals.report(),
        "disposals": [_disposal(row, daily) for row in pack["gains"]],
        "income": _income(pack, daily),
        "other": [_other(row, daily) for row in pack["gains"] if _external(row)],
        "gifts": _gifts(pack["history"], daily),
        "costs": _costs(pack["history"], daily),
        "adjustments": [
            {
                "label": str(item.get("label") or ""),
                "usd": dec(item.get("usd")),
                "gbp": _gbp(adjustment_amount(item, fresh())),
                "tiles": [str(key) for key in item.get("tiles") or ()],
                "source": str(item.get("source") or ""),
            }
            for item in adjustments
        ],
        "boxes": sa108_boxes(pack["gains"], adjustments, fresh()),
        "tiles_usd": tiles,
        "tiles_gbp": tiles_gbp,
        "drill": mirror_rows(pack["gains"], adjustments, fresh()),
        "capital_exact": str(tiles_gbp["capital_gains"]),
        "tiles_indicative": {key: value * rate for key, value in tiles.items()} if rate else None,
        "method": method_text(label, rate),
        "notes": notes(label, adjustments, totals.report(), tiles, rate),
        "estimate": _estimate(year, pack["gains"], adjustments, tiles_gbp, fresh()),
        "filled": filled_boxes(root, year, *_gains_losses(pack["gains"], adjustments, fresh())),
    }


def _gains_losses(
    gains: Sequence[Mapping[str, str]], adjustments: Sequence[Mapping[str, Any]], rates: DailyRates
) -> Tuple[str, str]:
    boxes = sa108_boxes(gains, adjustments, rates)
    return boxes.get("13.4", ""), boxes.get("13.5", "")


def _estimate(
    year: int,
    gains: Sequence[Mapping[str, str]],
    adjustments: Sequence[Mapping[str, Any]],
    tiles_gbp: Mapping[str, Decimal],
    rates: DailyRates,
) -> Dict[str, Any]:
    dated, undated = mirror_gains(gains, adjustments, rates)
    return estimate(year, dated, undated, net=tiles_gbp.get("capital_gains"))


def sa108_boxes(
    gains: Sequence[Mapping[str, str]], adjustments: Sequence[Mapping[str, Any]], rates: DailyRates
) -> Dict[str, str]:
    """Boxes 13.1 to 13.5 from the Koinly capital gains rows, in pounds.

    Each row is converted at the Bank of England rate for its sale date, then summed. On a
    30-day match the cost uses the buy-back date (Improvement on Koinly decided by Mark).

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
        day = row.get("Date Sold")
        groups[key] = groups.get(key, Decimal(0)) + gain_gbp(row, rates)
        proceeds += rates.convert(dec(row.get("Proceeds (USD)")), str(day or ""))
        costs += cost_gbp(row, rates)
    gains_gbp = sum((net for net in groups.values() if net > 0), Decimal(0))
    losses_gbp = sum((-net for net in groups.values() if net < 0), Decimal(0))
    for item in adjustments:
        if "capital_gains" not in (item.get("tiles") or ()):
            continue
        amount = adjustment_amount(item, rates)
        if amount >= 0:
            gains_gbp += amount
        else:
            losses_gbp += -amount
    return {
        "13.1": str(len(groups)),
        "13.2": _gbp(proceeds),
        "13.3": _gbp(costs),
        "13.4": _gbp(gains_gbp),
        "13.5": _gbp(losses_gbp),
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
        elif number in (mirror.get("filled") or {}):
            box["value"] = str(mirror["filled"][number].get("value") or "")
            box["note"] = str(mirror["filled"][number].get("note") or "")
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


def figures(mirror: Mapping[str, Any]) -> Dict[str, str]:
    """The five tile totals in pounds, the figures Mark as done stores for a mirror year."""
    return {key: tile_gbp(mirror, key) for key in mirror["tiles_gbp"]}


def switch_report(report: Mapping[str, Any], mirror: Mapping[str, Any]) -> Dict[str, Any]:
    """A copy of a desk report with the Koinly-matching capital gains and income in it.

    The summary, disposals and income come from the Koinly exports. The tax estimate and the
    rate split are worked out from those figures with the rules-file rates; pools, holdings and
    messages stay as the desk engine has them and are marked so on the page.
    """
    copy = dict(report)
    shown = dict(report.get("summary") or {})
    shown.update(summary(mirror))
    shown.update(
        gain=tile_gbp(mirror, "capital_gains"),
        split_date="",
        split_date_label="",
        gain_before="",
        gain_after="",
    )
    copy["summary"] = shown
    copy["disposals"] = list(mirror["disposals"])
    copy["income"] = {"amount": income_total(mirror), "rows": list(mirror["income"])}
    copy["estimate"] = dict(mirror.get("estimate") or {})
    copy["koinly_matching"] = {"label": LABEL, "notes": list(mirror["notes"]), "engine": ENGINE}
    return copy


def switch_sa108(view: Optional[Dict[str, Any]], mirror: Mapping[str, Any]) -> None:
    """Koinly-matching SA108 boxes in place; the desk engine's rate split is dropped."""
    apply_boxes(view, mirror)
    if view:
        view["split"] = None


def tile_gbp(mirror: Mapping[str, Any], key: str) -> str:
    """A tile total in pounds: each row at its own daily rate, summed before rounding."""
    return _gbp(mirror["tiles_gbp"][key])


def income_total(mirror: Mapping[str, Any]) -> str:
    return tile_gbp(mirror, "income")


def method_text(label: str, rate: Optional[Decimal]) -> str:
    check = f" The one-rate figure of \u00a3{rate} per US$1 is a cross-check only." if rate else ""
    return (
        f"{LABEL}. Koinly's US dollar figures for {label}, converted row by row to pounds at"
        " the Bank of England daily spot rate (XUDLUSS) for each row's date, using the previous"
        f" business day on weekends and bank holidays. {BUYBACK_TEXT}{check}"
    )


def notes(
    label: str,
    adjustments: Sequence[Mapping[str, Any]],
    report: Mapping[str, Any],
    usd: Mapping[str, Decimal],
    indicative_rate: Optional[Decimal],
) -> List[str]:
    lines = [
        f"{LABEL}.",
        f"Koinly US$ converted row by row at the Bank of England daily rate, {label}.",
        "As in Koinly, capital gains include its external (other) gains.",
    ]
    if indicative_rate:
        parts = ", ".join(
            f"{key.replace('_', ' ')} {_gbp(usd[key] * indicative_rate)}" for key in usd
        )
        lines.append(f"Cross-check at one rate of \u00a3{indicative_rate} per US$1: {parts}.")
    if report["missing_rows"]:
        lines.append(
            f"{report['missing_rows']} row(s) had no rate and are left out: "
            + ", ".join(report["missing_days"])
            + "."
        )
    if report["undated"]:
        lines.append(
            "No date, so the one-rate figure is used for: " + "; ".join(report["undated"]) + "."
        )
    if report.get("approximate"):
        lines.append(approximate_text(report))
    if report.get("buyback_rows"):
        lines.append(
            f"{BUYBACK_TEXT} {report['buyback_rows']} row(s); change in cost"
            f" {_gbp(report['buyback_change'])} against the sale-date rate."
        )
    if report.get("buyback_no_rate"):
        lines.append(
            "No rate for the buy-back date, so the sale-date rate is kept: "
            + ", ".join(report["buyback_no_rate"])
            + "."
        )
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
    filled = mirror.get("filled") or {}
    for box in ("13.7", "13.8", "45", "47", "53"):
        item = filled.get(box)
        if item is None:
            lines.append(f"SA108 box {box}: {NOT_FILLED[box]}")
        elif item.get("value"):
            lines.append(f"SA108 box {box}: {item['value']} ({item.get('note', '')})")
        else:
            lines.append(f"SA108 box {box}: {item.get('note', '')}")
    lines.append(f"SA108 box 54: {mirror['method']}")
    lines.append(f"TR3 box 17 income: {income_total(mirror)}")
    lines.append(f"TR3 box 18 expenses: {BOX_18}")
    lines.append("TR3 box 21: Cryptoasset miscellaneous income")
    lines.append("Allowance elected: no. Mark to decide. Unconfirmed.")
    return lines


def _disposal(row: Mapping[str, str], rates: DailyRates) -> Dict[str, str]:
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
        "proceeds": _gbp(rates.convert(proceeds, sold)),
        "cost": _gbp(cost_gbp(row, rates)),
        "fees": "0.00",
        "gain": _gbp(gain_gbp(row, rates)),
        "proceeds_usd": _plain(proceeds),
        "cost_usd": _plain(cost),
        "gain_usd": _plain(gain),
        "matching_rule": note or "Koinly",
        "disposal_type": note or "Koinly",
        "koinly_note": note,
        "wallet": str(row.get("Wallet Name") or ""),
        "date_acquired": str(row.get("Date Acquired") or ""),
    }


def _income(pack: Mapping[str, Any], rates: DailyRates) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    if pack["income"] is not None:
        for row in pack["income"]:
            value = dec(row.get("Value (USD)"))
            rows.append(
                {
                    "date": str(row.get("Date") or ""),
                    "asset": str(row.get("Asset") or ""),
                    "category": str(row.get("Type") or ""),
                    "amount": _gbp(rates.convert(value, str(row.get("Date") or ""))),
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
                "amount": _gbp(rates.convert(value, str(row.get("Date") or ""))),
                "amount_usd": _plain(value),
                "description": str(row.get("Description") or ""),
                "wallet": str(row.get("Receiving Wallet") or ""),
            }
        )
    return rows


def _external(row: Mapping[str, str]) -> bool:
    return "external gain" in str(row.get("Notes") or "").casefold()


def _other(row: Mapping[str, str], rates: DailyRates) -> Dict[str, str]:
    return {
        "date": str(row.get("Date Sold") or ""),
        "asset": str(row.get("Asset") or ""),
        "kind": "Koinly external gain",
        "amount": _gbp(rates.convert(dec(row.get("Gain / loss")), str(row.get("Date Sold") or ""))),
    }


def _gifts(history: Sequence[Mapping[str, str]], rates: DailyRates) -> List[List[str]]:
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
                _gbp(rates.convert(value, str(row.get("Date") or ""))),
                _plain(value),
                str(row.get("Sending Wallet") or ""),
                str(row.get("Description") or ""),
            ]
        )
    return rows


def _costs(history: Sequence[Mapping[str, str]], rates: DailyRates) -> List[List[str]]:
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
                    _gbp(rates.convert(value, str(row.get("Date") or ""))),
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
                        _gbp(rates.convert(fee, str(row.get("Date") or ""))),
                        _plain(fee),
                        "Fee on a transfer",
                    ]
                )
    return rows


def _gbp(value: Decimal) -> str:
    return f"{value.quantize(_PENCE)}"


def _plain(value: Decimal) -> str:
    return f"{value.quantize(_PENCE)}"
