# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Compare desk reports with Koinly exports. Koinly amounts are converted from USD to GBP."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from ..config import config
from .desk_settings import usd_gbp_rates
from .errors import DeskError
from .koinly_reconcile import load_tolerance
from .report_files import income_lines, load_bundle, sa108_totals
from .report_io import (
    BANNER,
    money,
    note_list,
    parse_day,
    pence,
    read_json,
    render_pdf,
    show_rate,
    table_csv,
    write_bytes,
    write_json,
)

_FILES = {
    "capital_gains": "capital-gains.csv",
    "income": "income.csv",
    "other_gains": "other-gains.csv",
    "holdings": "holdings.csv",
    "hmrc": "hmrc.csv",
}
_REPORTS = (
    ("capital-gains", "Capital gains", "gain"),
    ("income", "Income", "amount"),
    ("other-gains", "Other gains", "gain"),
    ("holdings", "End of year holdings", "cost"),
)
_ACCEPTED = "koinly-report-accepted.json"
_LOST = "different rule: lost tokens are not a disposal"
_GIFT = "different rule: gifts"
_CASHBACK = "different rule: cashback"
_MERGED = "different rule: other gains merged"
_PRICE = "missing price"
_COST = "missing cost"
_REVIEW = "unreviewed row"
_FX = "FX difference"


def store_report_files(root: Path, year: int, files: Mapping[str, bytes]) -> List[str]:
    """Keep the Koinly exports for one tax year. Empty uploads are skipped."""
    folder = root / "koinly-reports" / str(year)
    saved = []
    for key, name in _FILES.items():
        payload = files.get(key) or b""
        if not payload.strip():
            continue
        write_bytes(folder / name, payload)
        saved.append(name)
    if not saved:
        raise DeskError("Choose a Koinly report export to import.")
    return saved


def has_imports(root: Path, year: int) -> bool:
    folder = root / "koinly-reports" / str(year)
    return any((folder / name).is_file() for name in _FILES.values())


def accept_difference(root: Path, year: int, row_id: str, note: str, when: datetime) -> None:
    """Record that a difference has been accepted."""
    ident = row_id.strip()
    if not ident:
        raise DeskError("Choose the difference to accept.")
    loaded = read_json(root / _ACCEPTED, {})
    if not isinstance(loaded, dict):
        loaded = {}
    year_rows = loaded.setdefault(str(year), {})
    if not isinstance(year_rows, dict):
        year_rows = {}
        loaded[str(year)] = year_rows
    year_rows[ident] = {
        "note": (note.strip() or "Accepted.")[:200],
        "at": when.replace(microsecond=0).isoformat(),
    }
    write_json(root / _ACCEPTED, loaded)


def compare_desk(desk: Any, year: int, tolerance: Optional[Decimal] = None) -> Dict[str, Any]:
    """Line the desk up with the imported Koinly reports for one tax year."""
    band = load_tolerance(desk.root) if tolerance is None else tolerance
    if band < 0:
        band = Decimal(0)
    start = config.get_tax_year_start(year)
    end = config.get_tax_year_end(year)
    bundle = load_bundle(desk, start, end, year)
    rates = usd_gbp_rates(desk.root)
    accepted = _accepted(desk.root, year)
    koinly = _load_koinly(desk.root, year, rates, end)
    sections = []
    flat: List[Dict[str, Any]] = []
    for slug, title, field in _REPORTS:
        rows = _align(slug, title, field, bundle, koinly, rates, band, accepted)
        sections.append({"slug": slug, "title": title, "rows": rows})
        flat.extend(rows)
    totals = _totals(bundle, koinly, year, band, accepted, sections)
    unexplained = [row for row in flat if _blocks(row)]
    unexplained += [row for row in totals if _blocks(row)]
    return {
        "tax_year": year,
        "label": config.format_tax_year(year),
        "banner": BANNER,
        "notes": note_list(year),
        "tolerance": pence(band),
        "sections": sections,
        "rows": flat,
        "totals": totals,
        "unexplained": len(unexplained),
        "ready": not unexplained,
        "imported": sorted(koinly["files"]),
    }


