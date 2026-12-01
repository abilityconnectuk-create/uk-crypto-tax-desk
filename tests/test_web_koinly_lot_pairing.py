# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Koinly capital-gains lots added together by asset and day before the comparison."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

import pytest

from bittytax.web import koinly_compare
from bittytax.web.exchange_csv import open_gaps
from bittytax.web.filing import readiness
from bittytax.web.koinly_compare import (
    _aggregate,
    _boxes_from_rows,
    _compare_fresh,
    compare_desk,
    store_report_files,
)
from bittytax.web.report_io import write_json
from bittytax.web.store import Desk


def _koinly_row(
    asset: str,
    day: str,
    usd: str,
    gbp: str | None,
    rate: str,
    proceeds: str = "",
    cost: str = "",
    note: str = "",
    tag: str = "",
    status: str = "",
) -> Dict[str, Any]:
    return {
        "date": day,
        "asset": asset,
        "usd": usd,
        "gbp": gbp,
        "rate": rate,
        "rate_date": day,
        "cost": cost,
        "proceeds": proceeds,
        "note": note,
        "tag": tag,
        "status": status,
        "file_rate": "",
    }


def _disposal(
    asset: str, day: str, gain: str, cost: str, proceeds: str, note: str = ""
) -> Dict[str, Any]:
    return {
        "date_iso": day,
        "asset": asset,
        "gain": gain,
        "cost": cost,
        "fees": "0",
        "proceeds": proceeds,
        "disposal_type": "Section 104",
        "note": note,
        "status": "",
    }


def _bundle(disposals: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "rows": [],
        "disposals": list(disposals),
        "income": {"rows": []},
        "pools": {"end": [], "start": [], "end_as_of": "2026-04-05"},
        "summary": {},
    }


