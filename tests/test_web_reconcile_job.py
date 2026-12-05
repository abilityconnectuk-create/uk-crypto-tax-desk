# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tests for :mod:`bittytax.web.reconcile_job`.

The tests use the repository's sample Koinly CSVs, copied into a temporary
imports tree, and a fake ``desk_figures`` callable so that no real
:class:`~bittytax.web.store.Desk` is ever constructed.
"""

from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path
from typing import Dict, Mapping, Optional

import pytest

from bittytax.web import reconcile_job
from bittytax.web.errors import DeskError
from bittytax.web.koinly_reconcile import METRICS, koinly_metrics

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = ROOT / "examples" / "koinly-sample-gains-summary.csv"
COMPLETE = ROOT / "examples" / "koinly-sample-complete.csv"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig") if path.is_file() else ""


def _sample_figures() -> Dict[str, Optional[Decimal]]:
    return koinly_metrics(_read(SUMMARY), _read(COMPLETE))


def _desk_like_koinly() -> reconcile_job.DeskMetrics:
    """A ``desk_figures`` callable returning the Koinly figures for any year."""

    figures = _sample_figures()

    def _figures(_year: int) -> Mapping[str, Decimal]:
        found: Dict[str, Decimal] = {}
        for name in METRICS:
            value = figures.get(name)
            if value is not None:
                found[name] = value
        return found

    return _figures


def _place(imports: Path, month: str, year: int) -> Path:
    folder = imports / "koinly" / month / str(year)
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SUMMARY, folder / "summary.csv")
    shutil.copyfile(COMPLETE, folder / "complete.csv")
    return folder


def test_no_folder_for_month(tmp_path: Path) -> None:
    imports = tmp_path / "imports"
    out = tmp_path / "out"
    report = reconcile_job.build("2027-01", imports, out, None)
    assert not report["years"]
    assert "No new Koinly export" in report["note"]
    paths = reconcile_job.write(report, out)
    assert len(paths) == 2
    assert paths[0].suffix == ".md"
    assert paths[1].suffix == ".json"
    assert paths[0].is_file()
    assert paths[1].is_file()


def test_bad_month_raises(tmp_path: Path) -> None:
    with pytest.raises(DeskError):
        reconcile_job.build("2027-13", tmp_path / "imports", tmp_path / "out", None)
    with pytest.raises(DeskError):
        reconcile_job.build("not-a-month", tmp_path / "imports", tmp_path / "out", None)


def test_2027_matches_desk(tmp_path: Path) -> None:
    imports = tmp_path / "imports"
    out = tmp_path / "out"
    _place(imports, "2027-01", 2027)
    report = reconcile_job.build("2027-01", imports, out, _desk_like_koinly())
    entry = report["years"]["2027"]
    assert isinstance(entry["desk"], dict)
    rows = entry["desk"]["rows"]
    assert rows
    assert not any(row.get("unexplained") for row in rows)
    text = reconcile_job.markdown(report)
    assert "| gains |" in text


def test_2026_is_koinly_matching(tmp_path: Path) -> None:
    imports = tmp_path / "imports"
    out = tmp_path / "out"
    _place(imports, "2026-01", 2026)
    report = reconcile_job.build("2026-01", imports, out, _desk_like_koinly())
    entry = report["years"]["2026"]
    assert isinstance(entry["desk"], str)
    assert "Koinly-matching" in entry["desk"]


def test_month_over_month_changes(tmp_path: Path) -> None:
    imports = tmp_path / "imports"
    out = tmp_path / "out"

    _place(imports, "2026-11", 2026)
    first = reconcile_job.build("2026-11", imports, out, None)
    reconcile_job.write(first, out)

    # Identical files: no change reported.
    _place(imports, "2026-12", 2026)
    same = reconcile_job.build("2026-12", imports, out, None)
    since = same["years"]["2026"]["since"]
    assert isinstance(since, dict)
    assert since["month"] == "2026-11"
    assert since["changes"] == []
    assert "No change in Koinly since 2026-11" in reconcile_job.markdown(same)

    # Now change one figure in the complete CSV for a later month.
    folder = _place(imports, "2027-01", 2026)
    complete = folder / "complete.csv"
    lines = complete.read_text(encoding="utf-8-sig").splitlines()
    assert len(lines) > 2
    # Drop the last data line so at least one figure differs.
    complete.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")

    changed = reconcile_job.build("2027-01", imports, out, None)
    since = changed["years"]["2026"]["since"]
    assert isinstance(since, dict)
    assert since["month"] == "2026-11"
    assert since["changes"]


def test_header_only_csv_raises(tmp_path: Path) -> None:
    imports = tmp_path / "imports"
    out = tmp_path / "out"
    folder = imports / "koinly" / "2027-01" / "2027"
    folder.mkdir(parents=True)
    header = _read(SUMMARY).splitlines()[0]
    (folder / "summary.csv").write_text(header + "\n", encoding="utf-8")
    (folder / "complete.csv").write_text(header + "\n", encoding="utf-8")
    with pytest.raises(DeskError, match="no rows"):
        reconcile_job.build("2027-01", imports, out, None)


def test_write_refuses_repo_out(tmp_path: Path) -> None:
    imports = tmp_path / "imports"
    report = reconcile_job.build("2027-01", imports, tmp_path / "out", None)
    inside = ROOT / "tmp-reconcile-test"
    with pytest.raises(DeskError):
        reconcile_job.write(report, inside)
    assert not inside.exists()


def test_idempotent_and_main(tmp_path: Path) -> None:
    imports = tmp_path / "imports"
    out = tmp_path / "out"
    _place(imports, "2027-01", 2027)
    first = reconcile_job.build("2027-01", imports, out, _desk_like_koinly())
    second = reconcile_job.build("2027-01", imports, out, _desk_like_koinly())
    assert first == second

    missing = tmp_path / "missing-data"
    code = reconcile_job.main(
        [
            "--imports",
            str(imports),
            "--out",
            str(out),
            "--data-dir",
            str(missing),
            "--month",
            "2027-02",
        ]
    )
    assert code == 0
    written = out / "koinly-reconcile-2027-02.md"
    assert written.is_file()
    payload = json.loads((out / "koinly-reconcile-2027-02.json").read_text(encoding="utf-8"))
    assert payload["years"] == {}
