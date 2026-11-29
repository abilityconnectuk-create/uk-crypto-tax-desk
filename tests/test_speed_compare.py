# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
# pylint: disable=protected-access
"""The faster Koinly comparison matches the direct scan, including its reasons."""

from __future__ import annotations

import importlib.util
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from bittytax.web import koinly_compare
from bittytax.web.koinly_compare import compare_desk, load_cached_comparison, store_report_files
from bittytax.web.report_io import write_json

_ROOT = Path(__file__).resolve().parents[1]


def _synthetic() -> Any:
    path = _ROOT / "tools" / "synthetic_koinly.py"
    spec = importlib.util.spec_from_file_location("synthetic_koinly_reports", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Missing synthetic generator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_report_files_cover_each_tax_year() -> None:
    reports = _synthetic().koinly_report_files(400)
    assert reports
    for year, files in reports.items():
        assert year >= 2022
        assert b"Date,Asset" in files["capital_gains"]
        assert b"Amount (USD)" in files["income"] or files["income"].count(b"\n") >= 1
        assert b"Gain (USD)" in files["other_gains"]


class _Desk:
    def __init__(self, root: Path, rows: List[Dict[str, Any]], report: Dict[str, Any]) -> None:
        self.root = root
        self._rows = rows
        self._report = report

    def all_rows(self) -> List[Dict[str, Any]]:
        return list(self._rows)

    def report(self, year: int) -> Dict[str, Any]:
        del year
        return self._report


def _prepare(tmp_path: Path) -> _Desk:
    write_json(
        tmp_path / "price-cache.json",
        {
            "USD|2025-06-01": {"price": "0.80"},
            "USD|2025-06-02": {"price": "0.80"},
            "USD|2025-06-03": {"price": "0.80"},
        },
    )
    capital = "\n".join(
        [
            "Date,Asset,Quantity,Cost (USD),Proceeds (USD),Gain (USD),Description",
            "2025-06-01,ETH,1,80,160,100,sample",
            "2025-06-01,ETH,1,10,20,5,later same day",
            "2025-06-02,DUST,1,1,2,1,sample",
            ",SOL,1,1,2,1,no date",
            "2025-06-03,FUT,1,1,2,40,sample",
        ]
    ).encode("utf-8")
    store_report_files(tmp_path, 2026, {"capital_gains": capital})
    report = {
        "disposals": [
            {
                "date_iso": "2025-06-01",
                "asset": "ETH",
                "gain": "80.00",
                "cost": "64.00",
                "proceeds": "128.00",
                "disposal_type": "Section 104",
            },
            {
                "date_iso": "2025-06-01",
                "asset": "ETH",
                "gain": "4.00",
                "cost": "8.00",
                "proceeds": "16.00",
                "disposal_type": "Section 104",
            },
            {
                "date_iso": "2025-06-02",
                "asset": "DUST",
                "gain": "1.00",
                "cost": "0.80",
                "proceeds": "1.60",
                "disposal_type": "Section 104",
            },
            {
                "date_iso": "2025-06-03",
                "asset": "ADA",
                "gain": "3.00",
                "cost": "1.00",
                "proceeds": "4.00",
                "disposal_type": "Section 104",
            },
            {
                "date_iso": "2025-06-03",
                "asset": "FUT",
                "gain": "9.00",
                "cost": "1.00",
                "proceeds": "10.00",
                "disposal_type": "Section 104",
            },
            {"date_iso": "", "asset": "", "gain": "2.00", "disposal_type": "Section 104"},
        ],
        "income": {"rows": []},
        "pools": {"end": [], "end_as_of": "2026-04-05"},
        "summary": {},
    }
    rows = [
        {
            "type": "Lost",
            "date": "2025-06-02",
            "asset": "DUST",
            "sell_asset": "DUST",
            "note": "lost tokens",
        },
        {
            "type": "Trade",
            "date": "2025-06-03",
            "asset": "ADA",
            "sell_asset": "ADA",
            "status": "needs-review",
            "note": "ordinary trade",
        },
        {
            "type": "Margin-Gain",
            "date": "2025-06-03",
            "asset": "FUT",
            "buy_asset": "FUT",
            "note": "futures",
        },
    ]
    return _Desk(tmp_path, rows, report)


def test_indexed_comparison_matches_the_direct_scan(tmp_path: Path, monkeypatch: Any) -> None:
    desk = _prepare(tmp_path)
    fast = compare_desk(desk, 2026, Decimal("0.01"))
    again = compare_desk(desk, 2026, Decimal("0.01"))
    assert again == fast
    assert load_cached_comparison(desk, 2026, Decimal("0.01")) == fast
    cache = tmp_path / "calc-cache"
    for path in cache.iterdir():
        path.unlink()
    monkeypatch.setattr(koinly_compare, "_index_others", lambda _rows: None)
    monkeypatch.setattr(koinly_compare, "_hints_for", lambda _rows: None)
    slow = compare_desk(desk, 2026, Decimal("0.01"))
    assert [(row["asset"], row["date"], row["status"], row["reason"]) for row in fast["rows"]] == [
        (row["asset"], row["date"], row["status"], row["reason"]) for row in slow["rows"]
    ]
    assert fast["totals"] == slow["totals"]
    assert fast["unexplained"] == slow["unexplained"]
    reasons = {
        row["asset"]: row["reason"] for row in fast["rows"] if row["report"] == "Capital gains"
    }
    assert reasons["DUST"] == "different rule: lost tokens are not a disposal"
    assert reasons["ADA"] == "unreviewed row"
    assert reasons["FUT"] == "different rule: other gains merged"