def open_differences(desk: Any, year: int, tolerance: Decimal) -> List[Dict[str, str]]:
    """Differences that still stop the year being ready to file."""
    if not has_imports(desk.root, year):
        return []
    board = compare_desk(desk, year, tolerance)
    found = []
    for row in board["rows"]:
        if not _blocks(row):
            continue
        found.append(
            {
                "name": f"{row['report']} {row['asset'] or row['date']}".strip(),
                "detail": _detail(row),
            }
        )
    for row in board["totals"]:
        if not _blocks(row):
            continue
        found.append({"name": str(row["name"]), "detail": _detail(row)})
    return found


def comparison_csv(board: Mapping[str, Any]) -> str:
    headers = [
        "report",
        "status",
        "date",
        "asset",
        "desk_gbp",
        "koinly_usd",
        "rate",
        "rate_date",
        "koinly_gbp",
        "difference",
        "reason",
        "accepted",
    ]
    rows = [_csv_row(row) for row in board.get("rows") or []]
    for total in board.get("totals") or []:
        rows.append(
            [
                "total",
                total.get("status", ""),
                "",
                total.get("name", ""),
                total.get("desk", ""),
                "",
                total.get("rate", ""),
                total.get("rate_date", ""),
                total.get("koinly", ""),
                total.get("difference", ""),
                total.get("reason", ""),
                "yes" if total.get("accepted") else "no",
            ]
        )
    return table_csv(headers, rows, list(board.get("notes") or [BANNER]))


def comparison_pdf(board: Mapping[str, Any]) -> bytes:
    lines = list(board.get("notes") or [BANNER])
    lines.append(f"Koinly comparison {board.get('label', '')}")
    lines.append(f"Tolerance {board.get('tolerance', '')}")
    lines.append("Desk, Koinly and the difference, by SA108 and TR3 box.")
    for total in board.get("totals") or []:
        lines.append(
            f"{total.get('name')}: desk {total.get('desk')} "
            f"koinly {total.get('koinly')} difference {total.get('difference')}"
        )
    for row in board.get("rows") or []:
        lines.append(
            f"{row.get('report')} {row.get('status')} {row.get('date')} {row.get('asset')} "
            f"desk {row.get('desk')} koinly {row.get('koinly')} rate {row.get('rate')} "
            f"{row.get('reason')}"
        )
    return render_pdf(lines)


def _align(
    slug: str,
    title: str,
    _field: str,
    bundle: Mapping[str, Any],
    koinly: Mapping[str, Any],
    rates: Mapping[str, Decimal],
    tolerance: Decimal,
    accepted: Mapping[str, Mapping[str, str]],
) -> List[Dict[str, Any]]:
    desk_rows = _desk_rows(slug, bundle)
    other_rows = list(koinly.get(slug) or [])
    used: Set[int] = set()
    found: List[Dict[str, Any]] = []
    for index, desk_row in enumerate(desk_rows):
        match = _find(desk_row, other_rows, used)
        ident = _ident(slug, desk_row, index, "desk")
        if match is None:
            found.append(_sided(title, ident, desk_row, None, tolerance, rates, accepted, bundle))
            continue
        used.add(match)
        ident = _ident(slug, desk_row, index, "both")
        found.append(
            _sided(title, ident, desk_row, other_rows[match], tolerance, rates, accepted, bundle)
        )
    for index, other in enumerate(other_rows):
        if index in used:
            continue
        ident = _ident(slug, other, index, "koinly")
        found.append(_sided(title, ident, None, other, tolerance, rates, accepted, bundle))
    return found


