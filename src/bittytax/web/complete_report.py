# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Koinly-style complete tax report. Figures come from the existing desk reports."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Mapping, Sequence

from .koinly_reports import BOX_18
from .report_io import money, note_list, pence
from .sa108 import method_statement_text

SEPARATE = "Kept separate from capital gains."
_BOX_21 = "Cryptoasset miscellaneous income"
_ALLOWANCE = "Allowance elected: no. ACCOUNTANT. Unconfirmed."
_FALLBACK_METHOD = "The method is recorded on SA108 box 54."
_HEADERS = ("section", "item", "date", "asset", "field", "amount")


def complete_report(
    bundle: Mapping[str, Any],
    sa108: Sequence[Sequence[str]],
    income: Sequence[Mapping[str, Any]],
    other: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Structured complete tax report. No new tax figures."""
    year = int(bundle.get("year") or 0)
    income = list(income)
    gross = sum((money(row.get("amount")) for row in income), Decimal(0))
    fees = sum((money(row.get("expenses") or row.get("fees")) for row in income), Decimal(0))
    method = str(bundle.get("valuation_method") or "").strip() or method_statement_text(year)
    if not method:
        method = _FALLBACK_METHOD
    other_rows = [
        {
            "date": str(row.get("date") or "")[:10],
            "asset": str(row.get("asset") or ""),
            "kind": str(row.get("kind") or ""),
            "amount": pence(money(row.get("amount"))),
        }
        for row in other
    ]
    mirror = bundle.get("mirror")
    extra = [SEPARATE, "These figures are not SA108 crypto boxes."]
    box_18 = {"box": "18", "label": "Expenses", "amount": pence(fees)}
    if mirror:
        extra = list(mirror["notes"]) + [
            "Other gains below are Koinly external gains. As in Koinly, they are already"
            " included in the capital gains boxes.",
            "End-of-year holdings are from the desk engine, not Koinly-matching: the Koinly"
            " exports have no holdings report.",
        ]
        box_18 = {"box": "18", "label": "Expenses. " + BOX_18, "amount": ""}
    return {
        "title": "Complete tax report",
        "year": year,
        "period": _period_label(bundle),
        "notes": note_list(year, extra),
        "mirror_notes": extra if mirror else [],
        "sa108": [{"box": box, "label": label, "amount": amount} for box, label, amount in sa108],
        "tr3": [
            {"box": "17", "label": "Other UK income", "amount": pence(gross)},
            box_18,
            {"box": "21", "label": _BOX_21, "amount": ""},
        ],
        "allowance_note": _ALLOWANCE,
        "disposals_by_asset": _disposals_by_asset(bundle),
        "income_by_type": _income_by_type(income),
        "other_gains": other_rows,
        "holdings_end": _holdings_end(bundle),
        "holdings_as_of": str((bundle.get("pools") or {}).get("end_as_of") or ""),
        "valuation_method": method,
    }


def complete_lines(
    bundle: Mapping[str, Any],
    sa108: Sequence[Sequence[str]],
    income: Sequence[Mapping[str, Any]],
    other: Sequence[Mapping[str, Any]],
) -> List[str]:
    """Plain lines for the PDF."""
    report = complete_report(bundle, sa108, income, other)
    lines = list(report["notes"])
    lines.append(report["title"])
    if report["period"]:
        lines.append(report["period"])
    lines.append("SA108 boxes")
    for row in report["sa108"]:
        lines.append(f"SA108 box {row['box']} {row['label']}: {row['amount']}")
    lines.append("TR3 income")
    for row in report["tr3"]:
        if row["amount"]:
            lines.append(f"TR3 box {row['box']} {row['label']}: {row['amount']}")
        else:
            lines.append(f"TR3 box {row['box']}: {row['label']}")
    lines.append(report["allowance_note"])
    lines.append("Capital gains disposals by asset")
    for group in report["disposals_by_asset"]:
        lines.append(str(group["asset"]))
        for row in group["rows"]:
            lines.append(
                f"{row['date']} {row['quantity']} proceeds {row['proceeds']} "
                f"cost {row['cost']} gain {row['gain']}"
            )
    lines.append("Income by type")
    for group in report["income_by_type"]:
        lines.append(str(group["type"]))
        for row in group["rows"]:
            lines.append(f"{row['date']} {row['asset']} {row['amount']}")
    lines.append("Other gains")
    if not bundle.get("mirror"):
        lines.append(SEPARATE)
        lines.append("These figures are not SA108 crypto boxes.")
    for row in report["other_gains"]:
        lines.append(f"{row['date']} {row['asset']} {row['kind']} {row['amount']}")
    lines.append("End-of-year holdings")
    if report["holdings_as_of"]:
        lines.append(f"As of {report['holdings_as_of']}")
    for row in report["holdings_end"]:
        lines.append(f"{row['asset']} {row['quantity']} section 104 cost {row['section_104_cost']}")
    lines.append("Valuation method")
    lines.append(str(report["valuation_method"]))
    return lines


def complete_table(
    bundle: Mapping[str, Any],
    sa108: Sequence[Sequence[str]],
    income: Sequence[Mapping[str, Any]],
    other: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Flattened table for CSV. Notes include the unconfirmed banner."""
    report = complete_report(bundle, sa108, income, other)
    other_note = "Included in capital gains, as in Koinly." if bundle.get("mirror") else SEPARATE
    rows: List[List[str]] = []
    for row in report["sa108"]:
        rows.append(["SA108", row["box"], "", "", row["label"], row["amount"]])
    for row in report["tr3"]:
        rows.append(["TR3", row["box"], "", "", row["label"], row["amount"]])
    rows.append(["TR3", "", "", "", report["allowance_note"], ""])
    for group in report["disposals_by_asset"]:
        for row in group["rows"]:
            rows.append(
                [
                    "Capital gains disposals by asset",
                    group["asset"],
                    row["date"],
                    row["quantity"],
                    "proceeds/cost/gain",
                    f"{row['proceeds']}/{row['cost']}/{row['gain']}",
                ]
            )
    for group in report["income_by_type"]:
        for row in group["rows"]:
            rows.append(
                [
                    "Income by type",
                    group["type"],
                    row["date"],
                    row["asset"],
                    "amount",
                    row["amount"],
                ]
            )
    for row in report["other_gains"]:
        rows.append(
            ["Other gains", row["kind"], row["date"], row["asset"], other_note, row["amount"]]
        )
    for row in report["holdings_end"]:
        rows.append(
            [
                "End-of-year holdings",
                report["holdings_as_of"],
                "",
                row["asset"],
                "section 104 cost",
                row["section_104_cost"],
            ]
        )
    rows.append(["Valuation method", "", "", "", "", str(report["valuation_method"])])
    return {
        "headers": list(_HEADERS),
        "rows": rows,
        "notes": list(report["notes"]),
        "extra": (
            [] if bundle.get("mirror") else [SEPARATE, "These figures are not SA108 crypto boxes."]
        ),
    }


def complete_csv(
    bundle: Mapping[str, Any],
    sa108: Sequence[Sequence[str]],
    income: Sequence[Mapping[str, Any]],
    other: Sequence[Mapping[str, Any]],
) -> str:
    """CSV with one section after another. No carriage returns."""
    table = complete_table(bundle, sa108, income, other)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    for note in table["notes"]:
        writer.writerow(["note", note])
    writer.writerow(table["headers"])
    writer.writerows(table["rows"])
    return buffer.getvalue()


def _disposals_by_asset(bundle: Mapping[str, Any]) -> List[Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, str]]] = {}
    order: List[str] = []
    for row in bundle.get("disposals") or []:
        asset = str(row.get("asset") or "")
        if asset not in groups:
            order.append(asset)
            groups[asset] = []
        groups[asset].append(
            {
                "date": str(row.get("date_iso") or row.get("date") or "")[:10],
                "quantity": str(row.get("quantity") or ""),
                "proceeds": pence(money(row.get("proceeds"))),
                "cost": pence(money(row.get("cost"))),
                "gain": pence(money(row.get("gain"))),
            }
        )
    return [{"asset": asset, "rows": groups[asset]} for asset in order]


def _income_by_type(lines: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, str]]] = {}
    order: List[str] = []
    for row in lines:
        kind = str(row.get("category") or row.get("tag") or row.get("income_type") or "income")
        if kind not in groups:
            order.append(kind)
            groups[kind] = []
        groups[kind].append(
            {
                "date": str(row.get("date") or "")[:10],
                "asset": str(row.get("asset") or ""),
                "amount": pence(money(row.get("amount"))),
            }
        )
    return [{"type": kind, "rows": groups[kind]} for kind in order]


def _holdings_end(bundle: Mapping[str, Any]) -> List[Dict[str, str]]:
    pools = bundle.get("pools") or {}
    rows = []
    for row in pools.get("end") or []:
        cost = money(row.get("cost")) + money(row.get("fees"))
        rows.append(
            {
                "asset": str(row.get("asset") or ""),
                "quantity": str(row.get("quantity") or ""),
                "section_104_cost": pence(cost),
            }
        )
    return rows


def _period_label(bundle: Mapping[str, Any]) -> str:
    start = _as_day(bundle.get("start"))
    end = _as_day(bundle.get("end"))
    if start and end:
        return f"{start} to {end}"
    return ""


def _as_day(value: object) -> str:
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()
    return text[:10] if text else ""
