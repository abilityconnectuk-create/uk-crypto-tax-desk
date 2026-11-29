# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
# pylint: disable=protected-access
"""Indexed matching and pooling stay identical to the direct scans.

The rows are made up. Nothing here is a real address, key or tax return.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from bittytax.tax import TaxCalculator
from bittytax.web.engine_run import run_tax_year, run_tax_years
from bittytax.web.matching import apply_auto_matches, load_settings, propose, propose_scan
from bittytax.web.store import Desk

_ROOT = Path(__file__).resolve().parents[1]


def _synthetic() -> Any:
    path = _ROOT / "tools" / "synthetic_koinly.py"
    spec = importlib.util.spec_from_file_location("synthetic_koinly", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Missing synthetic generator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pairs(items: List[Dict[str, Any]]) -> List[Tuple[str, str, str]]:
    return [(str(item["out_id"]), str(item["in_id"]), str(item["score"])) for item in items]


def _figures(report: Dict[str, Any]) -> str:
    kept = {key: report[key] for key in ("summary", "disposals", "income", "holdings")}
    return json.dumps(kept, sort_keys=True)


def test_matches_and_totals_match_the_direct_scan(tmp_path: Path) -> None:
    module = _synthetic()
    _name, payload = module.koinly_files(1200, 1)[0]
    desk = Desk(tmp_path)
    desk.import_bytes("sample.csv", payload, auto_match=False)
    settings = load_settings(desk.root)
    rows = desk.all_rows()
    assert _pairs(propose(rows, settings)) == _pairs(propose_scan(rows, settings))

    auto = int(settings["auto_score"])
    expected = [item for item in propose_scan(rows, settings) if int(item["score"]) >= auto]
    apply_auto_matches(desk, "local")
    log_path = desk.root / "matches.jsonl"
    logged = []
    if log_path.is_file():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            logged.append((row["out_id"], row["in_id"], row["score"]))
    assert logged == _pairs(expected)

    path = str(desk.records_path)
    indexed_sell = TaxCalculator.match_sell
    indexed_buy = TaxCalculator.match_buyback
    TaxCalculator.match_sell = TaxCalculator._match_sell_scan  # type: ignore[method-assign]
    TaxCalculator.match_buyback = TaxCalculator._match_buyback_scan  # type: ignore[method-assign]
    try:
        scanned = run_tax_year(path, 2024)
    finally:
        TaxCalculator.match_sell = indexed_sell  # type: ignore[method-assign]
        TaxCalculator.match_buyback = indexed_buy  # type: ignore[method-assign]
    indexed = run_tax_year(path, 2024)
    assert _figures(indexed) == _figures(scanned)

    together = run_tax_years(path, [2023, 2024, 2025])
    for year in (2023, 2024, 2025):
        alone = run_tax_year(path, year)
        assert _figures(together[year]) == _figures(alone)
        assert together[year]["messages"] == alone["messages"]
