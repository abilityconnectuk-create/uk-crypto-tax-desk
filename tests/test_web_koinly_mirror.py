# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tests for the Koinly-mirror basis."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from bittytax.web import koinly_mirror as km

TITLE = "Koinly report\n\n"


def _write(folder: Path, name: str, header: str, rows: List[str]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(TITLE + header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def _pack(root: Path, label: str = "2025-26") -> Path:
    folder = root / km.MIRROR_DIR / label
    _write(
        folder,
        "koinly_transaction_history.csv",
        "Type,Tag,Net Value (USD),Fee Value (USD)",
        [
            "reward,Reward,1,0",
            "withdrawal,Cost,2,0",
            "withdrawal,Other fee,3,0",
            'transfer,,0,"1,000"',
            "withdrawal,Gift,4,0",
            "withdrawal,Donation,5,0",
            "withdrawal,Lost,6,0",
            "withdrawal,Stolen,7,0",
            "exchange,,8,9",
        ],
    )
    _write(
        folder,
        "koinly_capital_gains_report.csv",
        "Date Sold,Gain / loss,Notes",
        [
            '2025-06-02 10:00,"1,000",',
            '2025-06-03 10:00,"2,000",External gain',
            "2025-06-04 10:00,500,",
        ],
    )
    return folder


def test_enabled() -> None:
    assert km.enabled(2025) is True
    assert km.enabled(2026) is True
    assert km.enabled(2027) is False


def test_mirror_view_off(tmp_path: Path) -> None:
    assert km.mirror_view(tmp_path, 2027, "2026-27", {}, None) == {"enabled": False}


def test_tiles(tmp_path: Path) -> None:
    folder = _pack(tmp_path)
    history = km.read_report(folder / "koinly_transaction_history.csv")
    gains = km.read_report(folder / "koinly_capital_gains_report.csv")
    tiles = km.mirror_tiles(history, gains, None)
    assert tiles["capital_gains"] == Decimal("3500")
    assert tiles["other_gains"] == Decimal("2000")
    assert tiles["income"] == Decimal("1")
    assert tiles["costs"] == Decimal("1005")
    assert tiles["gifts"] == Decimal("22")


def test_income_report(tmp_path: Path) -> None:
    folder = _pack(tmp_path)
    _write(folder, "koinly_income_report.csv", "Value (USD)", ['"1,234"', "6"])
    history = km.read_report(folder / "koinly_transaction_history.csv")
    gains = km.read_report(folder / "koinly_capital_gains_report.csv")
    income = km.read_report(folder / "koinly_income_report.csv")
    tiles = km.mirror_tiles(history, gains, income)
    assert tiles["income"] == Decimal("1240")


def test_adjustments(tmp_path: Path) -> None:
    folder = _pack(tmp_path)
    (folder / km.ADJUSTMENTS).write_text(
        json.dumps([{"label": "Fix", "usd": "10", "tiles": ["costs"], "source": "Koinly"}]),
        encoding="utf-8",
    )
    view = km.mirror_view(tmp_path, 2025, "2025-26", {}, None)
    assert view["ready"] is True
    assert view["adjustments"][0]["label"] == "Fix"
    costs = next(row for row in view["rows"] if row["key"] == "costs")
    assert costs["mirror_usd"] == "US$1,015.00"


def test_bad_adjustments(tmp_path: Path) -> None:
    folder = _pack(tmp_path)
    (folder / km.ADJUSTMENTS).write_text("{not json", encoding="utf-8")
    view = km.mirror_view(tmp_path, 2025, "2025-26", {}, None)
    assert view["ready"] is True
    assert "could not be read" in view["why"]


def test_gap_and_pounds(tmp_path: Path) -> None:
    _pack(tmp_path)
    (tmp_path / "rates.csv").write_text(
        "date,rate\n2025-05-30,0.8\n2025-06-03,0.5\n", encoding="utf-8"
    )
    (tmp_path / "desk-settings.json").write_text(
        json.dumps({"usd_gbp_rates_csv": "rates.csv"}), encoding="utf-8"
    )
    signed: Dict[str, Any] = {"capital_gains": "3490"}
    view = km.mirror_view(tmp_path, 2025, "2025-26", signed, Decimal("0.8"))
    row = next(item for item in view["rows"] if item["key"] == "capital_gains")
    assert row["gap_usd"] == "-US$10.00"
    # 2 June (800) takes Friday 30 May, 3 June (1,000) has a rate, 4 June (250) carries 3 June.
    assert row["mirror_gbp"] == "\u00a32,050.00"
    assert row["indicative_gbp"] == "\u00a32,800.00"
    assert row["gap_gbp"] == "-\u00a38.00"
    # The made-up history rows have no date, so they are reported and left out of the pounds.
    assert "have no rate and are left out" in view["rates"]["gaps"]
    plain = km.mirror_view(tmp_path, 2025, "2025-26", signed, None)
    assert plain["rows"][0]["indicative_gbp"] == ""


def test_missing_pack(tmp_path: Path) -> None:
    view = km.mirror_view(tmp_path, 2025, "2025-26", {}, None)
    assert view["ready"] is False
    assert "transaction_history.csv" in view["why"]


def _rows_adjustment(tmp_path: Path, rows: List[Dict[str, Any]], usd: str) -> None:
    folder = _pack(tmp_path)
    item = {"label": "Import", "usd": usd, "tiles": ["costs"], "source": "Koinly", "rows": rows}
    (folder / km.ADJUSTMENTS).write_text(json.dumps([item]), encoding="utf-8")
    (tmp_path / "rates.csv").write_text(
        "date,rate\n2025-06-02,0.5\n2025-06-30,0.25\n", encoding="utf-8"
    )
    (tmp_path / "desk-settings.json").write_text(
        json.dumps({"usd_gbp_rates_csv": "rates.csv"}), encoding="utf-8"
    )


def test_adjustment_rows_use_their_own_dates(tmp_path: Path) -> None:
    rows: List[Dict[str, Any]] = [
        {"date": "2025-06-02", "usd": "10"},
        {"date": "2025-06-30", "usd": "20", "approximate": True},
    ]
    _rows_adjustment(tmp_path, rows, "30")
    values = km.mirror_values(tmp_path, 2025, "2025-26")
    assert values is not None
    assert values["tiles"]["costs"] == Decimal("1035")
    # The made-up history rows have no date; only the adjustment rows reach the pounds.
    assert values["gbp"]["costs"] == Decimal("10") * Decimal("0.5") + Decimal("20") * Decimal(
        "0.25"
    )
    report = values["rates_report"]
    assert report["dated_rows"] == 1
    assert report["approximate"] == ["Import (2025-06-30)"]
    assert report["undated"] == []
    view = km.mirror_view(tmp_path, 2025, "2025-26", {}, None)
    assert "so their pounds are approximate: Import (2025-06-30)" in view["rates"]["gaps"]
    assert view["why"] == ""


def test_adjustment_rows_that_do_not_add_up_are_reported(tmp_path: Path) -> None:
    _rows_adjustment(tmp_path, [{"date": "2025-06-02", "usd": "10"}], "30")
    view = km.mirror_view(tmp_path, 2025, "2025-26", {}, None)
    assert "rows do not add up to the amount for Import (rows US$10.00)" in view["why"]
