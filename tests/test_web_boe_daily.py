# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tests for the Bank of England daily USD to GBP rates."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from bittytax.web.boe_daily import LOOKBACK_DAYS, RATES_FILE, DailyRates, load_rates

RATES = {"2024-05-03": Decimal("0.5"), "2024-05-06": Decimal("0.4")}


def test_convert_at_date_with_rate() -> None:
    rates = DailyRates(dict(RATES))
    assert rates.convert(Decimal("10"), "2024-05-06") == Decimal("4.0")
    assert not rates.missing


def test_weekend_takes_friday_rate() -> None:
    rates = DailyRates(dict(RATES))
    assert rates.convert(Decimal("10"), "2024-05-04") == Decimal("5.0")
    assert rates.convert(Decimal("10"), "2024-05-05") == Decimal("5.0")
    assert rates.convert(Decimal("10"), "2024-05-05 10:00") == Decimal("5.0")
    assert not rates.missing


def test_missing_day_is_recorded() -> None:
    rates = DailyRates(dict(RATES))
    day = "2024-05-06"
    later = "2024-05-20"
    assert rates.rate_on(later) is None
    assert rates.convert(Decimal("10"), later) == Decimal(0)
    assert rates.convert(Decimal("0"), later) == Decimal(0)
    assert rates.convert(Decimal("5"), day) == Decimal("2.0")
    report = rates.report()
    assert report["missing_days"] == [later]
    assert report["missing_rows"] == 1
    assert report["missing_usd"] == Decimal("10")
    assert LOOKBACK_DAYS >= 0


def test_convert_undated() -> None:
    rates = DailyRates(dict(RATES), indicative=Decimal("0.25"))
    assert rates.convert_undated("opening", Decimal("8")) == Decimal("2.00")
    assert rates.report()["undated"] == ["opening"]

    no_indicative = DailyRates(dict(RATES))
    assert no_indicative.convert_undated("opening", Decimal("8")) == Decimal(0)
    assert no_indicative.report()["undated"] == ["opening"]


@pytest.mark.parametrize("day", ["", "not-a-date", "2024-13-40"])
def test_rate_on_invalid_date(day: str) -> None:
    rates = DailyRates(dict(RATES))
    assert rates.rate_on(day) is None


def test_load_rates_bundled(tmp_path: Path) -> None:
    rates, source = load_rates(tmp_path)
    assert rates
    assert source.endswith(RATES_FILE)


def test_load_rates_from_setting(tmp_path: Path) -> None:
    (tmp_path / "desk-settings.json").write_text(
        json.dumps({"usd_gbp_rates_csv": "my.csv"}), encoding="utf-8"
    )
    (tmp_path / "my.csv").write_text("date,rate\n2024-05-03,0.5\n", encoding="utf-8")
    rates, source = load_rates(tmp_path)
    assert rates == {"2024-05-03": Decimal("0.5")}
    assert source.endswith("my.csv")


def test_load_rates_missing_setting_falls_back(tmp_path: Path) -> None:
    (tmp_path / "desk-settings.json").write_text(
        json.dumps({"usd_gbp_rates_csv": "absent.csv"}), encoding="utf-8"
    )
    rates, source = load_rates(tmp_path)
    assert rates
    assert source.endswith(RATES_FILE)


def test_convert_row_counts_exact_and_approximate_rows() -> None:
    rates = DailyRates(dict(RATES))
    exact = rates.convert_row("Retag", {"date": "2024-05-04 23:00:05 UTC", "usd": "-10"})
    approx = rates.convert_row("Retag", {"date": "2024-05-06", "usd": "20", "approximate": True})
    assert exact == Decimal("-5.0")
    assert approx == Decimal("8.0")
    report = rates.report()
    assert report["dated_rows"] == 1
    assert report["approximate"] == ["Retag (2024-05-06)"]


def test_convert_row_without_date_is_missing_not_guessed() -> None:
    rates = DailyRates(dict(RATES), Decimal("0.9"))
    assert rates.convert_row("Retag", {"usd": "10"}) == Decimal(0)
    assert rates.report()["missing_rows"] == 1
