# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""A missing USD to GBP rate is labelled clearly, and a local rates CSV can be used."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from bittytax.web.desk_settings import load_settings, save_pricing
from bittytax.web.koinly_compare import compare_desk, store_report_files


class _Desk:
    """A desk with made-up rows and one calculator report."""

    def __init__(self, root: Path, rows: List[Dict[str, Any]], report: Dict[str, Any]) -> None:
        self.root = root
        self._rows = rows
        self._report = report

    def all_rows(self) -> List[Dict[str, Any]]:
        return self._rows

    def report(self, tax_year: int) -> Dict[str, Any]:
        del tax_year
        return self._report


def _empty_report() -> Dict[str, Any]:
    return {
        "disposals": [],
        "income": {"rows": []},
        "pools": {"end": [], "start": []},
        "summary": {},
    }


def _capital(asset: str, day: str, note: str) -> bytes:
    return (
        "Date,Asset,Gain (USD),Cost (USD),Proceeds (USD),Description\n"
        f"{day},{asset},50,10,60,{note}\n"
    ).encode("utf-8")


def _save_rates(root: Path, name: str, body: str) -> None:
    (root / name).write_text(body, encoding="utf-8")
    settings = load_settings(root)
    save_pricing(
        root,
        {
            "source_order": ", ".join(settings["source_order"]),
            "trusted_coins": ", ".join(settings["trusted_coins"]),
            "usd_gbp_rates_csv": name,
        },
        "tester",
    )


def test_no_rate_and_no_cache_gives_no_fx_rate(tmp_path: Path) -> None:
    store_report_files(
        tmp_path, 2026, {"capital_gains": _capital("ABC", "2025-05-01", "no rate on file")}
    )
    board = compare_desk(_Desk(tmp_path, [], _empty_report()), 2026, Decimal("1"))
    row = next(item for item in board["rows"] if item["asset"] == "ABC")
    assert row["reason"] == "no FX rate"


def test_missing_price_text_is_kept(tmp_path: Path) -> None:
    store_report_files(
        tmp_path, 2026, {"capital_gains": _capital("ABC", "2025-05-01", "missing price")}
    )
    board = compare_desk(_Desk(tmp_path, [], _empty_report()), 2026, Decimal("1"))
    row = next(item for item in board["rows"] if item["asset"] == "ABC")
    assert row["reason"] == "missing price"


def test_local_csv_converts_usd_row(tmp_path: Path) -> None:
    store_report_files(tmp_path, 2026, {"capital_gains": _capital("ABC", "2025-05-01", "priced")})
    _save_rates(tmp_path, "usd-gbp-rates.csv", "date,rate\n2025-05-01,0.80\n")
    board = compare_desk(_Desk(tmp_path, [], _empty_report()), 2026, Decimal("1"))
    row = next(item for item in board["rows"] if item["asset"] == "ABC")
    assert row["koinly"] == "40.00"
    assert row["koinly_usd"] == "50"
    assert row["rate"] == "0.80"


def test_totals_blank_when_no_rates(tmp_path: Path) -> None:
    store_report_files(
        tmp_path, 2026, {"capital_gains": _capital("ABC", "2025-05-01", "no rate on file")}
    )
    board = compare_desk(_Desk(tmp_path, [], _empty_report()), 2026, Decimal("1"))
    box = next(item for item in board["totals"] if item["id"] == "box|13.4")
    assert box["koinly"] == ""
    assert box["reason"] == "no FX rate"


def test_weekend_uses_the_previous_business_day_rate(tmp_path: Path) -> None:
    """Saturday 7 June 2025 uses Friday's Bank of England rate."""
    store_report_files(
        tmp_path, 2026, {"capital_gains": _capital("ABC", "2025-06-07", "weekend trade")}
    )
    _save_rates(tmp_path, "usd-gbp-rates.csv", "date,rate\n2025-06-06,0.80\n")
    board = compare_desk(_Desk(tmp_path, [], _empty_report()), 2026, Decimal("1"))
    row = next(item for item in board["rows"] if item["asset"] == "ABC")
    assert row["koinly"] == "40.00"
    assert row["rate"] == "0.80"
    assert row["rate_date"] == "2025-06-06"
