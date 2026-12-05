# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""The tax report page: year, status, checklist, tiles, chart and snapshots."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..config import config
from .bridge import koinly_matching_tiles
from .errors import DeskError
from .filing import readiness
from .koinly_reports import LABEL
from .koinly_reports import figures as mirror_figures
from .koinly_reports import mirror_data
from .report_files import (
    bundle_figures,
    catalogue,
    gains_by_month,
    load_bundle,
    tile_costs,
    tile_gifts,
)
from .report_io import BANNER, pence, read_json, unconfirmed_lines, write_json
from .tax_year_view import apply_koinly_matching, tax_year_layout
from .taxyear import tax_year_containing

FIRST_ENDING_YEAR = 2020
_SNAPSHOTS = "report-snapshots.json"


def tax_years(today: date) -> List[Dict[str, Any]]:
    """2019/20 through the tax year that contains ``today``. The current year is ongoing."""
    current = tax_year_containing(today)
    rows = []
    for ending in range(FIRST_ENDING_YEAR, current + 1):
        label = config.format_tax_year(ending)
        ongoing = ending == current
        rows.append(
            {
                "year": ending,
                "label": label,
                "ongoing": ongoing,
                "option": f"{label} (Ongoing)" if ongoing else label,
            }
        )
    return rows


def resolve_period(
    today: date,
    year_text: str = "",
    period: str = "",
    start_text: str = "",
    end_text: str = "",
) -> Dict[str, Any]:
    """A tax year, or a custom range. The current tax year is marked ongoing."""
    if period == "custom":
        start = _day(start_text, "Enter the start of the custom period.")
        end = _day(end_text, "Enter the end of the custom period.")
        if end < start:
            raise DeskError("The custom period ends before it starts.")
        ending = tax_year_containing(end)
        return {
            "kind": "custom",
            "year": ending,
            "start": start,
            "end": end,
            "label": f"{start.isoformat()} to {end.isoformat()}",
            "ongoing": False,
        }
    ending = int(year_text) if str(year_text).isdigit() else tax_year_containing(today)
    if ending < FIRST_ENDING_YEAR or ending > tax_year_containing(today):
        raise DeskError("Choose a tax year from 2019/20 up to the current year.")
    start = config.get_tax_year_start(ending)
    end = config.get_tax_year_end(ending)
    current = ending == tax_year_containing(today)
    return {
        "kind": "tax",
        "year": ending,
        "start": start,
        "end": end,
        "label": config.format_tax_year(ending),
        "ongoing": current,
    }


def page_model(
    desk: Any, period: Mapping[str, Any], today: Optional[date] = None
) -> Dict[str, Any]:
    """Everything the tax report page shows for one period."""
    when = today or date.today()
    start = period["start"]
    end = period["end"]
    year = int(period["year"])
    bundle = load_bundle(desk, start, end, year)
    figures = bundle_figures(bundle)
    mirror = mirror_data(desk.root, year) if period["kind"] == "tax" else None
    if mirror is not None:
        figures = mirror_figures(mirror)
    months = gains_by_month(bundle)
    shots = snapshots(desk.root)
    latest = _latest(shots, period)
    status = "Done" if _same_figures(latest, figures) else "In progress"
    lines = unconfirmed_lines(year)
    checklist = readiness(desk, year, when)
    model = {
        "period": {
            "kind": period["kind"],
            "year": year,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "label": period["label"],
            "ongoing": bool(period.get("ongoing")),
        },
        "years": tax_years(when),
        "status": status,
        "marked_at": (
            "" if latest is None or status != "Done" else str(latest.get("marked_at") or "")
        ),
        "checklist": checklist,
        "figures": figures,
        "basis": LABEL if mirror is not None else "",
        "tile_costs": tile_costs(bundle),
        "tile_gifts": tile_gifts(bundle),
        "months": [
            {"key": key, "label": _month_label(key), "gain": pence(amount)}
            for key, amount in months
        ],
        "chart": month_chart(months),
        "snapshots": list(reversed(shots)),
        "deadline": filing_deadline(year),
        "banner": BANNER,
        "unconfirmed": lines[1] if len(lines) > 1 else "",
        "downloads": catalogue(),
        "transactions_href": _transactions_href(period),
        "notes": {
            "other_gains": "Futures, derivatives and miscellaneous income. Not capital gains.",
            "gifts": (
                "Gifts you sent, charity donations and lost or stolen assets only. Gifts received"
                " are acquisitions and are not counted."
            ),
            "costs": (
                "Fees and allowable expenses only: transaction and network fees on disposals and"
                " transfers, income expenses, and futures trading and funding fees. The cost of"
                " the tokens you sold is not included; it is shown under capital gains."
            ),
        },
    }
    layout = tax_year_layout(model, len(bundle.get("rows") or []))
    matching = koinly_matching_tiles(desk.root, year) if period["kind"] == "tax" else None
    if matching is not None:
        apply_koinly_matching(layout, matching)
    model["layout"] = layout
    return model


