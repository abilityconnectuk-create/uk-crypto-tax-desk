# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Income and other-gains rows use the fiat value, never the token amount."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from bittytax.web.koinly_compare import compare_desk, store_report_files
from bittytax.web.report_io import write_json

_INCOME_TITLE = "Income report 2024 - 25\n\n"
_OTHER_TITLE = "Other gains report 2024 - 25\n\n"


class _Desk:
    """A desk with no calculator income, so the Koinly figures can be checked alone."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def all_rows(self) -> List[Dict[str, Any]]:
        return [
            {
                "type": "Trade",
                "date": "2025-06-01",
                "sell_asset": "ETH",
                "wallet": "Sample",
            }
        ]

    def report(self, tax_year: int) -> Dict[str, Any]:
        del tax_year
        return {
            "disposals": [],
            "income": {"rows": []},
            "pools": {"end": [], "start": []},
            "summary": {},
        }


def _rates(root: Path, day: str, rate: str) -> None:
    write_json(root / "price-cache.json", {f"USD|{day}": {"price": rate}})


def _income_row(report: Dict[str, Any]) -> Dict[str, Any]:
    return next(row for row in report["rows"] if row["report"] == "Income")


def _other_row(report: Dict[str, Any]) -> Dict[str, Any]:
    return next(row for row in report["rows"] if row["report"] == "Other gains")


def _box(report: Dict[str, Any], number: str) -> Dict[str, Any]:
    return next(row for row in report["totals"] if row["box"] == number)


def _compare(
    tmp_path: Path,
    files: Dict[str, bytes],
    rate: Optional[str] = "0.80",
) -> Dict[str, Any]:
    if rate is not None:
        _rates(tmp_path, "2025-06-01", rate)
    store_report_files(tmp_path, 2026, files)
    return compare_desk(_Desk(tmp_path), 2026, Decimal("0.01"))


def test_income_uses_value_not_amount_usd(tmp_path: Path) -> None:
    payload = (
        _INCOME_TITLE
        + "Date,Asset,Amount,Value (USD),Description\n"
        + "2025-06-01,FOMO,1094706,50,Staking\n"
    ).encode("utf-8")
    board = _compare(tmp_path, {"income": payload})
    row = _income_row(board)
    assert row["koinly_usd"] == "50"
    assert row["koinly"] == "40.00"
    assert "1094706" not in (row["koinly_usd"], row["koinly"])


def test_income_box_17_uses_fiat_value(tmp_path: Path) -> None:
    payload = (
        _INCOME_TITLE
        + "Date,Asset,Amount,Value (USD),Description\n"
        + "2025-06-01,FOMO,1094706,50,Staking\n"
    ).encode("utf-8")
    board = _compare(tmp_path, {"income": payload})
    box = _box(board, "17")
    assert box["koinly"] == "40.00"


def test_income_uses_value_not_amount_gbp(tmp_path: Path) -> None:
    payload = (
        _INCOME_TITLE
        + "Date,Asset,Amount,Value (GBP),Description\n"
        + "2025-06-01,FOMO,1094706,40,Staking\n"
    ).encode("utf-8")
    board = _compare(tmp_path, {"income": payload}, rate=None)
    row = _income_row(board)
    assert row["koinly"] == "40.00"
    assert row["rate"] == "1"


def test_income_title_preamble_does_not_change_figures(tmp_path: Path) -> None:
    body = "Date,Asset,Amount,Value (USD),Description\n2025-06-01,FOMO,1094706,50,Staking\n"
    titled = tmp_path / "titled"
    plain = tmp_path / "plain"
    titled.mkdir()
    plain.mkdir()
    left = _compare(titled, {"income": (_INCOME_TITLE + body).encode("utf-8")})
    right = _compare(plain, {"income": body.encode("utf-8")})
    assert _income_row(left)["koinly_usd"] == _income_row(right)["koinly_usd"] == "50"
    assert _income_row(left)["koinly"] == _income_row(right)["koinly"] == "40.00"


def test_income_amount_only_still_reads_amount(tmp_path: Path) -> None:
    payload = (
        _INCOME_TITLE + "Date,Asset,Amount (USD),Description\n" + "2025-06-01,ETH,20,Staking\n"
    ).encode("utf-8")
    board = _compare(tmp_path, {"income": payload})
    row = _income_row(board)
    assert row["koinly_usd"] == "20"
    assert row["koinly"] == "16.00"


def test_other_gains_uses_gain_not_amount(tmp_path: Path) -> None:
    payload = (
        _OTHER_TITLE
        + "Date,Asset,Amount,Gain (USD),Description\n"
        + "2025-06-01,USDT,1000,25,futures\n"
    ).encode("utf-8")
    board = _compare(tmp_path, {"other_gains": payload})
    row = _other_row(board)
    assert row["koinly_usd"] == "25"
    assert row["koinly"] == "20.00"


def test_other_gains_uses_value_not_amount(tmp_path: Path) -> None:
    payload = (
        _OTHER_TITLE
        + "Date,Asset,Amount,Value (USD),Description\n"
        + "2025-06-01,USDT,1000,25,futures\n"
    ).encode("utf-8")
    board = _compare(tmp_path, {"other_gains": payload})
    row = _other_row(board)
    assert row["koinly_usd"] == "25"
    assert row["koinly"] == "20.00"