def _sided(
    title: str,
    ident: str,
    desk_row: Optional[Mapping[str, Any]],
    other: Optional[Mapping[str, Any]],
    tolerance: Decimal,
    rates: Mapping[str, Decimal],
    accepted: Mapping[str, Mapping[str, str]],
    bundle: Mapping[str, Any],
) -> Dict[str, Any]:
    desk_value = money(desk_row.get("value")) if desk_row else None
    has_gbp = other is not None and other.get("gbp") not in (None, "")
    koinly_value = money(other.get("gbp")) if has_gbp and other is not None else None
    status, difference = _status(desk_row, other, desk_value, koinly_value, tolerance)
    usd = money(other.get("usd")) if other else Decimal(0)
    rate = str(other.get("rate") or "") if other else ""
    reason = ""
    if status != "matched":
        reason = _reason(
            title, desk_row, other, bundle, desk_value or Decimal(0), usd, rate, rates, tolerance
        )
    saved = accepted.get(ident) or {}
    source = desk_row or other or {}
    return {
        "id": ident,
        "report": title,
        "status": status,
        "date": str(source.get("date") or ""),
        "asset": str(source.get("asset") or ""),
        "desk": "" if desk_value is None else pence(desk_value),
        "koinly": "" if koinly_value is None else pence(koinly_value),
        "koinly_usd": "" if other is None else str(other.get("usd") or ""),
        "difference": "" if difference is None else pence(difference),
        "rate": rate,
        "rate_date": str(other.get("rate_date") or "") if other else "",
        "reason": reason,
        "accepted": bool(saved),
        "accept_note": str(saved.get("note") or ""),
    }


def _status(
    desk_row: Optional[Mapping[str, Any]],
    other: Optional[Mapping[str, Any]],
    desk_value: Optional[Decimal],
    koinly_value: Optional[Decimal],
    tolerance: Decimal,
) -> Tuple[str, Optional[Decimal]]:
    if desk_row is None and koinly_value is None:
        return "koinly-only", None
    if desk_row is None and koinly_value is not None:
        return "koinly-only", -koinly_value
    if other is None and desk_value is not None:
        return "desk-only", desk_value
    if koinly_value is None or desk_value is None:
        return "difference", desk_value
    difference = desk_value - koinly_value
    if abs(difference) <= tolerance:
        return "matched", difference
    return "difference", difference


def _reason(
    title: str,
    desk_row: Optional[Mapping[str, Any]],
    other: Optional[Mapping[str, Any]],
    bundle: Mapping[str, Any],
    desk_gbp: Decimal,
    usd: Decimal,
    rate: str,
    rates: Mapping[str, Decimal],
    tolerance: Decimal,
) -> str:
    text = _blob(desk_row) + " " + _blob(other)
    folded = text.casefold()
    reason = ""
    if "lost" in folded or "stolen" in folded or _context_kind(other, bundle, {"lost", "stolen"}):
        reason = _LOST
    elif (
        "gift" in folded
        or "donation" in folded
        or _context_kind(other, bundle, {"gift", "donation"})
    ):
        reason = _GIFT
    elif "cashback" in folded:
        reason = _CASHBACK
    elif title == "Capital gains" and _merged(desk_row, other, bundle):
        reason = _MERGED
    elif _missing_price(desk_row, other, rate):
        reason = _PRICE
    elif _missing_cost(desk_row, other):
        reason = _COST
    elif _unreviewed(desk_row, other, bundle):
        reason = _REVIEW
    elif _fx_gap(desk_gbp, usd, rate, other, rates, tolerance):
        reason = _FX
    return reason


def _merged(
    desk_row: Optional[Mapping[str, Any]],
    other: Optional[Mapping[str, Any]],
    bundle: Mapping[str, Any],
) -> bool:
    text = (_blob(desk_row) + " " + _blob(other)).casefold()
    if any(word in text for word in ("future", "other gain", "derivative", "misc income")):
        return True
    asset = str((other or desk_row or {}).get("asset") or "").casefold()
    day = str((other or desk_row or {}).get("date") or "")[:10]
    for row in bundle.get("rows") or []:
        if bucket_name(row) != "other":
            continue
        blob = " ".join(
            str(row.get(key) or "") for key in ("buy_asset", "sell_asset", "asset", "note", "type")
        ).casefold()
        if asset and asset not in blob:
            continue
        row_day = str(row.get("date") or row.get("timestamp") or "")[:10]
        if day and row_day and day != row_day:
            continue
        return True
    return False


