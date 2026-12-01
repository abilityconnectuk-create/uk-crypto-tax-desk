# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""A Koinly "Gain / loss" column is read as the gain, never as the token amount."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

import pytest

from bittytax.web.koinly_check import parse_complete, parse_summary
from bittytax.web.koinly_compare import compare_desk, store_report_files
from bittytax.web.koinly_csv import canon, read_report_rows
from bittytax.web.report_io import write_json

_TITLE = "Capital gains report 2024 - 25\n\n"


class _Desk:
    """A desk with one made-up disposal."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def all_rows(self) -> List[Dict[str, Any]]:
        # load_bundle ignores desk.report() when the ledger is empty.
        return [
            {
                "type": "Trade",
                "date": "2025-06-01",
                "sell_asset": "ETH",
                "wallet": "Sample",
            }
        ]

    def report(self, year: int) -> Dict[str, Any]:
        del year
        return {
            "disposals": [
                {
                    "date_iso": "2025-06-01",
                    "asset": "ETH",
                    "quantity": "542530.71",
                    "cost": "64.00",
                    "fees": "0",
                    "proceeds": "144.00",
                    "gain": "80.00",
                    "disposal_type": "Section 104",
                }
            ],
            "income": {"rows": []},
            "pools": {"end": [], "start": []},
            "summary": {},
        }


@pytest.mark.parametrize(
    "name",
    [
        "Gain",
        "Gain (USD)",
        "Gain (GBP)",
        "Gain / loss",
        "Gain/loss",
        "Gain / loss (USD)",
        "Gain/Loss (GBP)",
    ],
)
def test_gain_and_gain_loss_names_mean_the_same_column(name: str) -> None:
    assert canon(name) == "gain"


@pytest.mark.parametrize("gain_name", ["Gain / loss (GBP)", "Gain/loss (GBP)", "Gain (GBP)"])
def test_capital_gains_in_pounds_use_the_gain_not_the_amount(
    tmp_path: Path, gain_name: str
) -> None:
    capital = (
        _TITLE
        + f"Date Sold,Asset,Amount,Cost (GBP),Proceeds (GBP),{gain_name},Description\n"
        + "2025-06-01,ETH,542530.71,64,144,80,sample\n"
    )
    assert read_report_rows(capital)[0]["asset"] == "ETH"
    store_report_files(tmp_path, 2026, {"capital_gains": capital.encode("utf-8")})
    board = compare_desk(_Desk(tmp_path), 2026, Decimal("0.01"))
    eth = next(
        row for row in board["rows"] if row["asset"] == "ETH" and row["report"] == "Capital gains"
    )
    assert eth["koinly"] == "80.00"
    assert eth["status"] == "matched"


def test_capital_gains_in_dollars_use_the_gain_not_the_quantity(tmp_path: Path) -> None:
    write_json(tmp_path / "price-cache.json", {"USD|2025-06-01": {"price": "0.80"}})
    capital = (
        _TITLE
        + "Date Sold,Asset,Quantity,Cost (USD),Proceeds (USD),Gain / loss,Description\n"
        + "2025-06-01,ETH,542530.71,80,180,100,sample\n"
    )
    store_report_files(tmp_path, 2026, {"capital_gains": capital.encode("utf-8")})
    board = compare_desk(_Desk(tmp_path), 2026, Decimal("0.01"))
    eth = next(
        row for row in board["rows"] if row["asset"] == "ETH" and row["report"] == "Capital gains"
    )
    assert eth["koinly_usd"] == "100"
    assert eth["koinly"] == "80.00"
    assert eth["status"] == "matched"


def test_the_summary_reads_a_gain_loss_column() -> None:
    summary = (
        "Capital gains summary 2024 - 25\n\n"
        "Currency,Amount,Cost basis (GBP),Proceeds (GBP),Gain / loss (GBP)\n"
        "ETH,542530.71,64,144,80\n"
    )
    parsed = parse_summary(summary)
    assert parsed["ETH"]["gain"] == 80
    assert parsed["ETH"]["cost"] == 64
    assert parsed["ETH"]["proceeds"] == 144


@pytest.mark.parametrize("gain_name", ["Gain/loss", "Gain / loss (GBP)"])
def test_the_complete_report_keeps_rows_with_a_gain_loss_column(gain_name: str) -> None:
    complete = (
        "\ufeffComplete tax report 2024 - 25\n\n"
        f"Date,Type,Sent Amount,Sent Currency,Sent Cost Basis,Net Value,{gain_name},Description\n"
        "2025-06-01,exchange,542530.71,ETH,64,144,80,sample\n"
    )
    totals, rows = parse_complete(complete)
    assert len(rows) == 1
    assert rows[0]["asset"] == "ETH"
    assert rows[0]["gain"] == "80"
    assert rows[0]["amount"] == "542530.71"
    assert totals["ETH"]["gain"] == 80


def test_a_plain_gain_column_still_works_in_the_complete_report() -> None:
    complete = (
        "Date,Type,Sent Currency,Sent Cost Basis,Net Value,Gain (GBP),Description\n"
        "2025-06-01,exchange,ETH,64,144,80,sample\n"
    )
    _totals, rows = parse_complete(complete)
    assert rows[0]["gain"] == "80"
