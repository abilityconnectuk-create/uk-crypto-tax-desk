# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tests for the Koinly-matching reports module."""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from bittytax.web.koinly_mirror import BUYBACK_LABEL
from bittytax.web.koinly_reports import (
    BOX_18,
    ENGINE,
    LABEL,
    apply_boxes,
    capital_table,
    costs_table,
    gifts_table,
    hmrc_lines,
    income_table,
    mirror_data,
    other_table,
)
from bittytax.web.report_files import (
    build_table,
    complete_report,
    pdf_lines,
    period_bounds,
    with_mirror,
)

LABEL_YEAR = "2024-25"
RATE = "0.5"

GAINS_HEADER = (
    "Date Sold,Date Acquired,Asset,Amount,Cost (USD),Proceeds (USD),Gain / loss,"
    "Notes,Wallet Name"
)
GAINS_ROWS = [
    "2024-05-01 10:00,2024-01-01 09:00,AAA,1,100,150,50,Section 104 pool,W1",
    "2024-05-01 10:00,2024-01-01 09:00,AAA,1,30,10,-20,Section 104 pool,W1",
    "2024-06-01 11:00,2024-02-01 09:00,BBB,1,80,60,-20,External gain,W2",
]
HISTORY_HEADER = (
    "Date,Type,Tag,Sending Wallet,Sent Amount,Sent Currency,Receiving Wallet,"
    "Received Amount,Received Currency,Fee Amount,Fee Currency,Net Value (USD),"
    "Fee Value (USD),Description"
)
HISTORY_ROWS = [
    "2024-03-01 10:00,Cost,Cost,W1,1,AAA,,,AAA,0,,10,0,Cost row",
    "2024-03-02 10:00,Transfer,Transfer,W1,1,AAA,W2,1,AAA,0,AAA,0,2,Transfer row",
    "2024-03-03 10:00,Gift,Gift,W1,1,AAA,,,AAA,0,,40,0,Gift row",
]
INCOME_HEADER = "Date,Asset,Amount,Value (USD),Type,Description,Wallet Name"
INCOME_ROWS = ["2024-04-01 10:00,AAA,1,20,Reward,Reward row,W1"]


def _write_csv(path: Path, header: str, rows: List[str]) -> None:
    lines = ["Title line", "", header] + rows
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _make_pack(root: Path, adjustments: Optional[List[Dict[str, Any]]] = None) -> None:
    pack_dir = root / "koinly-mirror" / LABEL_YEAR
    pack_dir.mkdir(parents=True)
    _write_csv(pack_dir / "transaction_history.csv", HISTORY_HEADER, HISTORY_ROWS)
    _write_csv(pack_dir / "capital_gains_report.csv", GAINS_HEADER, GAINS_ROWS)
    _write_csv(pack_dir / "income_report.csv", INCOME_HEADER, INCOME_ROWS)
    (pack_dir / "adjustments.json").write_text(json.dumps(adjustments or []), encoding="utf-8")


def _make_rate(root: Path) -> None:
    """One cross-check rate, and made-up daily rates: 0.5, except 1 May 0.4 and 31 May 0.6."""
    (root / "bridge-reference.json").write_text(
        json.dumps({LABEL_YEAR: {"gbp_per_usd": RATE}}), encoding="utf-8"
    )
    lines = ["date,rate"]
    day = date(2024, 3, 1)
    while day <= date(2024, 7, 1):
        if day.weekday() < 5:
            rate = {"2024-05-01": "0.4", "2024-05-31": "0.6"}.get(day.isoformat(), "0.5")
            lines.append(f"{day.isoformat()},{rate}")
        day += timedelta(days=1)
    (root / "rates.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (root / "desk-settings.json").write_text(
        json.dumps({"usd_gbp_rates_csv": "rates.csv"}), encoding="utf-8"
    )