def bucket_name(row: Mapping[str, Any]) -> str:
    from .loss_ledgers import bucket_for  # pylint: disable=import-outside-toplevel

    kind = bucket_for(row)
    if kind in {"futures", "derivatives"}:
        return "other"
    return kind


def _context_kind(
    other: Optional[Mapping[str, Any]], bundle: Mapping[str, Any], kinds: Set[str]
) -> bool:
    if other is None:
        return False
    asset = str(other.get("asset") or "").casefold()
    for row in bundle.get("rows") or []:
        text = _blob(row).casefold()
        if asset and asset not in text:
            continue
        if any(kind in text for kind in kinds):
            return True
    return False


def _missing_price(
    desk_row: Optional[Mapping[str, Any]], other: Optional[Mapping[str, Any]], rate: str
) -> bool:
    text = (_blob(desk_row) + " " + _blob(other)).casefold()
    if "missing price" in text or "no price" in text:
        return True
    if other is not None and other.get("gbp") in (None, "") and money(other.get("usd")) != 0:
        return not rate
    if desk_row is not None and str(desk_row.get("value") or "") == "" and not rate:
        return True
    return False


def _missing_cost(
    desk_row: Optional[Mapping[str, Any]], other: Optional[Mapping[str, Any]]
) -> bool:
    for row in (desk_row, other):
        if row is None:
            continue
        text = _blob(row).casefold()
        if "missing cost" in text:
            return True
        cost = row.get("cost")
        proceeds = money(row.get("proceeds"))
        if cost is not None and str(cost) != "" and money(cost) == 0 and proceeds > 0:
            return True
    return False


def _unreviewed(
    desk_row: Optional[Mapping[str, Any]],
    other: Optional[Mapping[str, Any]],
    bundle: Mapping[str, Any],
) -> bool:
    text = (_blob(desk_row) + " " + _blob(other)).casefold()
    if "unreviewed" in text or "needs-review" in text or "needs review" in text:
        return True
    for row in (desk_row, other):
        if row is None:
            continue
        status = str(row.get("status") or "").casefold()
        if status in {"no", "unreviewed", "needs-review", "needs review"}:
            return True
    asset = str((desk_row or other or {}).get("asset") or "").casefold()
    day = str((desk_row or other or {}).get("date") or "")[:10]
    for row in bundle.get("rows") or []:
        blob = " ".join(
            str(row.get(key) or "")
            for key in ("buy_asset", "sell_asset", "asset", "note", "type", "status")
        ).casefold()
        if asset and asset not in blob:
            continue
        row_day = str(row.get("date") or row.get("timestamp") or "")[:10]
        if day and row_day and day != row_day:
            continue
        status = str(row.get("status") or "").casefold()
        if status in {"no", "unreviewed", "needs-review", "needs review"}:
            return True
        if "unreviewed" in blob or "needs-review" in blob or "needs review" in blob:
            return True
    return False


def _fx_gap(
    desk_gbp: Decimal,
    usd: Decimal,
    rate: str,
    other: Optional[Mapping[str, Any]],
    rates: Mapping[str, Decimal],
    tolerance: Decimal,
) -> bool:
    if usd == 0:
        return False
    used = money(rate) if rate else None
    candidates = list(rates.values())
    if other is not None and other.get("file_rate"):
        candidates.append(money(other.get("file_rate")))
    for candidate in candidates:
        if candidate == 0 or (used is not None and candidate == used):
            continue
        if abs(desk_gbp - (usd * candidate)) <= tolerance:
            return True
    return False


