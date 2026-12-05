# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Layout for the tax year page. It only formats figures the desk already has."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, MutableMapping, Optional, Sequence, Tuple

from .koinly_mirror import BUYBACK_LABEL

DASH = "\u2014"
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LEFT, _RIGHT, _TOP, _PLOT, _WIDTH = 56.0, 8.0, 12.0, 150.0, 560.0
_PRIMARY = ("capital-gains", "income", "other-gains", "gifts", "expenses", "holdings")
_TITLES = {
    "capital-gains": "Capital Gains Report",
    "income": "Income Report",
    "other-gains": "Other Gains Report",
    "gifts": "Gifts, Donations & Lost Assets",
    "expenses": "Expenses Report",
    "holdings": "Beginning of Year Holdings Report",
}
_TOP_REPORTS = ("hmrc-summary", "complete")


def tax_year_layout(model: Mapping[str, Any], transaction_count: Optional[int]) -> Dict[str, Any]:
    """Header, checklist, figure cells, chart and report rows for the tax year page."""
    period = model["period"]
    start = date.fromisoformat(str(period["start"]))
    end = date.fromisoformat(str(period["end"]))
    year = int(period["year"])
    query = _query(period)
    figures = model.get("figures") or {}
    return {
        "title": _title(period, start, end),
        "date_range": f"{_day(start)} \u2013 {_day(end)}",
        "deadline": _short_deadline(year),
        "transactions": _count(transaction_count),
        "query": query,
        "checklist": checklist_groups((model.get("checklist") or {}).get("items") or []),
        "figures": figure_cells(figures, query, model.get("tile_costs"), model.get("tile_gifts")),
        "gift_rows": list((model.get("tile_gifts") or {}).get("rows") or []),
        "chart": tax_year_chart(_points(model.get("months") or []), start),
        "reports": report_rows(model.get("downloads") or [], query),
    }