def mark_done(
    root: Path, period: Mapping[str, Any], figures: Mapping[str, str], when: datetime
) -> Dict[str, Any]:
    """Store the figures with a timestamp. The header stays Done while they still match."""
    entry = {
        "marked_at": when.replace(microsecond=0).isoformat(),
        "status": "done",
        "tax_year": int(period["year"]),
        "kind": str(period["kind"]),
        "start": (
            period["start"].isoformat()
            if hasattr(period["start"], "isoformat")
            else str(period["start"])
        ),
        "end": (
            period["end"].isoformat() if hasattr(period["end"], "isoformat") else str(period["end"])
        ),
        "label": str(period["label"]),
        "figures": {key: str(figures[key]) for key in sorted(figures)},
    }
    rows = snapshots(root)
    rows.append(entry)
    write_json(root / _SNAPSHOTS, rows)
    return entry


def snapshots(root: Path) -> List[Dict[str, Any]]:
    loaded = read_json(root / _SNAPSHOTS, [])
    if not isinstance(loaded, list):
        return []
    return [row for row in loaded if isinstance(row, dict)]


def filing_deadline(ending_year: int) -> str:
    """Online Self Assessment deadline: 31 January after the tax year ends."""
    return f"31 January {ending_year + 1}"


def month_chart(points: Sequence[Tuple[str, Decimal]]) -> str:
    """A bar chart of capital gains by month. The labels are month keys we generate."""
    if not points:
        return ""
    width, height = 800, 220
    left, right, top, bottom = 16, 16, 16, 28
    body = _chart_bars(points, width, height, left, right, top, bottom)
    return (
        '<svg class="chart-svg" viewBox="0 0 800 220" role="img" '
        'aria-label="Capital gains by month">' + body + "</svg>"
    )


def _chart_bars(
    points: Sequence[Tuple[str, Decimal]],
    width: int,
    height: int,
    left: int,
    right: int,
    top: int,
    bottom: int,
) -> str:
    values = [amount for _key, amount in points]
    low = min(values)
    high = max(values)
    if low > 0:
        low = Decimal(0)
    if high < 0:
        high = Decimal(0)
    if low == high:
        high = low + Decimal(1)
    span = high - low
    inner_h = height - top - bottom
    slot = (width - left - right) / len(points)
    bars = []
    for index, (key, amount) in enumerate(points):
        x_pos = left + slot * index + slot * 0.2
        bar_w = slot * 0.6
        y_zero = top + float((high - Decimal(0)) / span) * inner_h
        y_val = top + float((high - amount) / span) * inner_h
        y_pos = min(y_zero, y_val)
        bar_h = max(abs(y_zero - y_val), 1)
        kind = "month-bar loss" if amount < 0 else "month-bar"
        title = f"{_month_label(key)} {pence(amount)}"
        bars.append(
            f'<rect class="{kind}" x="{x_pos:.1f}" y="{y_pos:.1f}" '
            f'width="{bar_w:.1f}" height="{bar_h:.1f}"><title>{title}</title></rect>'
        )
    return "".join(bars)


def _latest(
    rows: Sequence[Mapping[str, Any]], period: Mapping[str, Any]
) -> Optional[Mapping[str, Any]]:
    start = (
        period["start"].isoformat()
        if hasattr(period["start"], "isoformat")
        else str(period["start"])
    )
    end = period["end"].isoformat() if hasattr(period["end"], "isoformat") else str(period["end"])
    found = [
        row
        for row in rows
        if str(row.get("kind")) == str(period["kind"])
        and str(row.get("start")) == start
        and str(row.get("end")) == end
    ]
    if not found:
        return None
    return found[-1]


def _same_figures(latest: Optional[Mapping[str, Any]], figures: Mapping[str, str]) -> bool:
    if latest is None or latest.get("status") != "done":
        return False
    stored = latest.get("figures") or {}
    if not isinstance(stored, Mapping):
        return False
    return all(str(stored.get(key)) == str(value) for key, value in figures.items())


def _transactions_href(period: Mapping[str, Any]) -> str:
    if period["kind"] == "custom":
        start = (
            period["start"].isoformat()
            if hasattr(period["start"], "isoformat")
            else period["start"]
        )
        end = period["end"].isoformat() if hasattr(period["end"], "isoformat") else period["end"]
        return f"/transactions?date_from={start}&date_to={end}"
    return f"/transactions?tax_quick={period['year']}"


def _month_label(key: str) -> str:
    try:
        when = datetime.strptime(key, "%Y-%m")
    except ValueError:
        return key
    return when.strftime("%b %Y")


def _day(value: str, message: str) -> date:
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError as exc:
        raise DeskError(message) from exc
