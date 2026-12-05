# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tax year page layout. Made-up figures only."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from bittytax.web.report_files import catalogue
from bittytax.web.tax_year_view import (
    DASH,
    checklist_groups,
    figure_cells,
    money_label,
    report_rows,
    tax_year_chart,
    tax_year_layout,
)


def _model() -> dict:
    return {
        "period": {
            "kind": "tax",
            "year": 2026,
            "start": "2025-04-06",
            "end": "2026-04-05",
            "label": "2025/26",
        },
        "figures": {
            "capital_gains": "-1234.50",
            "income": "200.00",
            "costs": "15.00",
            "other_gains": "",
            "gifts": "0.00",
        },
        "months": [
            {"key": "2025-05", "label": "May 2025", "gain": "900.00"},
            {"key": "2026-02", "label": "Feb 2026", "gain": "-2134.50"},
        ],
        "checklist": {
            "items": [
                {
                    "category_label": "Missing cost",
                    "name": "Sample coin",
                    "detail": "No cost basis",
                    "href": "/missing-cost",
                    "blocking": "yes",
                },
                {
                    "category_label": "Missing cost",
                    "name": "Other coin",
                    "detail": "No cost basis",
                    "href": "/missing-cost",
                    "blocking": "yes",
                },
                {
                    "category_label": "Accepted gaps",
                    "name": "Closed lender",
                    "detail": "Accepted gap",
                    "href": "",
                    "blocking": "no",
                },
            ]
        },
        "downloads": catalogue(),
    }


def test_header_figures_and_checklist() -> None:
    layout = tax_year_layout(_model(), 1234)
    assert layout["title"] == "2025-26 tax year"
    assert layout["date_range"] == "6 Apr 2025 \u2013 5 Apr 2026"
    assert layout["deadline"] == "31 Jan 2027"
    assert layout["transactions"] == "1,234 transactions"
    figures = layout["figures"]
    assert figures["capital_gains"]["value"] == "-\u00a31,234.50"
    assert figures["capital_gains"]["tone"] == "neg"
    assert figures["income"]["value"] == "\u00a3200.00"
    assert figures["other_gains"]["value"] == DASH
    assert figures["gifts"]["value"] == "\u00a30.00"
    groups = layout["checklist"]
    assert [group["icon"] for group in groups] == ["warn", "pending"]
    assert groups[0]["title"] == "Missing cost: 2 items to review"
    assert groups[0]["subtitle"] == "Sample coin. No cost basis."
    assert len(groups[0]["items"]) == 2


def test_chart_has_twelve_months_and_signed_bars() -> None:
    svg = tax_year_chart(
        [("2025-05", Decimal("900")), ("2026-02", Decimal("-2134.5"))], date(2025, 4, 6)
    )
    assert svg.startswith('<svg class="ty-chart-svg"')
    assert svg.count('class="ty-xlabel"') == 12
    assert svg.count('class="ty-bar gain"') == 11
    assert svg.count('class="ty-bar loss"') == 1
    assert "\u00a3900" in svg
    assert "-\u00a32.1k" in svg
    assert ">2025</text>" in svg and ">2026</text>" in svg
    assert "Feb 2026: -\u00a32,134.50" in svg
    assert tax_year_chart([], date(2025, 4, 6)) == ""
    assert tax_year_chart([("2025-05", Decimal(0))], date(2025, 4, 6)) == ""


def test_reports_link_existing_exports_only() -> None:
    rows = report_rows(catalogue(), "tax_year=2026")
    assert rows["top"][0]["href"] == "/reports/files/hmrc-summary.pdf?tax_year=2026"
    assert rows["top"][1]["href"] == "/reports/files/complete.pdf?tax_year=2026"
    titles = [item["title"] for item in rows["more"]]
    assert titles[0] == "Capital Gains Report"
    assert "Beginning of Year Holdings Report" in titles
    capital = rows["more"][0]["links"]
    assert capital[0]["href"] == "/reports/files/capital-gains.csv?tax_year=2026"
    assert capital[1]["href"] == "/reports/files/capital-gains.xlsx?tax_year=2026"
    balances = [item for item in rows["extra"] if item["slug"] == "wallet-balances"][0]
    assert [link["label"] for link in balances["links"]] == ["CSV", "XLS", "PDF"]
    assert not balances["links"][0]["href"]
    assert balances["links"][2]["href"] == "/reports/files/wallet-balances.pdf?tax_year=2026"
    assert len(rows["extra"]) == 5


def test_the_costs_cell_uses_the_fees_only_tile() -> None:
    figures = {"costs": "1799.00", "capital_gains": "20.00"}
    cells = figure_cells(figures, "tax_year=2026", {"fees": "9.75", "disposal_costs": "1789.25"})
    assert cells["costs"]["value"] == "\u00a39.75"
    tile = {"fees": "9.75", "disposal_fees": "2.50", "transfer_fees": "0.75"}
    tile["income_futures"] = "6.50"
    parts = figure_cells(figures, "tax_year=2026", tile)["costs"]["parts"]
    assert [part["label"] for part in parts] == [
        "Fees on disposals",
        "Network fees on transfers (disposal of fee token)",
        "Income and futures expenses",
    ]
    assert [part["value"] for part in parts] == ["\u00a32.50", "\u00a30.75", "\u00a36.50"]
    assert parts[1]["note"].startswith("Already counted in gains as a small disposal")
    assert not parts[0]["note"]
    assert cells["disposal_costs"]["value"] == "\u00a31,789.25"
    assert cells["disposal_costs"]["href"] == "/reports/files/capital-gains.csv?tax_year=2026"
    assert figure_cells(figures, "tax_year=2026")["costs"]["value"] == "\u00a31,799.00"


def test_the_gifts_cell_uses_the_outgoing_only_tile() -> None:
    figures = {"gifts": "144.00"}
    cells = figure_cells(figures, "tax_year=2026", None, {"total": "24.00", "count": 6})
    assert cells["gifts"]["value"] == "\u00a324.00"
    assert cells["gifts"]["href"] == "#ty-gift-rows"
    assert cells["gifts"]["count"] == "6 rows"
    old = figure_cells(figures, "tax_year=2026")["gifts"]
    assert old["value"] == "\u00a3144.00"
    assert old["href"] == "/reports/files/gifts.csv?tax_year=2026"


def test_missing_values_are_dashes() -> None:
    assert money_label(None) == DASH
    cells = figure_cells({}, "tax_year=2026")
    assert all(cell["value"] == DASH for cell in cells.values())
    assert not checklist_groups([])