def _totals(
    bundle: Mapping[str, Any],
    koinly: Mapping[str, Any],
    year: int,
    tolerance: Decimal,
    accepted: Mapping[str, Mapping[str, str]],
    sections: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    desk_boxes = _desk_boxes(bundle, year)
    other_boxes = koinly.get("boxes") or {}
    rows = []
    for number, label, kind in _BOXES:
        ident = f"box|{number}"
        ours = desk_boxes.get(number, "")
        theirs = other_boxes.get(number, {})
        koinly_show = str(theirs.get("gbp") or "")
        rate = str(theirs.get("rate") or "")
        rate_day = str(theirs.get("rate_date") or "")
        if kind == "text":
            status, difference = _text_status(str(ours), koinly_show)
        else:
            status, difference = _money_status(ours, koinly_show, tolerance)
        saved = accepted.get(ident) or {}
        reason = ""
        if status == "difference" and _gain_was_merged(number, koinly):
            reason = _MERGED
        form = "TR3" if number in {"17", "18", "21"} else "SA108"
        rows.append(
            {
                "id": ident,
                "name": f"{form} box {number} {label}",
                "box": number,
                "status": status,
                "desk": ours,
                "koinly": koinly_show,
                "difference": difference,
                "rate": rate,
                "rate_date": rate_day,
                "reason": reason,
                "accepted": bool(saved),
                "accept_note": str(saved.get("note") or ""),
                "asset": label,
                "date": "",
                "report": "Totals",
            }
        )
    _explain_totals(rows, sections)
    return rows


def _explain_totals(rows: List[Dict[str, Any]], sections: Sequence[Mapping[str, Any]]) -> None:
    """A box difference is explained when every row behind it is explained or accepted."""
    families = {
        "13.1": "Capital gains",
        "13.2": "Capital gains",
        "13.3": "Capital gains",
        "13.4": "Capital gains",
        "13.5": "Capital gains",
        "17": "Income",
        "18": "Income",
    }
    for row in rows:
        family = families.get(str(row.get("box") or ""))
        if row.get("status") == "matched" or row.get("accepted") or not family:
            continue
        if _family_clear(sections, family):
            row["reason"] = str(row.get("reason") or "explained by the row comparison")


def _family_clear(sections: Sequence[Mapping[str, Any]], title: str) -> bool:
    seen = False
    for section in sections:
        if section.get("title") != title:
            continue
        for item in section.get("rows") or []:
            if item.get("status") == "matched":
                continue
            seen = True
            if not item.get("reason") and not item.get("accepted"):
                return False
    return seen


_BOXES = (
    ("13.1", "Number of disposals", "count"),
    ("13.2", "Disposal proceeds", "money"),
    ("13.3", "Allowable costs", "money"),
    ("13.4", "Gains", "money"),
    ("13.5", "Losses", "money"),
    ("17", "Other UK income", "money"),
    ("18", "Expenses", "money"),
    ("21", "Description", "text"),
)


def _desk_boxes(bundle: Mapping[str, Any], year: int) -> Dict[str, str]:
    del year
    found = {number: amount for number, _label, amount in sa108_totals(bundle)}
    lines = income_lines(bundle)
    gross = sum((money(row.get("amount")) for row in lines), Decimal(0))
    fees = sum((money(row.get("expenses") or row.get("fees")) for row in lines), Decimal(0))
    found["17"] = pence(gross)
    found["18"] = pence(fees)
    found["21"] = "Cryptoasset miscellaneous income"
    return found


def _gain_was_merged(number: str, koinly: Mapping[str, Any]) -> bool:
    if number not in {"13.4", "13.5"}:
        return False
    for row in koinly.get("capital-gains") or []:
        if _merged(None, row, {"rows": []}):
            return True
    return False


def _desk_rows(slug: str, bundle: Mapping[str, Any]) -> List[Dict[str, Any]]:
    if slug == "capital-gains":
        return [_disposal_row(row) for row in bundle.get("disposals") or []]
    if slug == "income":
        return [
            {
                "date": str(row.get("date") or "")[:10],
                "asset": str(row.get("asset") or ""),
                "value": money(row.get("amount")),
                "cost": "",
                "note": str(row.get("note") or row.get("category") or ""),
                "tag": str(row.get("category") or ""),
            }
            for row in income_lines(bundle)
        ]
    if slug == "other-gains":
        from .report_files import other_gain_lines  # pylint: disable=import-outside-toplevel

        return [
            {
                "date": str(row.get("date") or "")[:10],
                "asset": str(row.get("asset") or row.get("kind") or ""),
                "value": money(row.get("amount")),
                "note": "other gain " + str(row.get("kind") or ""),
            }
            for row in other_gain_lines(bundle)
        ]
    rows = []
    for row in (bundle.get("pools") or {}).get("end") or []:
        cost = money(row.get("cost")) + money(row.get("fees"))
        rows.append(
            {
                "date": str((bundle.get("pools") or {}).get("end_as_of") or ""),
                "asset": str(row.get("asset") or ""),
                "value": cost,
                "quantity": str(row.get("quantity") or ""),
                "cost": pence(cost),
            }
        )
    return rows


def _disposal_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "date": str(row.get("date_iso") or row.get("date") or "")[:10],
        "asset": str(row.get("asset") or ""),
        "value": money(row.get("gain")),
        "cost": row.get("cost"),
        "proceeds": row.get("proceeds"),
        "note": str(row.get("disposal_type") or ""),
        "status": str(row.get("status") or ""),
    }