def _mirror(root: Path, adjustments: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    _make_pack(root, adjustments)
    _make_rate(root)
    data = mirror_data(root, 2025)
    assert data is not None
    return data


def test_mirror_data_none(tmp_path: Path) -> None:
    _make_pack(tmp_path)
    _make_rate(tmp_path)
    assert mirror_data(tmp_path, 2027) is None

    no_rates = tmp_path / "no_rates"
    no_rates.mkdir()
    _make_pack(no_rates)
    found = mirror_data(no_rates, 2025)
    assert found is not None
    assert found["rates_source"].endswith("boe-xudluss-usd-gbp.csv")
    assert "2024-03-01" in found["rates_report"]["missing_days"]

    no_pack = tmp_path / "no_pack"
    no_pack.mkdir()
    _make_rate(no_pack)
    assert mirror_data(no_pack, 2025) is None


def test_boxes(tmp_path: Path) -> None:
    mirror = _mirror(tmp_path)
    boxes = mirror["boxes"]
    assert boxes["13.1"] == "2"
    assert boxes["13.2"] == "100.00"
    assert boxes["13.3"] == "100.00"
    assert boxes["13.4"] == "12.00"
    assert boxes["13.5"] == "12.00"


def test_adjustment(tmp_path: Path) -> None:
    adjustments = [{"label": "Retag", "usd": "-10", "tiles": ["capital_gains", "other_gains"]}]
    mirror = _mirror(tmp_path, adjustments)
    boxes = mirror["boxes"]
    assert boxes["13.5"] == "17.00"
    assert boxes["13.2"] == "100.00"
    assert mirror["rates_report"]["undated"] == ["Retag"]
    _headers, rows, _ = capital_table(mirror)
    assert any(row[0] == "adjustment" for row in rows)


def test_tables(tmp_path: Path) -> None:
    mirror = _mirror(tmp_path)

    _, income_rows, _ = income_table(mirror)
    assert any(row[0] == "total" and row[3] == "10.00" for row in income_rows)
    assert any(row[5] == "18" and row[6] == BOX_18 for row in income_rows)

    _, gift_rows, _ = gifts_table(mirror)
    assert len(gift_rows) == 2
    assert gift_rows[0][3] == "20.00"
    assert gift_rows[-1][:4] == ["total", "", "", "20.00"]

    _, cost_rows, _ = costs_table(mirror)
    assert len(cost_rows) == 3
    assert cost_rows[0][3] == "5.00"
    assert cost_rows[1][3] == "1.00"
    assert cost_rows[-1][3] == "6.00"

    _, other_rows, _ = other_table(mirror)
    assert len(other_rows) == 2
    assert other_rows[-1][3] == "-12.00"

    assert mirror["notes"][0] == LABEL + "."
    assert any(note.startswith("Cross-check at one rate of") for note in mirror["notes"])


def test_apply_boxes(tmp_path: Path) -> None:
    mirror = _mirror(tmp_path)
    view: Dict[str, Any] = {
        "banner": "B",
        "boxes": [
            {"box": box, "value": "x", "note": ""}
            for box in ("13.1", "13.4", "13.6", "45", "53", "54")
        ],
    }
    apply_boxes(view, mirror)
    by_box = {box["box"]: box for box in view["boxes"]}
    assert by_box["13.1"]["value"] == "2"
    assert by_box["45"]["value"] == ""
    assert by_box["45"]["note"]
    assert by_box["53"]["value"] == ""
    assert by_box["53"]["note"]
    assert by_box["13.6"]["value"] == "x"
    assert "0.5" in by_box["54"]["value"]
    assert view["banner"].endswith(LABEL + ".")


def test_hmrc_lines(tmp_path: Path) -> None:
    mirror = _mirror(tmp_path)
    lines = hmrc_lines(mirror, ["BANNER"])
    assert "TR3 box 17 income: 10.00" in lines
    assert any(line.startswith("SA108 box 45:") for line in lines)


def _bundle(year: int) -> Dict[str, Any]:
    start, end = period_bounds(year)
    return {
        "year": year,
        "start": start,
        "end": end,
        "rows": [],
        "disposals": [],
        "income_rows": [],
        "pools": {},
        "all_rows": [],
        "valuation_method": "",
    }


def test_downloads_switch_for_a_whole_mirror_year(tmp_path: Path) -> None:
    _make_pack(tmp_path)
    _make_rate(tmp_path)
    bundle = with_mirror(_bundle(2025), tmp_path)
    capital = build_table("capital-gains", bundle)
    assert any(note.startswith(LABEL) for note in capital["notes"])
    totals = {row[11]: row[12] for row in capital["rows"] if row[0] == "total"}
    assert totals["13.4"] == "12.00" and totals["13.5"] == "12.00"
    holdings = build_table("holdings", bundle)
    assert ENGINE in holdings["notes"]
    hmrc = pdf_lines("hmrc-summary", bundle)
    assert "TR3 box 17 income: 10.00" in hmrc
    report = complete_report(bundle)
    assert report["tr3"][1]["amount"] == ""
    assert any(note.startswith(LABEL) for note in report["mirror_notes"])
    assert [row["amount"] for row in report["sa108"]][3] == "12.00"


def test_downloads_keep_the_engine_otherwise(tmp_path: Path) -> None:
    _make_pack(tmp_path)
    _make_rate(tmp_path)
    assert "mirror" not in with_mirror(_bundle(2027), tmp_path)
    partial = _bundle(2025)
    partial["end"] = partial["start"]
    assert "mirror" not in with_mirror(partial, tmp_path)
    assert "mirror" not in with_mirror(_bundle(2025), None)


def test_a_day_with_no_rate_is_reported_and_left_out(tmp_path: Path) -> None:
    _make_pack(tmp_path)
    _make_rate(tmp_path)
    (tmp_path / "rates.csv").write_text("date,rate\n2024-05-01,0.4\n", encoding="utf-8")
    mirror = mirror_data(tmp_path, 2025)
    assert mirror is not None
    report = mirror["rates_report"]
    assert report["missing_rows"] > 0
    assert "2024-04-01" in report["missing_days"]
    assert any("had no rate" in note for note in mirror["notes"])
    assert mirror["boxes"]["13.2"] == "64.00"


def test_adjustment_with_dated_rows_uses_daily_rates(tmp_path: Path) -> None:
    item = {
        "label": "Dated",
        "usd": "-30",
        "tiles": ["capital_gains"],
        "rows": [{"date": "2024-05-01", "usd": "-10"}, {"date": "2024-05-31", "usd": "-20"}],
    }
    mirror = _mirror(tmp_path, [item])
    assert mirror["boxes"]["13.5"] == "28.00"
    assert not mirror["rates_report"]["undated"]


def test_buyback_cost_uses_the_buy_back_date_rate(tmp_path: Path) -> None:
    """A made-up 30-day match: sold 1 May (0.4), bought back 31 May (0.6)."""
    _make_pack(tmp_path)
    _make_rate(tmp_path)
    rows = GAINS_ROWS + ["2024-05-01 10:00,2024-05-31 09:00,CCC,1,100,150,50,Bnb rule pool,W3"]
    pack_dir = tmp_path / "koinly-mirror" / LABEL_YEAR
    _write_csv(pack_dir / "capital_gains_report.csv", GAINS_HEADER, rows)
    before = mirror_data(tmp_path, 2025)
    assert before is not None
    bnb = next(row for row in before["disposals"] if row["koinly_note"] == "Bnb rule pool")
    assert bnb["proceeds"] == "60.00"
    assert bnb["cost"] == "60.00"
    assert bnb["gain"] == "0.00"
    report = before["rates_report"]
    assert report["buyback_rows"] == 1
    assert report["buyback_change"] == Decimal("20.0")
    assert any(note.startswith(BUYBACK_LABEL) for note in before["notes"])
    assert BUYBACK_LABEL in before["method"]
    # The other rows stay at the sale date; the tile and box 13.4 lose the 20 pounds.
    total = sum(Decimal(row["gain"]) for row in before["disposals"])
    assert before["tiles_gbp"]["capital_gains"] == total
    assert before["boxes"]["13.3"] == "160.00"  # 52 + 48 at sale dates, 60 at buy-back


def test_buyback_without_a_rate_keeps_the_sale_date(tmp_path: Path) -> None:
    _make_pack(tmp_path)
    _make_rate(tmp_path)
    rows = ["2024-05-01 10:00,2025-01-01 09:00,CCC,1,100,150,50,Bnb rule pool,W3"]
    _write_csv(
        tmp_path / "koinly-mirror" / LABEL_YEAR / "capital_gains_report.csv", GAINS_HEADER, rows
    )
    data = mirror_data(tmp_path, 2025)
    assert data is not None
    assert data["disposals"][0]["cost"] == "40.00"
    assert data["rates_report"]["buyback_no_rate"] == ["2025-01-01"]
    assert any("sale-date rate is kept: 2025-01-01" in note for note in data["notes"])
