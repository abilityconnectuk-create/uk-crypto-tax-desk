# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""A mirror year gives the same Koinly-matching figures on every switched output.

Made-up data only.
"""

from __future__ import annotations

import threading
from datetime import date, datetime, timedelta
from decimal import Decimal
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.request import urlopen

from bittytax.web.bridge import koinly_matching_tiles
from bittytax.web.filing import readiness
from bittytax.web.koinly_reports import LABEL, figures, income_total, mirror_data
from bittytax.web.pack import pack_context
from bittytax.web.report_files import load_bundle, render_csv, with_mirror
from bittytax.web.reports_desk import mark_done, page_model, snapshots
from bittytax.web.server import bind_server
from bittytax.web.store import Desk

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "web-sample-koinly.csv"
HEAD = "Report\n\n"
PERIOD: Dict[str, Any] = {
    "kind": "tax",
    "year": 2025,
    "start": date(2024, 4, 6),
    "end": date(2025, 4, 5),
    "label": "2024/25",
    "ongoing": False,
}


def _setup(root: Path) -> Desk:
    desk = Desk(root)
    desk.import_bytes(SAMPLE.name, SAMPLE.read_bytes())
    folder = root / "koinly-mirror" / "2024-25"
    folder.mkdir(parents=True)
    (folder / "x_transaction_history.csv").write_text(
        HEAD + "Date,Type,Tag,Net Value (USD),Fee Value (USD)\n"
        "2024-05-01 10:00,transfer,,0,2.00\n"
        "2024-05-03 10:00,withdrawal,Cost,4.00,0\n",
        encoding="utf-8",
    )
    (folder / "x_capital_gains_report.csv").write_text(
        HEAD + "Date Sold,Date Acquired,Asset,Amount,Cost (USD),Proceeds (USD),Gain / loss,"
        "Notes,Wallet Name\n"
        "2024-05-02 10:00,2024-05-02 09:00,AAA,1,10,30,20.00,Same day pool,W\n"
        "2024-05-02 11:00,2024-05-20 09:00,BBB,1,100,90,-10.00,Bnb rule pool,W\n"
        "2024-06-03 11:00,,CCC,1,0,0,6.00,External gain,W\n",
        encoding="utf-8",
    )
    (folder / "x_income_report.csv").write_text(
        HEAD + "Date,Asset,Amount,Value (USD),Type,Description,Wallet Name\n"
        "2024-05-06 10:00,AAA,1,8.00,Reward,Made up,W\n",
        encoding="utf-8",
    )
    (root / "bridge-reference.json").write_text(
        '{"2024-25": {"gbp_per_usd": "0.5"}}', encoding="utf-8"
    )
    lines = ["date,rate"]
    day = date(2024, 4, 1)
    while day <= date(2024, 7, 1):
        rate = "0.6" if day >= date(2024, 5, 20) else "0.5"
        lines.append(f"{day.isoformat()},{rate}")
        day += timedelta(days=1)
    (root / "rates.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (root / "desk-settings.json").write_text('{"usd_gbp_rates_csv": "rates.csv"}', encoding="utf-8")
    return desk


def _get(url: str) -> str:
    with urlopen(url, timeout=120) as response:
        return response.read().decode("utf-8")


def test_every_switched_output_gives_the_same_figures(tmp_path: Path) -> None:
    desk = _setup(tmp_path)
    mirror = mirror_data(tmp_path, 2025)
    assert mirror is not None
    boxes = mirror["boxes"]
    # 20 x 0.5 = 10; 30-day match: -10 x 0.5 less cost 100 x (0.6 - 0.5) = -15; 6 x 0.6.
    assert boxes == {
        "13.1": "3",
        "13.2": "60.00",
        "13.3": "65.00",
        "13.4": "13.60",
        "13.5": "15.00",
    }
    expected = figures(mirror)
    assert expected["capital_gains"] == "-1.40"
    assert expected["income"] == income_total(mirror) == "4.00"

    tiles = koinly_matching_tiles(tmp_path, 2025)
    assert tiles is not None
    shown = {key: f"{value.quantize(Decimal('0.01'))}" for key, value in tiles["gbp"].items()}
    assert shown == expected

    bundle = with_mirror(load_bundle(desk, PERIOD["start"], PERIOD["end"], 2025), tmp_path)
    download = render_csv("capital-gains", bundle)
    assert "13.4" in download and "13.60" in download and "15.00" in download

    pack = pack_context(desk, 2025)
    summary = pack["report"]["summary"]
    assert (summary["total_gain"], summary["losses"], summary["gain"]) == (
        "13.60",
        "15.00",
        "-1.40",
    )
    pack_boxes = {box["box"]: box["value"] for box in pack["sa108"]["boxes"]}
    assert all(pack_boxes[box] == value for box, value in boxes.items() if box in pack_boxes)
    assert pack["report"]["koinly_matching"]["label"] == LABEL

    checklist = readiness(desk, 2025)
    assert checklist["basis"] == LABEL
    assert checklist["sa108"] == boxes
    assert checklist["box_17"] == "4.00"

    model = page_model(desk, PERIOD)
    assert model["figures"] == expected
    assert model["basis"] == LABEL
    mark_done(tmp_path, PERIOD, model["figures"], datetime(2026, 12, 5, 9, 30))
    assert snapshots(tmp_path)[-1]["figures"] == expected
    assert page_model(desk, PERIOD)["status"] == "Done"

    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{int(httpd.server_address[1])}"
    try:
        page = _get(base + "/report?tax_year=2025&run=1")
        assert LABEL in page
        assert "13.60" in page and "15.00" in page
        assert "Estimate on the Koinly-matching figures" in page
        assert "Gains on or after 30 October 2024" in page
        printable = _get(base + "/report/pack?tax_year=2025")
        assert LABEL in printable and "13.60" in printable
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_a_year_without_a_pack_stays_on_the_desk_engine(tmp_path: Path) -> None:
    desk = _setup(tmp_path)
    later = dict(PERIOD, year=2026, start=date(2025, 4, 6), end=date(2026, 4, 5), label="2025/26")
    assert page_model(desk, later)["basis"] == ""
    assert "basis" not in readiness(desk, 2026)
    assert "koinly_matching" not in pack_context(desk, 2026)["report"]