def _load_koinly(root: Path, year: int, rates: Mapping[str, Decimal], end: Any) -> Dict[str, Any]:
    folder = root / "koinly-reports" / str(year)
    loaded: Dict[str, Any] = {"files": [], "boxes": {}}
    for slug, _title, _field in _REPORTS:
        key = {
            "capital-gains": "capital_gains",
            "income": "income",
            "other-gains": "other_gains",
            "holdings": "holdings",
        }[slug]
        text = _read(folder / _FILES[key])
        if not text.strip():
            loaded[slug] = []
            continue
        loaded["files"].append(_FILES[key])
        loaded[slug] = _parse_rows(text, slug, rates, end.isoformat())
    hmrc = _read(folder / _FILES["hmrc"])
    if hmrc.strip():
        loaded["files"].append(_FILES["hmrc"])
        loaded["boxes"] = _parse_hmrc(hmrc, rates, end.isoformat())
    else:
        loaded["boxes"] = _boxes_from_rows(loaded)
    return loaded


def _parse_rows(
    text: str, slug: str, rates: Mapping[str, Decimal], fallback_day: str
) -> List[Dict[str, Any]]:
    currency = _currency(text)
    rows = []
    for raw in _dicts(text):
        asset = _cell(raw, "asset", "currency", "currency name", "sent currency")
        day = parse_day(_cell(raw, "date", "date acquired", "datetime")) or (
            fallback_day if slug == "holdings" else ""
        )
        usd = _money_cell(raw, "gain", "amount", "value", "net value", "cost", "cost basis")
        if slug == "holdings":
            usd = _money_cell(raw, "cost", "cost basis", "cost basis (usd)")
        if slug == "income":
            usd = _money_cell(raw, "amount", "value", "gain", "net value")
        gbp, rate, rate_day = _convert(usd, day, currency, rates)
        rows.append(
            {
                "date": day,
                "asset": asset,
                "usd": "" if currency == "GBP" else f"{usd}",
                "gbp": None if gbp is None else pence(gbp),
                "rate": rate,
                "rate_date": rate_day,
                "cost": _cell(raw, "cost", "cost basis", "sent cost basis"),
                "proceeds": _cell(raw, "proceeds", "net value"),
                "note": _cell(raw, "description", "type", "tag", "label", "note"),
                "tag": _cell(raw, "tag", "type", "label"),
                "status": _cell(raw, "reviewed", "status"),
                "file_rate": _cell(raw, "rate", "fx rate", "gbp rate"),
            }
        )
        if rows[-1]["file_rate"] and gbp is not None:
            rows[-1]["alt_rate"] = rows[-1]["file_rate"]
    return rows


