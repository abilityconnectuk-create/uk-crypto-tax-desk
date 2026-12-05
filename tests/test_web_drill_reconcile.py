# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Drill-down lines add to the Koinly-matching capital gains total, adjustments included.

Made-up Koinly rows and made-up daily rates only.
"""

from __future__ import annotations

import threading
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from test_web_desk import _Browser
from test_web_koinly_reports import (
    GAINS_HEADER,
    GAINS_ROWS,
    LABEL_YEAR,
    _make_pack,
    _make_rate,
    _write_csv,
)

from bittytax.web.drill import reconcile
from bittytax.web.koinly_reports import figures, mirror_data
from bittytax.web.server import bind_server

ADJUSTMENTS: List[Dict[str, Any]] = [
    {
        "label": "Made-up futures venue",
        "usd": "-30.335",
        "tiles": ["capital_gains"],
        "rows": [
            {"date": "2024-05-01", "usd": "-10.111"},
            {"date": "2024-05-31", "usd": "-20.224", "approximate": True},
        ],
    },
    {
        "label": "Made-up one-day fix",
        "usd": "3.333",
        "date": "2024-06-03",
        "tiles": ["capital_gains"],
    },
    {"label": "Made-up undated fix", "usd": "1.111", "tiles": ["capital_gains"]},
    {"label": "Made-up other gain only", "usd": "99", "tiles": ["other_gains"]},
]
ODD_ROWS = [
    "2024-06-03 10:00,2024-01-01 09:00,DDD,1,10.001,13.334,3.333,Section 104 pool,W4",
    "2024-06-04 10:00,2024-05-31 09:00,EEE,1,10.003,11.114,1.111,Bnb rule pool,W4",
]


def _desk(root: Path) -> Dict[str, Any]:
    _make_pack(root, ADJUSTMENTS)
    _make_rate(root)
    _write_csv(
        root / "koinly-mirror" / LABEL_YEAR / "capital_gains_report.csv",
        GAINS_HEADER,
        GAINS_ROWS + ODD_ROWS,
    )
    mirror = mirror_data(root, 2025)
    assert mirror is not None
    return mirror


def test_lines_reconcile_to_the_capital_total_with_adjustments(tmp_path: Path) -> None:
    mirror = _desk(tmp_path)
    lines = mirror["drill"]
    kinds = [row["kind"] for row in lines]
    assert kinds.count("disposal") == len(GAINS_ROWS + ODD_ROWS)
    assert kinds.count("adjustment") == 4  # two dated rows, one single date, one undated
    assert all("other gain only" not in row["asset"] for row in lines)
    notes = {row["note"] for row in lines if row["kind"] == "adjustment"}
    assert any(note.startswith("Approximate") for note in notes)
    assert any(note.startswith("No date") for note in notes)
    shown = figures(mirror)["capital_gains"]
    check = reconcile(lines, shown, mirror["capital_exact"])
    assert Decimal(check["unexplained_exact"]) == 0
    parts = Decimal(check["line_rounding_exact"]) + Decimal(check["total_rounding_exact"])
    assert Decimal(check["difference"]) == parts
    assert check["shown"] == shown
    wrong = reconcile(lines, shown, str(Decimal(mirror["capital_exact"]) + Decimal("6.39")))
    assert Decimal(wrong["unexplained_exact"]) == Decimal("-6.39")
    without = reconcile(
        [row for row in lines if row["kind"] == "disposal"], shown, mirror["capital_exact"]
    )
    assert Decimal(without["unexplained_exact"]) != 0


def test_drill_page_lists_adjustments_and_explains_any_gap(tmp_path: Path) -> None:
    _desk(tmp_path)
    httpd = bind_server(tmp_path, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    browser = _Browser(f"http://127.0.0.1:{int(httpd.server_address[1])}")
    try:
        page = browser.get("/drill?tax_year=2025")
        assert "Adjustments in capital gains" in page and "Made-up futures venue" in page
        assert "(4 from adjustments)" in page
        assert "They agree to the penny." in page or "anything else: £0" in page
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_check_parts_show_tidy_pennies() -> None:
    rows = [
        {"gain": "0.00", "exact": "0.004"},
        {"gain": "0.00", "exact": "0.0041"},
        {"gain": "1.00", "exact": "1.00000001"},
    ]
    check = reconcile(rows, "1.01", "1.00810001")
    assert check["line_rounding"] == "-0.01" and check["total_rounding"] == "0.00"
    assert check["unexplained"] == "0.00" and check["unexplained_exact"] == "0E-8"
    assert reconcile(rows, "1.00", "1.00810001")["total_rounding"] == "0.01"
