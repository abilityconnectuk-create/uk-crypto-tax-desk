# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Koinly-matching tax-year tiles. Made-up figures only."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict

from bittytax.web import bridge
from bittytax.web.bridge import koinly_matching_tiles
from bittytax.web.tax_year_view import apply_koinly_matching, figure_cells


def _layout() -> Dict[str, Any]:
    cells = figure_cells(
        {
            "capital_gains": "1",
            "income": "2",
            "costs": "3",
            "other_gains": "4",
            "gifts": "5",
        },
        "tax_year=2025",
        {"fees": "1", "disposal_costs": "9"},
        {"total": "5", "count": 2},
    )
    return {
        "figures": cells,
        "query": "tax_year=2025",
        "gift_rows": [{"x": 1}],
    }


def _matching(gbp: bool) -> Dict[str, Any]:
    usd = {
        "capital_gains": Decimal("100"),
        "income": Decimal("50"),
        "costs": Decimal("10"),
        "other_gains": Decimal("-20"),
        "gifts": Decimal("4"),
    }
    rate = Decimal("0.5") if gbp else None
    return {
        "label": "2024-25",
        "usd": usd,
        "gbp": {key: amount * rate for key, amount in usd.items()} if rate else None,
        "indicative": {key: amount * Decimal("0.4") for key, amount in usd.items()},
        "rate": Decimal("0.4"),
        "rates_report": {"missing_rows": 0, "undated": []},
        "adjustments": 0,
    }


def test_apply_koinly_matching_with_rate() -> None:
    layout = _layout()
    apply_koinly_matching(layout, _matching(gbp=True))
    cells = layout["figures"]

    assert cells["capital_gains"]["value"] == "£50.00"
    assert cells["income"]["value"] == "£25.00"
    assert cells["costs"]["value"] == "£5.00"
    assert cells["other_gains"]["value"] == "-£10.00"
    assert cells["gifts"]["value"] == "£2.00"

    assert cells["other_gains"]["tone"] == "neg"
    assert cells["capital_gains"]["tone"] == ""

    assert cells["capital_gains"]["usd"] == "US$100.00; one-rate cross-check £40.00"
    assert cells["other_gains"]["usd"] == "-US$20.00; one-rate cross-check -£8.00"

    assert cells["capital_gains"]["href"] == "/reports/bridge?tax_year=2025"

    assert cells["disposal_costs"]["value"] == ""
    assert not cells["costs"]["parts"]
    assert "count" not in cells["gifts"]
    assert not layout["gift_rows"]

    assert layout["matching"]["title"] == "Koinly-matching figures for 2024-25"
    assert "Bank of England daily rate" in layout["matching"]["text"]


def test_apply_koinly_matching_without_rate() -> None:
    layout = _layout()
    apply_koinly_matching(layout, _matching(gbp=False))
    cells = layout["figures"]

    assert cells["capital_gains"]["value"] == "US$100.00"
    assert cells["income"]["value"] == "US$50.00"
    assert cells["costs"]["value"] == "US$10.00"
    assert cells["other_gains"]["value"] == "-US$20.00"
    assert cells["gifts"]["value"] == "US$4.00"

    assert cells["other_gains"]["tone"] == "neg"
    assert cells["capital_gains"]["tone"] == ""

    assert cells["capital_gains"]["usd"] == ""
    assert cells["other_gains"]["usd"] == ""

    assert cells["capital_gains"]["href"] == "/reports/bridge?tax_year=2025"

    assert cells["disposal_costs"]["value"] == ""
    assert not cells["costs"]["parts"]
    assert "count" not in cells["gifts"]
    assert not layout["gift_rows"]

    assert layout["matching"]["title"] == "Koinly-matching figures for 2024-25"
    assert "no rates file loaded" in layout["matching"]["text"]


def test_koinly_matching_tiles_unsupported_year(tmp_path: Path) -> None:
    assert bridge.koinly_matching_tiles(tmp_path, 2027) is None


def test_koinly_matching_tiles_no_mirror(tmp_path: Path) -> None:
    assert bridge.koinly_matching_tiles(tmp_path, 2025) is None


def test_page_model_switches_only_mirror_years(tmp_path: Path) -> None:
    folder = tmp_path / "koinly-mirror" / "2024-25"
    folder.mkdir(parents=True)
    head = "Report\n\n"
    (folder / "x_transaction_history.csv").write_text(
        head + "Date,Type,Tag,Net Value (USD),Fee Value (USD)\n2025-01-01,transfer,,0,3.00\n",
        encoding="utf-8",
    )
    (folder / "x_capital_gains_report.csv").write_text(
        head + "Date Sold,Gain / loss,Notes\n2025-01-02,10.00,\n", encoding="utf-8"
    )
    (tmp_path / "bridge-reference.json").write_text(
        '{"2024-25": {"gbp_per_usd": "0.5"}}', encoding="utf-8"
    )
    (tmp_path / "rates.csv").write_text(
        "date,rate\n2025-01-01,0.4\n2025-01-02,0.6\n", encoding="utf-8"
    )
    (tmp_path / "desk-settings.json").write_text(
        '{"usd_gbp_rates_csv": "rates.csv"}', encoding="utf-8"
    )
    found = koinly_matching_tiles(tmp_path, 2025)
    assert found is not None
    assert found["usd"]["capital_gains"] == Decimal("10")
    assert found["usd"]["costs"] == Decimal("3")
    assert found["gbp"]["capital_gains"] == Decimal("6.0")
    assert found["gbp"]["costs"] == Decimal("1.2")
    assert found["indicative"]["capital_gains"] == Decimal("5.0")
    assert koinly_matching_tiles(tmp_path, 2027) is None
