# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Koinly other-gains rows feed TR3 box 17, including a USDT futures loss."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from bittytax.web.koinly_compare import compare_desk, store_report_files
from bittytax.web.report_io import write_json

_OTHER_TITLE = "Other gains report 2024 - 25\n\n"
_INCOME_TITLE = "Income report 2024 - 25\n\n"
_LOSS = (
    _OTHER_TITLE
    + "Date,Asset,Type,Gain (USD),Description\n"
    + "2025-10-11,USDT,futures,-100,margin pnl settled in USDT\n"
).encode("utf-8")
_INCOME = (
    _INCOME_TITLE + "Date,Asset,Amount,Value (USD),Description\n" + "2025-10-11,ETH,1,50,Staking\n"
).encode("utf-8")


class _Desk:
    """A desk with made-up rows and one calculator report."""

    def __init__(self, root: Path, rows: Optional[List[Dict[str, Any]]] = None) -> None:
        self.root = root
        self._rows = rows or [
            {
                "type": "Trade",
                "date": "2025-06-01",
                "sell_asset": "ETH",
                "wallet": "Sample",
            }
        ]

    def all_rows(self) -> List[Dict[str, Any]]:
        return self._rows

    def report(self, tax_year: int) -> Dict[str, Any]:
        del tax_year
        return {
            "disposals": [],
            "income": {"rows": []},
            "pools": {"end": [], "start": []},
            "summary": {},
        }


def _rates(root: Path) -> None:
    write_json(root / "price-cache.json", {"USD|2025-10-11": {"price": "0.80"}})


def _box(board: Dict[str, Any], number: str) -> Dict[str, Any]:
    return next(row for row in board["totals"] if row["box"] == number)


def _other_row(board: Dict[str, Any]) -> Dict[str, Any]:
    return next(row for row in board["rows"] if row["report"] == "Other gains")


def test_usdt_futures_loss_lands_in_box_17(tmp_path: Path) -> None:
    _rates(tmp_path)
    store_report_files(tmp_path, 2026, {"other_gains": _LOSS})
    board = compare_desk(_Desk(tmp_path), 2026, Decimal("0.01"))
    row = _other_row(board)
    assert row["koinly_usd"] == "-100"
    assert row["koinly"] == "-80.00"
    box = _box(board, "17")
    assert box["koinly"] == "-80.00"
    assert _box(board, "13.4")["koinly"] == "0.00"
    assert _box(board, "13.5")["koinly"] == "0.00"


def test_income_plus_other_gains_loss_nets_in_box_17(tmp_path: Path) -> None:
    _rates(tmp_path)
    store_report_files(tmp_path, 2026, {"income": _INCOME, "other_gains": _LOSS})
    board = compare_desk(_Desk(tmp_path), 2026, Decimal("0.01"))
    assert _box(board, "17")["koinly"] == "-40.00"


def test_desk_margin_loss_is_in_box_17(tmp_path: Path) -> None:
    _rates(tmp_path)
    store_report_files(tmp_path, 2026, {"other_gains": _LOSS})
    desk = _Desk(
        tmp_path,
        [
            {
                "type": "Margin-Loss",
                "date": "2025-10-11",
                "sell_asset": "USDT",
                "sell_value": "80",
                "note": "futures",
                "wallet": "Sample",
            }
        ],
    )
    board = compare_desk(desk, 2026, Decimal("0.01"))
    box = _box(board, "17")
    assert box["desk"] == "-80.00"
    assert box["koinly"] == "-80.00"