def _parse_hmrc(
    text: str, rates: Mapping[str, Decimal], fallback_day: str
) -> Dict[str, Dict[str, str]]:
    currency = _currency(text)
    found: Dict[str, Dict[str, str]] = {}
    for raw in _dicts(text):
        number = _cell(raw, "box", "box number")
        if not number:
            number = _box_from_label(_cell(raw, "label", "description", "name"))
        if not number:
            continue
        day = parse_day(_cell(raw, "date")) or fallback_day
        if number == "21":
            found[number] = {
                "gbp": _cell(raw, "amount", "value", "figure", "description"),
                "rate": "",
                "rate_date": "",
            }
            continue
        usd = _money_cell(raw, "amount", "value", "figure", "gain")
        gbp, rate, rate_day = _convert(usd, day, currency, rates)
        found[number] = {
            "gbp": "" if gbp is None else pence(gbp),
            "rate": rate,
            "rate_date": rate_day,
        }
    return found


def _boxes_from_rows(loaded: Mapping[str, Any]) -> Dict[str, Dict[str, str]]:
    gains = [row for row in loaded.get("capital-gains") or [] if row.get("gbp") not in (None, "")]
    income = [row for row in loaded.get("income") or [] if row.get("gbp") not in (None, "")]
    proceeds = Decimal(0)
    costs = Decimal(0)
    profit = Decimal(0)
    loss = Decimal(0)
    for row in gains:
        gain = money(row.get("gbp"))
        proceeds += money(row.get("proceeds")) * (money(row.get("rate")) or Decimal(1))
        costs += money(row.get("cost")) * (money(row.get("rate")) or Decimal(1))
        if gain >= 0:
            profit += gain
        else:
            loss += -gain
    gross = sum((money(row.get("gbp")) for row in income), Decimal(0))
    rate = str(gains[0].get("rate") or "") if gains else ""
    day = str(gains[0].get("rate_date") or "") if gains else ""
    packed = {
        "13.1": {"gbp": str(len(gains)), "rate": rate, "rate_date": day},
        "13.2": {"gbp": pence(proceeds), "rate": rate, "rate_date": day},
        "13.3": {"gbp": pence(costs), "rate": rate, "rate_date": day},
        "13.4": {"gbp": pence(profit), "rate": rate, "rate_date": day},
        "13.5": {"gbp": pence(loss), "rate": rate, "rate_date": day},
        "17": {"gbp": pence(gross), "rate": rate, "rate_date": day},
        "18": {"gbp": "0.00", "rate": rate, "rate_date": day},
        "21": {"gbp": "Cryptoasset miscellaneous income", "rate": "", "rate_date": ""},
    }
    return packed


def _convert(
    amount: Decimal, day: str, currency: str, rates: Mapping[str, Decimal]
) -> Tuple[Optional[Decimal], str, str]:
    if currency == "GBP":
        return amount.quantize(Decimal("0.01")), "1", day
    rate = rates.get(day)
    if rate is None:
        return None, "", day
    return (amount * rate).quantize(Decimal("0.01")), show_rate(rate), day


def _find(
    desk_row: Mapping[str, Any], others: Sequence[Mapping[str, Any]], used: Set[int]
) -> Optional[int]:
    asset = str(desk_row.get("asset") or "").casefold()
    day = str(desk_row.get("date") or "")[:10]
    for index, other in enumerate(others):
        if index in used:
            continue
        if asset and str(other.get("asset") or "").casefold() != asset:
            continue
        other_day = str(other.get("date") or "")[:10]
        if day and other_day and day != other_day:
            continue
        return index
    return None


