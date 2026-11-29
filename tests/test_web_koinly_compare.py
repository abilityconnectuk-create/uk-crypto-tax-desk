# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Desk figures beside Koinly exports, converted from USD to GBP."""

from __future__ import annotations

import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

import pytest

from bittytax.web.exchange_csv import open_gaps
from bittytax.web.filing import readiness, report_difference_items
from bittytax.web.koinly_compare import (
    accept_difference,
    compare_desk,
    comparison_csv,
    comparison_pdf,
    open_differences,
    store_report_files,
)
from bittytax.web.report_io import write_json
from bittytax.web.store import Desk

_CAPITAL = """Date,Asset,Quantity,Cost (USD),Proceeds (USD),Gain (USD),Description
2025-06-01,ETH,1,100,200,100,Sample gain
2025-06-02,DUST,1,10,0,-10,Lost tokens
2025-06-03,GIFT,1,5,8,3,gift to a friend
2025-06-04,CASH,1,1,2,1,cashback
2025-07-01,FUT,1,0,40,40,futures merged into capital gains
""".encode("utf-8")

_INCOME = """Date,Asset,Tag,Amount (USD)
2025-08-01,ETH,staking,20
""".encode("utf-8")

_OTHER = """Date,Asset,Type,Gain (USD)
2025-07-01,FUT,futures,40
""".encode("utf-8")

_HOLDINGS = """Date,Asset,Quantity,Cost (USD)
2026-04-05,ETH,2,180
""".encode("utf-8")

_HMRC = """Box,Amount (USD)
13.4,100
17,20
21,Cryptoasset miscellaneous income
""".encode("utf-8")


class _Desk:
    """A desk with made-up rows and one calculator report."""

    def __init__(self, root: Path, rows: List[Dict[str, Any]], report: Dict[str, Any]) -> None:
        self.root = root
        self._rows = rows
        self._report = report

    def all_rows(self) -> List[Dict[str, Any]]:
        return self._rows

    def report(self, year: int) -> Dict[str, Any]:
        del year
        return self._report


class _ReadyDesk(Desk):
    """A real desk whose calculator output is the made-up report."""

    def __init__(self, root: Path, fixed: Dict[str, Any]) -> None:
        super().__init__(root)
        self._fixed = fixed

    def all_rows(self) -> List[Dict[str, Any]]:
        return _rows()

    def report(self, tax_year: int) -> Dict[str, Any]:
        del tax_year
        return self._fixed


def _rates(root: Path) -> None:
    write_json(
        root / "price-cache.json",
        {
            "USD|2025-06-01": {"price": "0.80"},
            "USD|2025-06-02": {"price": "0.80"},
            "USD|2025-06-03": {"price": "0.80"},
            "USD|2025-06-04": {"price": "0.80"},
            "USD|2025-07-01": {"price": "0.50"},
            "USD|2025-07-02": {"price": "0.40"},
            "USD|2025-08-01": {"price": "0.80"},
            "USD|2026-04-05": {"price": "0.80"},
        },
    )


def _report() -> Dict[str, Any]:
    return {
        "disposals": [
            {
                "date_iso": "2025-06-01",
                "asset": "ETH",
                "quantity": "1",
                "cost": "80.00",
                "fees": "0",
                "proceeds": "160.00",
                "gain": "80.00",
                "disposal_type": "Section 104",
                "matching_rule": "section 104 pool",
            },
            {
                "date_iso": "2025-09-01",
                "asset": "SOL",
                "quantity": "1",
                "cost": "0",
                "fees": "0",
                "proceeds": "10.00",
                "gain": "10.00",
                "disposal_type": "Section 104",
            },
        ],
        "income": {
            "rows": [
                {
                    "date": "2025-08-01",
                    "asset": "ETH",
                    "income_type": "staking",
                    "amount": "16.00",
                    "fees": "0",
                    "note": "staking",
                }
            ]
        },
        "pools": {
            "end_as_of": "2026-04-05",
            "end": [{"asset": "ETH", "quantity": "2", "cost": "144", "fees": "0"}],
            "start": [],
        },
        "summary": {},
    }


def _rows() -> List[Dict[str, Any]]:
    return [
        {
            "type": "Lost",
            "date": "2025-06-02",
            "sell_asset": "DUST",
            "note": "lost tokens",
            "wallet": "Sample",
        },
        {
            "type": "Trade",
            "date": "2025-09-01",
            "sell_asset": "SOL",
            "note": "unreviewed row",
            "status": "needs-review",
            "wallet": "Sample",
        },
        {
            "type": "Margin-Gain",
            "date": "2025-07-01",
            "buy_asset": "FUT",
            "buy_value": "20",
            "note": "futures",
            "wallet": "Sample",
        },
    ]