def checklist_groups(items: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """One expandable row per checklist category, in the checklist's own order."""
    groups: Dict[str, Dict[str, Any]] = {}
    for item in items:
        label = str(item.get("category_label") or item.get("category") or "Other")
        group = groups.setdefault(label, {"label": label, "items": [], "blocking": False})
        group["items"].append(item)
        group["blocking"] = group["blocking"] or item.get("blocking") == "yes"
    rows = []
    for group in groups.values():
        first = group["items"][0]
        count = len(group["items"])
        rows.append(
            {
                "title": f"{group['label']}: {count} item{'' if count == 1 else 's'} to review",
                "subtitle": _join(first.get("name"), first.get("detail")),
                "icon": "warn" if group["blocking"] else "pending",
                "items": [
                    {
                        "text": _join(item.get("name"), item.get("detail")),
                        "href": str(item.get("href") or ""),
                    }
                    for item in group["items"]
                ],
            }
        )
    return rows


def figure_cells(
    figures: Mapping[str, Any],
    query: str,
    tile: Optional[Mapping[str, Any]] = None,
    gifts: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    """The five figure cells and the disposal cost line, as pounds. Missing is an em dash.

    ``tile`` holds the display-only costs: ``fees`` (fees and allowable expenses, no cost
    basis) and ``disposal_costs`` (the allowable cost of disposals). ``gifts`` holds the
    display-only gifts tile (``total``, ``count``): outgoing gifts, donations, lost and stolen.
    Without them the cells fall back to the snapshot figures.
    """
    shown = dict(figures)
    if tile is not None:
        shown["costs"] = tile.get("fees")
        shown["disposal_costs"] = tile.get("disposal_costs")
    if gifts is not None:
        shown["gifts"] = gifts.get("total")
    links = {
        "capital_gains": f"/reports/complete?{query}",
        "income": f"/income?{query}",
        "costs": f"/reports/files/expenses.csv?{query}",
        "other_gains": f"/futures?{query}",
        "gifts": f"/reports/files/gifts.csv?{query}",
        "disposal_costs": f"/reports/files/capital-gains.csv?{query}",
    }
    cells: Dict[str, Dict[str, Any]] = {}
    for key, href in links.items():
        amount = _amount(shown.get(key))
        tone = ""
        if amount is not None and amount < 0:
            tone = "neg"
        cells[key] = {"value": money_label(amount), "tone": tone, "href": href}
    if tile is not None:
        cells["costs"]["parts"] = _cost_parts(tile)
    if gifts is not None:
        count = int(gifts.get("count") or 0)
        cells["gifts"]["href"] = "#ty-gift-rows"
        cells["gifts"]["count"] = f"{count} row{'' if count == 1 else 's'}"
    return cells


def apply_koinly_matching(layout: MutableMapping[str, Any], matching: Mapping[str, Any]) -> None:
    """Show the Koinly-matching tiles in place of the desk engine's, on a copy of the cells only.

    ``matching`` comes from ``bridge.koinly_matching_tiles``. Pounds are converted per row at the
    Bank of England daily rate; the one-rate figure is a cross-check beside the dollars. Without
    a rates file the dollar figure is shown. The snapshot figures are not touched.
    """
    usd = matching["usd"]
    gbp = matching.get("gbp")
    indicative = matching.get("indicative")
    cells = layout["figures"]
    for key, amount in usd.items():
        cell = cells[key]
        shown = gbp[key] if gbp else amount
        cell["value"] = money_label(shown) if gbp else _usd_label(amount)
        cell["tone"] = "neg" if shown < 0 else ""
        cell["usd"] = _usd_label(amount) if gbp else ""
        if gbp and indicative:
            cell["usd"] += f"; one-rate cross-check {money_label(indicative[key])}"
        cell["href"] = f"/reports/bridge?{layout['query']}"
    cells["disposal_costs"]["value"] = ""
    cells["costs"]["parts"] = []
    cells["gifts"].pop("count", None)
    layout["gift_rows"] = []
    report = matching.get("rates_report") or {}
    where = (
        "US$ converted to pounds row by row at the Bank of England daily rate (XUDLUSS)"
        if gbp
        else "in US dollars, no rates file loaded"
    )
    gaps = ""
    if report.get("missing_rows"):
        gaps += f" {report['missing_rows']} row(s) had no rate and are left out."
    if report.get("undated"):
        gaps += " Some Koinly changes after the export have no date and use the one-rate figure."
    if report.get("approximate"):
        gaps += (
            f" {len(report['approximate'])} row(s) of the Koinly changes after the export carry"
            " a period-end date, so their pounds are approximate."
        )
    if report.get("buyback_rows"):
        gaps += f" {BUYBACK_LABEL}: 30-day matches convert cost at the buy-back date's rate."
    layout["matching"] = {
        "title": f"Koinly-matching figures for {matching['label']}",
        "text": (
            f"Taken from Koinly's own rows ({where}).{gaps} They are not the desk engine's"
            " figures, which are on the Reconcile with Koinly page. As in Koinly, capital gains"
            " includes its other gains. The report downloads, the tax report, Ready to file and"
            " Mark as done use these figures; the chart, holdings, balances, pools and the"
            " enquiry bundle stay on the desk engine."
        ),
    }


def _usd_label(amount: Decimal) -> str:
    text = f"US${abs(amount):,.2f}"
    return f"-{text}" if amount < 0 else text


_COST_PARTS = (
    ("disposal_fees", "Fees on disposals", ""),
    (
        "transfer_fees",
        "Network fees on transfers (disposal of fee token)",
        "Already counted in gains as a small disposal; shown here for comparison with Koinly only.",
    ),
    ("income_futures", "Income and futures expenses", ""),
)


def _cost_parts(tile: Mapping[str, Any]) -> List[Dict[str, str]]:
    """The three sub-lines under the costs tile total."""
    return [
        {"label": label, "value": money_label(_amount(tile.get(key))), "note": note}
        for key, label, note in _COST_PARTS
    ]


def report_rows(downloads: Sequence[Mapping[str, Any]], query: str) -> Dict[str, Any]:
    """Top PDF rows, the main 'More reports' list and the extra ones behind a toggle."""
    by_slug = {str(item.get("slug")): item for item in downloads}
    top = []
    for slug in _TOP_REPORTS:
        item = by_slug.get(slug)
        top.append(
            {
                "slug": slug,
                "href": (
                    f"/reports/files/{slug}.pdf?{query}"
                    if item and "pdf" in (item.get("formats") or [])
                    else ""
                ),
            }
        )
    primary = [_more(slug, by_slug.get(slug), query) for slug in _PRIMARY]
    extra = [
        _more(str(item.get("slug")), item, query)
        for item in downloads
        if item.get("slug") not in _PRIMARY and item.get("slug") not in _TOP_REPORTS
    ]
    return {"top": top, "more": primary, "extra": extra}


def money_label(amount: Optional[Decimal]) -> str:
    """Pounds with thousands commas and pence. None is an em dash."""
    if amount is None:
        return DASH
    text = f"\u00a3{abs(amount):,.2f}"
    return f"-{text}" if amount < 0 else text


def tax_year_chart(points: Sequence[Tuple[str, Decimal]], start: date) -> str:
    """Inline chart of capital gains by month, April to March. Empty when every month is zero."""
    slots = _slots(points, start)
    gains = [gain for _year, _month, gain in slots]
    if all(gain == 0 for gain in gains):
        return ""
    high = max([*gains, Decimal(0)])
    low = min([*gains, Decimal(0)])
    span = (high - low) or Decimal(1)

    def y_of(value: Decimal) -> float:
        return _TOP + float((high - value) / span) * _PLOT

    zero = y_of(Decimal(0))
    parts = [
        '<svg class="ty-chart-svg" viewBox="0 0 560 230" role="img" '
        'aria-label="Capital gains by month">'
    ]
    parts.extend(_guides(y_of(high), zero, y_of(low), high, low))
    slot_w = (_WIDTH - _LEFT - _RIGHT) / 12
    label_y = _TOP + _PLOT + 16
    for index, (year, month, gain) in enumerate(slots):
        centre = _LEFT + slot_w * index + slot_w / 2
        parts.append(
            _bar(centre, slot_w * 0.55, y_of(gain), zero, gain, f"{_MONTHS[month - 1]} {year}")
        )
        parts.append(
            f'<text class="ty-xlabel" x="{_r(centre)}" y="{_r(label_y)}" '
            f'text-anchor="middle">{_MONTHS[month - 1]}</text>'
        )
    parts.extend(_brackets(slot_w, label_y + 12, start.year))
    parts.append("</svg>")
    return "".join(parts)


def _slots(points: Sequence[Tuple[str, Decimal]], start: date) -> List[Tuple[int, int, Decimal]]:
    totals: Dict[Tuple[int, int], Decimal] = {}
    for key, gain in points:
        try:
            year_text, month_text = str(key).split("-")[:2]
            spot = (int(year_text), int(month_text))
        except ValueError:
            continue
        totals[spot] = totals.get(spot, Decimal(0)) + Decimal(gain)
    slots = []
    for step in range(12):
        month = (start.month - 1 + step) % 12 + 1
        year = start.year + (start.month - 1 + step) // 12
        slots.append((year, month, totals.get((year, month), Decimal(0))))
    return slots


def _guides(top: float, zero: float, bottom: float, high: Decimal, low: Decimal) -> List[str]:
    right = _WIDTH - _RIGHT
    parts = [
        f'<line class="ty-grid" x1="{_r(_LEFT)}" y1="{_r(y)}" x2="{_r(right)}" y2="{_r(y)}"/>'
        for y in (top, bottom)
    ]
    parts.append(
        f'<line class="ty-zero" x1="{_r(_LEFT)}" y1="{_r(zero)}" '
        f'x2="{_r(right)}" y2="{_r(zero)}"/>'
    )
    labels = [(top, high), (zero, Decimal(0)), (bottom, low)]
    for y, value in labels:
        if value == 0 and y != zero:
            continue
        parts.append(
            f'<text class="ty-ylabel" x="{_r(_LEFT - 6)}" y="{_r(y + 4)}" '
            f'text-anchor="end">{_compact(value)}</text>'
        )
    return parts


def _bar(centre: float, width: float, y: float, zero: float, gain: Decimal, label: str) -> str:
    top, height = (y, zero - y) if gain >= 0 else (zero, y - zero)
    kind = "loss" if gain < 0 else "gain"
    return (
        f'<rect class="ty-bar {kind}" x="{_r(centre - width / 2)}" y="{_r(top)}" '
        f'width="{_r(width)}" height="{_r(max(height, 0.0))}" rx="2">'
        f"<title>{label}: {money_label(gain)}</title></rect>"
    )


def _brackets(slot_w: float, y: float, first_year: int) -> List[str]:
    parts = []
    for first, last, caption in ((0, 8, first_year), (9, 11, first_year + 1)):
        left = _LEFT + slot_w * first + 2
        right = _LEFT + slot_w * (last + 1) - 2
        parts.append(
            f'<path class="ty-bracket" d="M {_r(left)} {_r(y)} L {_r(left)} {_r(y + 5)} '
            f'L {_r(right)} {_r(y + 5)} L {_r(right)} {_r(y)}"/>'
        )
        parts.append(
            f'<text class="ty-yearcap" x="{_r((left + right) / 2)}" y="{_r(y + 19)}" '
            f'text-anchor="middle">{caption}</text>'
        )
    return parts


def _compact(value: Decimal) -> str:
    size = abs(value)
    if size < 1000:
        body = f"\u00a3{int(size.quantize(Decimal(1))):,}"
    elif size < 1000000:
        body = f"\u00a3{_one_place(size / 1000)}k"
    else:
        body = f"\u00a3{_one_place(size / 1000000)}m"
    return f"-{body}" if value < 0 else body


def _one_place(value: Decimal) -> str:
    text = str(value.quantize(Decimal("0.1")))
    return text[:-2] if text.endswith(".0") else text


def _r(value: float) -> str:
    return f"{value:.1f}"


def _more(slug: str, item: Optional[Mapping[str, Any]], query: str) -> Dict[str, Any]:
    formats = list((item or {}).get("formats") or [])
    links = []
    for fmt, label in (("csv", "CSV"), ("xlsx", "XLS"), ("pdf", "PDF")):
        if fmt == "pdf" and fmt not in formats:
            continue
        href = f"/reports/files/{slug}.{fmt}?{query}" if fmt in formats else ""
        links.append({"label": label, "href": href})
    title = _TITLES.get(slug) or str((item or {}).get("title") or slug)
    return {"slug": slug, "title": title, "links": links, "available": bool(item)}


def _points(months: Sequence[Mapping[str, Any]]) -> List[Tuple[str, Decimal]]:
    points = []
    for row in months:
        amount = _amount(row.get("gain"))
        if amount is not None and row.get("key"):
            points.append((str(row["key"]), amount))
    return points


def _amount(value: Any) -> Optional[Decimal]:
    if value is None or str(value).strip() in {"", DASH}:
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("\u00a3", ""))
    except InvalidOperation:
        return None


def _title(period: Mapping[str, Any], start: date, end: date) -> str:
    if period.get("kind") == "custom":
        return f"{_day(start)} to {_day(end)}"
    return f"{start.year}-{end.year % 100:02d} tax year"


def _short_deadline(year: int) -> str:
    return f"31 Jan {year + 1}"


def _day(when: date) -> str:
    return f"{when.day} {_MONTHS[when.month - 1]} {when.year}"


def _count(value: Optional[int]) -> str:
    if value is None:
        return ""
    return f"{value:,} transaction{'' if value == 1 else 's'}"


def _join(name: Any, detail: Any) -> str:
    parts = [str(part).strip().rstrip(".") for part in (name, detail) if str(part or "").strip()]
    return ". ".join(parts) + ("." if parts else "")


def _query(period: Mapping[str, Any]) -> str:
    query = f"tax_year={period['year']}"
    if period.get("kind") == "custom":
        query += f"&period=custom&start={period['start']}&end={period['end']}"
    return query
