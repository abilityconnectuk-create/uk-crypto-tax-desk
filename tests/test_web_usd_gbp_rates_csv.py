# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Optional local USD to GBP rates CSV for the Koinly comparison."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from bittytax.web.desk_settings import (
    load_settings,
    page_model,
    save_pricing,
    usd_gbp_rates,
)
from bittytax.web.errors import DeskError

CACHE = {
    "USD|2025-04-30": {"price": "0.80"},
    "USD|2025-05-02": {"price": "0.79"},
    "BTC|2025-05-01": {"price": "70000"},
}


def _desk(tmp_path: Path) -> Path:
    (tmp_path / "price-cache.json").write_text(json.dumps(CACHE), encoding="utf-8")
    return tmp_path


def _save(root: Path, rates_path: str) -> None:
    settings = load_settings(root)
    form = {
        "source_order": ", ".join(settings["source_order"]),
        "trusted_coins": ", ".join(settings["trusted_coins"]),
        "usd_gbp_rates_csv": rates_path,
    }
    save_pricing(root, form, "tester")


def test_default_empty_path_uses_cache_only(tmp_path: Path) -> None:
    root = _desk(tmp_path)
    assert load_settings(root)["usd_gbp_rates_csv"] == ""
    assert usd_gbp_rates(root) == {
        "2025-04-30": Decimal("0.80"),
        "2025-05-02": Decimal("0.79"),
    }


def test_csv_fills_missing_day(tmp_path: Path) -> None:
    root = _desk(tmp_path)
    (root / "rates.csv").write_text("date,rate\n2025-05-01,0.75\n", encoding="utf-8")
    _save(root, "rates.csv")
    rates = usd_gbp_rates(root)
    assert rates["2025-05-01"] == Decimal("0.75")
    assert rates["2025-04-30"] == Decimal("0.80")
    assert page_model(root)["usd_gbp_rates_csv"] == "rates.csv"


def test_cache_wins_on_shared_day(tmp_path: Path) -> None:
    root = _desk(tmp_path)
    (root / "rates.csv").write_text("day,gbp_per_usd\n2025-04-30,0.50\n", encoding="utf-8")
    _save(root, "rates.csv")
    assert usd_gbp_rates(root)["2025-04-30"] == Decimal("0.80")


def test_absolute_path_allowed(tmp_path: Path) -> None:
    root = _desk(tmp_path)
    rates_file = tmp_path / "elsewhere.csv"
    rates_file.write_text("date,usd_gbp\n2025-05-03,0.77\n", encoding="utf-8")
    _save(root, str(rates_file.resolve()))
    assert usd_gbp_rates(root)["2025-05-03"] == Decimal("0.77")


def test_web_address_rejected_and_empty_allowed(tmp_path: Path) -> None:
    root = _desk(tmp_path)
    with pytest.raises(DeskError):
        _save(root, "https://example.com/rates.csv")
    with pytest.raises(DeskError):
        _save(root, "http://example.com/rates.csv")
    _save(root, "")
    assert load_settings(root)["usd_gbp_rates_csv"] == ""


def test_missing_file_raises(tmp_path: Path) -> None:
    root = _desk(tmp_path)
    _save(root, "absent.csv")
    with pytest.raises(DeskError):
        usd_gbp_rates(root)


def test_comment_and_bad_line_skipped(tmp_path: Path) -> None:
    root = _desk(tmp_path)
    (root / "rates.csv").write_text(
        "# made-up rates\n"
        "date,rate\n"
        "\n"
        "# another comment\n"
        "2025-05-01,0.75\n"
        "not-a-date,0.70\n"
        "2025-05-04,abc\n"
        "2025-05-05,0.74\n",
        encoding="utf-8",
    )
    _save(root, "rates.csv")
    rates = usd_gbp_rates(root)
    assert rates["2025-05-01"] == Decimal("0.75")
    assert rates["2025-05-05"] == Decimal("0.74")
    assert "2025-05-04" not in rates
    assert len(rates) == 4