def test_rows_are_converted_lined_up_and_given_a_reason(tmp_path: Path) -> None:
    _rates(tmp_path)
    store_report_files(
        tmp_path,
        2026,
        {
            "capital_gains": _CAPITAL,
            "income": _INCOME,
            "other_gains": _OTHER,
            "holdings": _HOLDINGS,
            "hmrc": _HMRC,
        },
    )
    if os.name == "posix":
        saved = tmp_path / "koinly-reports" / "2026" / "capital-gains.csv"
        assert os.stat(saved).st_mode & 0o777 == 0o600
    board = compare_desk(_Desk(tmp_path, _rows(), _report()), 2026, Decimal("0.01"))
    by_asset = {row["asset"]: row for row in board["rows"] if row["report"] == "Capital gains"}
    eth = by_asset["ETH"]
    assert eth["status"] == "matched"
    assert eth["rate"] == "0.80"
    assert eth["rate_date"] == "2025-06-01"
    assert eth["koinly"] == "80.00"
    assert eth["koinly_usd"] == "100"
    assert by_asset["DUST"]["reason"] == "different rule: lost tokens are not a disposal"
    assert by_asset["GIFT"]["reason"] == "different rule: gifts"
    assert by_asset["CASH"]["reason"] == "different rule: cashback"
    assert by_asset["FUT"]["reason"] == "different rule: other gains merged"
    assert by_asset["SOL"]["status"] == "desk-only"
    assert by_asset["SOL"]["reason"] == "missing cost"
    income = next(
        row for row in board["rows"] if row["report"] == "Income" and row["asset"] == "ETH"
    )
    assert income["status"] == "matched"
    assert income["rate"] == "0.80"
    holding = next(row for row in board["rows"] if row["report"] == "End of year holdings")
    assert holding["status"] == "matched"
    assert holding["koinly"] == "144.00"
    totals = {row["box"]: row for row in board["totals"]}
    assert totals["13.4"]["desk"]
    assert totals["13.4"]["koinly"]
    assert "difference" in totals["13.4"]
    assert totals["17"]["desk"] == "16.00"
    assert totals["17"]["koinly"] == "16.00"
    assert "Unconfirmed" in board["banner"]
    text = comparison_csv(board)
    assert "\r" not in text
    assert "0.80" in text
    assert "Unconfirmed" in text
    assert comparison_pdf(board).startswith(b"%PDF")


def test_a_difference_blocks_ready_until_it_is_explained_or_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rules = tmp_path / "ruleset"
    monkeypatch.setenv("UK_CRYPTO_TAX_DESK_RULES", str(rules))
    _yaml(
        rules / "rules" / "2025-26.yaml",
        """
tax_year: "2025-26"
ending_year: 2026
confirmed: true
""",
    )
    data = tmp_path / "data"
    data.mkdir()
    _rates(data)
    store_report_files(
        data,
        2026,
        {"capital_gains": b"Date,Asset,Gain (USD)\n2025-06-01,ETH,100\n"},
    )
    desk = Desk(data)
    blocked = report_difference_items(desk, 2026, Decimal("0.01"))
    assert blocked
    assert blocked[0]["blocking"] == "yes"
    assert readiness(desk, 2026, datetime(2026, 11, 28).date())["status"] == "Not ready"
    board = compare_desk(desk, 2026, Decimal("0.01"))
    pending = [
        row
        for row in board["rows"] + board["totals"]
        if row["status"] != "matched" and not row["reason"] and not row["accepted"]
    ]
    for row in pending:
        accept_difference(data, 2026, row["id"], "Accepted for the sample.", datetime(2026, 11, 28))
    assert not open_differences(desk, 2026, Decimal("0.01"))
    assert readiness(desk, 2026, datetime(2026, 11, 28).date())["status"] == "Ready"


def test_fx_missing_price_and_an_unreviewed_row(tmp_path: Path) -> None:
    _rates(tmp_path)
    capital = """Date,Asset,Gain (USD),Cost (USD),Proceeds (USD),Description
2025-07-01,ETH,100,20,80,priced
2025-05-01,ABC,50,10,60,no rate on file
""".encode("utf-8")
    store_report_files(tmp_path, 2026, {"capital_gains": capital})
    report = {
        "disposals": [
            {
                "date_iso": "2025-07-01",
                "asset": "ETH",
                "gain": "40.00",
                "cost": "10",
                "fees": "0",
                "proceeds": "50",
                "disposal_type": "Section 104",
            },
            {
                "date_iso": "2025-05-02",
                "asset": "SOL",
                "gain": "8.00",
                "cost": "4",
                "fees": "0",
                "proceeds": "12",
                "disposal_type": "Section 104",
            },
        ],
        "income": {"rows": []},
        "pools": {"end": [], "start": []},
        "summary": {},
    }
    rows = [
        {
            "type": "Trade",
            "date": "2025-05-02",
            "sell_asset": "SOL",
            "note": "",
            "status": "needs-review",
            "wallet": "Sample",
        }
    ]
    board = compare_desk(_Desk(tmp_path, rows, report), 2026, Decimal("1"))
    eth = next(
        row for row in board["rows"] if row["asset"] == "ETH" and row["report"] == "Capital gains"
    )
    assert eth["status"] == "difference"
    assert eth["reason"] == "FX difference"
    assert eth["rate"] == "0.50"
    missing = next(row for row in board["rows"] if row["asset"] == "ABC")
    assert missing["reason"] == "missing price"
    waiting = next(row for row in board["rows"] if row["asset"] == "SOL")
    assert waiting["status"] == "desk-only"
    assert waiting["reason"] == "unreviewed row"
    wide = compare_desk(_Desk(tmp_path, rows, report), 2026, Decimal("100"))
    eth_wide = next(
        row for row in wide["rows"] if row["asset"] == "ETH" and row["report"] == "Capital gains"
    )
    assert eth_wide["status"] == "matched"