def _blocks(row: Mapping[str, Any]) -> bool:
    if row.get("status") in {"matched", ""}:
        return False
    if row.get("reason") or row.get("accepted"):
        return False
    return True


def _detail(row: Mapping[str, Any]) -> str:
    return (
        f"Desk {row.get('desk') or 'blank'}. "
        f"Koinly {row.get('koinly') or 'blank'}. "
        f"Difference {row.get('difference') or 'blank'}."
    )


def _money_status(ours: object, theirs: str, tolerance: Decimal) -> Tuple[str, str]:
    if theirs == "":
        return "difference", ""
    if str(ours).isdigit() or (str(ours).startswith("-") and str(ours)[1:].isdigit()):
        difference = Decimal(str(ours or "0")) - Decimal(theirs)
        status = "matched" if difference == 0 else "difference"
        return status, f"{difference}"
    difference = money(ours) - money(theirs)
    status = "matched" if abs(difference) <= tolerance else "difference"
    return status, pence(difference)


def _text_status(ours: str, theirs: str) -> Tuple[str, str]:
    if not theirs:
        return "difference", "different"
    if ours.casefold() == theirs.casefold():
        return "matched", "same"
    return "difference", "different"


def _csv_row(row: Mapping[str, Any]) -> List[str]:
    return [
        str(row.get("report") or ""),
        str(row.get("status") or ""),
        str(row.get("date") or ""),
        str(row.get("asset") or ""),
        str(row.get("desk") or ""),
        str(row.get("koinly_usd") or ""),
        str(row.get("rate") or ""),
        str(row.get("rate_date") or ""),
        str(row.get("koinly") or ""),
        str(row.get("difference") or ""),
        str(row.get("reason") or ""),
        "yes" if row.get("accepted") else "no",
    ]


def _accepted(root: Path, year: int) -> Dict[str, Mapping[str, str]]:
    loaded = read_json(root / _ACCEPTED, {})
    if not isinstance(loaded, dict):
        return {}
    rows = loaded.get(str(year)) or {}
    if not isinstance(rows, dict):
        return {}
    return {str(key): value for key, value in rows.items() if isinstance(value, dict)}


def _ident(slug: str, row: Mapping[str, Any], index: int, side: str) -> str:
    return "|".join(
        [
            slug,
            str(row.get("date") or ""),
            str(row.get("asset") or ""),
            side,
            str(index),
        ]
    )


def _blob(row: Optional[Mapping[str, Any]]) -> str:
    if row is None:
        return ""
    return " ".join(
        str(row.get(key) or "") for key in ("note", "tag", "status", "type", "asset", "kind")
    )


def _currency(text: str) -> str:
    header = text.splitlines()[0].upper() if text else ""
    if "GBP" in header and "USD" not in header:
        return "GBP"
    return "USD"


def _dicts(text: str) -> List[Dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        return []
    rows = []
    for raw in reader:
        packed = {}
        for key, value in raw.items():
            if key is None:
                continue
            packed[_canon(key)] = "" if value is None else value.strip()
        rows.append(packed)
    return rows


def _canon(name: str) -> str:
    text = name.strip().casefold()
    text = re.sub(r"\s*\([a-z]{3}\)", "", text)
    return " ".join(text.split())


def _cell(raw: Mapping[str, str], *names: str) -> str:
    for name in names:
        if raw.get(name):
            return raw[name]
    return ""


def _money_cell(raw: Mapping[str, str], *names: str) -> Decimal:
    for name in names:
        if raw.get(name) not in (None, ""):
            return money(raw[name])
    return Decimal(0)


def _box_from_label(label: str) -> str:
    folded = label.casefold()
    pairs = (
        ("13.1", "disposal"),
        ("13.2", "proceed"),
        ("13.3", "cost"),
        ("13.4", "gain"),
        ("13.5", "loss"),
        ("17", "income"),
        ("18", "expense"),
        ("21", "description"),
    )
    for number, word in pairs:
        if word in folded:
            return number
    return ""


def _read(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")