def _compare(
    monkeypatch: pytest.MonkeyPatch,
    bundle: Mapping[str, Any],
    koinly: Mapping[str, Any],
    tmp_path: Path,
) -> Dict[str, Any]:
    monkeypatch.setattr(koinly_compare, "load_bundle", lambda *_args, **_kwargs: bundle)
    monkeypatch.setattr(
        koinly_compare, "usd_gbp_rates", lambda _root: {"2025-06-01": Decimal("0.80")}
    )
    monkeypatch.setattr(koinly_compare, "_accepted", lambda _root, _year: {})
    monkeypatch.setattr(koinly_compare, "_hints_for", lambda _rows: None)
    monkeypatch.setattr(koinly_compare, "_note", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(koinly_compare, "_load_koinly", lambda *_args, **_kwargs: dict(koinly))
    desk = type("Desk", (), {"root": tmp_path})()
    return _compare_fresh(desk, 2026, Decimal("0.01"), bundle)


def _capital(rows: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    return [row for row in rows if row.get("report") == "Capital gains"]


def test_several_koinly_lots_match_one_desk_disposal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    day = "2025-06-01"
    lots = [
        _koinly_row("ETH", day, "100", "80.00", "0.80", proceeds="150", cost="70"),
        _koinly_row("ETH", day, "50", "40.00", "0.80", proceeds="75", cost="35"),
        _koinly_row("ETH", day, "50", "40.00", "0.80", proceeds="75", cost="35"),
    ]
    koinly = {
        "files": ["capital-gains.csv"],
        "capital-gains": lots,
        "income": [],
        "other-gains": [],
        "holdings": [],
        "boxes": {},
    }
    result = _compare(
        monkeypatch, _bundle([_disposal("ETH", day, "160", "140", "300")]), koinly, tmp_path
    )
    rows = _capital(result["rows"])
    assert len(rows) == 1
    assert rows[0]["status"] == "matched"
    assert rows[0]["koinly"] == "160.00"
    assert rows[0]["koinly_usd"] == "200"
    assert not [row for row in rows if row["status"] == "koinly-only"]


def test_desk_totals_equal_summed_lots_with_rate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    day = "2025-06-01"
    lots = [
        _koinly_row("BTC", day, "100", "80.00", "0.80", proceeds="200", cost="100"),
        _koinly_row("BTC", day, "25", "20.00", "0.80", proceeds="50", cost="25"),
    ]
    koinly = {
        "files": ["capital-gains.csv"],
        "capital-gains": lots,
        "income": [],
        "other-gains": [],
        "holdings": [],
        "boxes": {},
    }
    result = _compare(
        monkeypatch, _bundle([_disposal("BTC", day, "100", "125", "250")]), koinly, tmp_path
    )
    rows = _capital(result["rows"])
    assert len(rows) == 1
    assert rows[0]["status"] == "matched"
    assert rows[0]["desk"] == "100.00"
    assert rows[0]["koinly"] == "100.00"
    assert rows[0]["koinly_usd"] == "125"


def test_two_desk_disposals_same_day_are_aggregated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    day = "2025-06-01"
    lots = [
        _koinly_row("SOL", day, "50", "40.00", "0.80", proceeds="100", cost="60"),
        _koinly_row("SOL", day, "50", "40.00", "0.80", proceeds="100", cost="40"),
    ]
    koinly = {
        "files": ["capital-gains.csv"],
        "capital-gains": lots,
        "income": [],
        "other-gains": [],
        "holdings": [],
        "boxes": {},
    }
    bundle = _bundle(
        [
            _disposal("SOL", day, "50", "40", "100"),
            _disposal("SOL", day, "30", "60", "100"),
        ]
    )
    result = _compare(monkeypatch, bundle, koinly, tmp_path)
    rows = _capital(result["rows"])
    assert len(rows) == 1
    assert rows[0]["status"] == "matched"
    assert rows[0]["desk"] == "80.00"
    assert rows[0]["koinly"] == "80.00"


def test_income_and_other_gains_are_not_aggregated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    day = "2025-06-01"
    koinly = {
        "files": ["income.csv", "other-gains.csv"],
        "capital-gains": [],
        "income": [
            _koinly_row("ETH", day, "10", "8.00", "0.80", note="staking"),
            _koinly_row("ETH", day, "20", "16.00", "0.80", note="reward"),
        ],
        "other-gains": [
            _koinly_row("BTC", day, "5", "4.00", "0.80", note="airdrop"),
            _koinly_row("BTC", day, "7", "5.60", "0.80", note="fork"),
        ],
        "holdings": [],
        "boxes": {},
    }
    result = _compare(monkeypatch, _bundle([]), koinly, tmp_path)
    income = [row for row in result["rows"] if row["report"] == "Income"]
    other = [row for row in result["rows"] if row["report"] == "Other gains"]
    assert len(income) == 2
    assert len(other) == 2


class _Desk(Desk):
    """A real desk whose calculator output is the made-up report."""

    def __init__(self, root: Path, report: Dict[str, Any]) -> None:
        super().__init__(root)
        self._report = report

    def all_rows(self) -> List[Dict[str, Any]]:
        # load_bundle only reads desk.report() when there is at least one row.
        return [{"type": "Trade", "date": "2025-06-01", "sell_asset": "ETH", "wallet": "Sample"}]

    def report(self, tax_year: int) -> Dict[str, Any]:
        del tax_year
        return self._report


def test_leftover_lots_do_not_create_exchange_gaps(tmp_path: Path) -> None:
    write_json(tmp_path / "price-cache.json", {"USD|2025-06-01": {"price": "0.80"}})
    capital = (
        "Date,Asset,Quantity,Cost (USD),Proceeds (USD),Gain (USD),Description\n"
        "2025-06-01,ETH,0.4,70,150,100,lot a\n"
        "2025-06-01,ETH,0.3,35,75,50,lot b\n"
        "2025-06-01,ETH,0.3,35,75,50,lot c\n"
    ).encode("utf-8")
    store_report_files(tmp_path, 2026, {"capital_gains": capital})
    report = {
        "disposals": [_disposal("ETH", "2025-06-01", "160.00", "112.00", "240.00")],
        "income": {"rows": []},
        "pools": {"end": [], "start": []},
        "summary": {},
    }
    desk = _Desk(tmp_path, report)
    board = compare_desk(desk, 2026, Decimal("0.01"))
    rows = _capital(board["rows"])
    assert len(rows) == 1
    assert rows[0]["status"] == "matched"
    assert rows[0]["koinly"] == "160.00"
    assert rows[0]["koinly_usd"] == "200"
    assert not open_gaps(desk, 2026)
    counts = {
        row["key"]: row["count"]
        for row in readiness(desk, 2026, datetime(2026, 11, 28).date(), Decimal("0.01"))["counts"]
    }
    assert counts["exchange_gap"] == 0
    assert counts["koinly_difference"] == 0


def test_box_13_1_counts_aggregated_disposals() -> None:
    day = "2025-06-01"
    lots = [
        _koinly_row("ETH", day, "100", "80.00", "0.80", proceeds="150", cost="70"),
        _koinly_row("ETH", day, "50", "40.00", "0.80", proceeds="75", cost="35"),
        _koinly_row("BTC", "2025-06-02", "200", "160.00", "0.80", proceeds="300", cost="140"),
    ]
    boxes = _boxes_from_rows({"capital-gains": _aggregate(lots), "income": []})
    assert boxes["13.1"]["gbp"] == "2"
    assert boxes["13.2"]["gbp"] == "420.00"
    assert boxes["13.3"]["gbp"] == "196.00"
    assert boxes["13.4"]["gbp"] == "280.00"
    assert boxes["13.5"]["gbp"] == "0.00"