def test_a_title_line_parses_and_the_comparison_matches(tmp_path: Path) -> None:
    """A Koinly title and a blank line are not the header. The rows still match."""
    capital = (
        "Date Sold,Asset,Quantity,Cost (GBP),Proceeds (GBP),Gain (GBP),Description\n"
        "2025-06-01,ETH,1,64,160,80,sample\n"
    )
    income = "Date,Asset,Tag,Amount (GBP),Description\n2025-08-01,ETH,staking,16,staking\n"
    other = "Date,Asset,Type,Gain (GBP),Description\n2025-07-01,FUT,futures,40,sample\n"
    holdings = "Date,Asset,Quantity,Cost (GBP)\n2026-04-05,ETH,2,144\n"
    plain = tmp_path / "plain"
    titled = tmp_path / "titled"
    plain.mkdir()
    titled.mkdir()
    bodies = {
        "capital_gains": capital.encode("utf-8"),
        "income": income.encode("utf-8"),
        "other_gains": other.encode("utf-8"),
        "holdings": holdings.encode("utf-8"),
    }
    store_report_files(plain, 2026, bodies)
    store_report_files(
        titled,
        2026,
        {
            "capital_gains": ("\ufeffCapital gains report 2024 - 25\n\n" + capital).encode("utf-8"),
            "income": ("Income report 2024 - 25\n\n" + income).encode("utf-8"),
            "other_gains": ("Other gains report 2024 - 25\n\n" + other).encode("utf-8"),
            "holdings": ("End of year holdings 2024 - 25\n\n" + holdings).encode("utf-8"),
        },
    )
    report = _report()
    left = compare_desk(_Desk(plain, _rows(), report), 2026, Decimal("0.01"))
    right = compare_desk(_Desk(titled, _rows(), report), 2026, Decimal("0.01"))
    assert _shape(left) == _shape(right)
    eth = next(
        row for row in right["rows"] if row["asset"] == "ETH" and row["report"] == "Capital gains"
    )
    assert eth["status"] == "matched"
    assert eth["koinly"] == "80.00"
    assert eth["rate"] == "1"
    assert eth["rate_date"] == "2025-06-01"
    assert all("report 2024" not in str(row["asset"]) for row in right["rows"])


def test_ready_counts_follow_the_parsed_koinly_rows(tmp_path: Path) -> None:
    capital = (
        "\ufeffCapital gains report 2024 - 25\n\n"
        "Date Sold,Asset,Quantity,Cost (GBP),Proceeds (GBP),Gain (GBP),Description\n"
        "2025-06-01,ETH,1,64,160,80,sample\n"
        "2025-06-02,SOL,1,1,11,10,extra\n"
    ).encode("utf-8")
    store_report_files(tmp_path, 2026, {"capital_gains": capital})
    desk = _ReadyDesk(tmp_path, _report())
    board = readiness(desk, 2026, datetime(2026, 11, 28).date(), Decimal("0.01"))
    counts = {row["key"]: row["count"] for row in board["counts"]}
    parsed = open_differences(desk, 2026, Decimal("0.01"))
    gaps = open_gaps(desk, 2026)
    assert counts["koinly_difference"] == len(parsed)
    assert counts["koinly_difference"] == len(report_difference_items(desk, 2026, Decimal("0.01")))
    assert counts["exchange_gap"] == len(gaps) == 0
    assert any(item["name"].startswith("Capital gains SOL") for item in board["items"])
    assert not any("report 2024" in item["name"] for item in board["items"])
    compared = compare_desk(desk, 2026, Decimal("0.01"))
    eth = next(
        row
        for row in compared["rows"]
        if row["asset"] == "ETH" and row["report"] == "Capital gains"
    )
    assert eth["status"] == "matched"


def _shape(board: Dict[str, Any]) -> List[tuple]:
    return [
        (row["report"], row["asset"], row["date"], row["status"], row["koinly"], row["desk"])
        for row in board["rows"]
    ]


def _yaml(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.strip().encode("utf-8") + b"\n")
