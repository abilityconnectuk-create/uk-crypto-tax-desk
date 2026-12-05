# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""The accountant zip explains each file and keeps the review banner."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from bittytax.web.accountant_pack import build_zip
from bittytax.web.store import Desk

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "web-sample-koinly.csv"


def test_the_pack_contains_the_named_files(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.import_bytes(SAMPLE.name, SAMPLE.read_bytes())
    blob = build_zip(desk, 2025)
    expected = {
        "README.txt",
        "report.html",
        "report.pdf",
        "disposals.csv",
        "income.csv",
        "holdings.csv",
        "transactions.csv",
        "sa108.csv",
        "accountant-review.txt",
        "awaiting-tax-review.txt",
        "health.csv",
        "audit.txt",
    }
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        assert expected <= set(archive.namelist())
        readme = archive.read("README.txt").decode("utf-8")
        assert "AWAITING TAX REVIEW" in readme
        assert "sa108.csv" in readme
        assert archive.read("report.pdf").startswith(b"%PDF")
        waiting = archive.read("awaiting-tax-review.txt").decode("utf-8")
        assert "AWAITING TAX REVIEW" in waiting
        assert "settings.json" in archive.namelist()
        assert "rules/rule-status.txt" in archive.namelist()
        assert "audit-log.jsonl" in archive.namelist()
        assert "reports/capital-gains.csv" in archive.namelist()
        assert "ledgers/capital-loss.csv" in archive.namelist()
        status = archive.read("rules/rule-status.txt").decode("utf-8")
        assert "confirmed" in status
        assert "unconfirmed" in status
        assert b"\r" not in archive.read("reports/capital-gains.csv")
        comparison = archive.read("koinly-comparison.txt").decode("utf-8")
        assert "No Koinly report" in comparison


def test_mirror_year_pack_uses_koinly_matching_figures(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.import_bytes(SAMPLE.name, SAMPLE.read_bytes())
    folder = tmp_path / "koinly-mirror" / "2024-25"
    folder.mkdir(parents=True)
    head = "Report\n\n"
    (folder / "x_transaction_history.csv").write_text(
        head + "Date,Type,Tag,Net Value (USD),Fee Value (USD)\n2024-05-01,transfer,,0,2.00\n",
        encoding="utf-8",
    )
    (folder / "x_capital_gains_report.csv").write_text(
        head + "Date Sold,Asset,Cost (USD),Proceeds (USD),Gain / loss,Notes,Wallet Name\n"
        "2024-05-02 10:00,AAA,10,30,20.00,,W\n",
        encoding="utf-8",
    )
    (tmp_path / "bridge-reference.json").write_text(
        '{"2024-25": {"gbp_per_usd": "0.5"}}', encoding="utf-8"
    )
    (tmp_path / "rates.csv").write_text("date,rate\n2024-05-01,0.5\n", encoding="utf-8")
    (tmp_path / "desk-settings.json").write_text(
        '{"usd_gbp_rates_csv": "rates.csv"}', encoding="utf-8"
    )
    with zipfile.ZipFile(io.BytesIO(build_zip(desk, 2025))) as archive:
        readme = archive.read("README.txt").decode("utf-8")
        assert readme.startswith("Koinly-matching (from Koinly exports), not the desk engine.")
        boxes = archive.read("sa108.csv").decode("utf-8")
        assert "13.4,Gains in the year, before losses,10.00" in boxes.replace('"', "")
        assert "Koinly-matching" in archive.read("reports/capital-gains.csv").decode("utf-8")
        assert "Desk engine, not Koinly-matching" in archive.read("reports/holdings.csv").decode(
            "utf-8"
        )
        cover = archive.read("cover.txt").decode("utf-8")
        assert "10.00" in cover
