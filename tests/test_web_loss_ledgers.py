# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Negligible-value claims, capital losses and miscellaneous income losses."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from bittytax.web.errors import DeskError
from bittytax.web.loss_ledgers import (
    allowance_for,
    bucket_for,
    capital_ledger,
    claim_whole_pool,
    connected_person,
    miscellaneous_ledger,
    negligible_schedule,
)
from bittytax.web.rules import parameter

_TODAY = date(2026, 11, 28)


def test_a_negligible_value_claim_is_the_whole_pool(tmp_path: Path) -> None:
    saved = claim_whole_pool(
        tmp_path,
        "SAMPLE",
        "sam",
        value="0",
        on_date="2026-06-01",
        pool_cost="40",
        pool_quantity="10",
        claim_quantity="10",
    )
    assert saved["claim_date"] == "2026-06-01"
    assert saved["whole_pool"] == "true"
    assert saved["accountant"] == "ACCOUNTANT"
    assert saved["confirmed"] == "false"
    board = negligible_schedule(
        [{"asset": "SAMPLE", "claim_date": "2026-06-01", "whole_pool": "true", "pool_cost": "40"}],
        2027,
    )
    assert board["rows"][0]["accountant"] == "ACCOUNTANT"
    assert board["rows"][0]["whole_pool"] == "yes"
    assert board["confirmed"] is False
    with pytest.raises(DeskError, match="whole section 104 pool"):
        claim_whole_pool(
            tmp_path,
            "SAMPLE",
            "sam",
            value="0",
            on_date="2026-06-01",
            pool_cost="40",
            pool_quantity="10",
            claim_quantity="4",
        )


def test_brought_forward_losses_stop_at_the_allowance_and_connected_losses_stay_apart() -> None:
    stopped = capital_ledger(
        [{"year": 2026, "gains": Decimal(5000), "losses": Decimal(0), "connected": []}],
        Decimal(4000),
        {2026: Decimal(3000)},
        _TODAY,
    )
    row = stopped["rows"][0]
    assert row["brought_used"] == "2000.00"
    assert row["carried"] == "2000.00"
    assert parameter(2026, "annual_exempt_amount") == "3000"
    mixed = capital_ledger(
        [
            {
                "year": 2026,
                "gains": Decimal(5000),
                "losses": Decimal(1000),
                "connected": [{"person": "Alex Sample", "gain": Decimal(0), "loss": Decimal(400)}],
            }
        ],
        Decimal(4000),
        {2026: Decimal(3000)},
        _TODAY,
    )
    mixed_row = mixed["rows"][0]
    assert mixed_row["carried"] == "3000.00"
    assert mixed_row["connected"][0]["carried"] == "400.00"
    assert mixed_row["connected"][0]["in_general_pool"] == "no"
    assert mixed_row["connected"][0]["offsets_other_people"] == "no"
    old = capital_ledger(
        [{"year": 2022, "gains": Decimal(0), "losses": Decimal(40), "connected": []}],
        Decimal(0),
        {2022: Decimal(12300)},
        _TODAY,
    )
    assert old["rows"][0]["deadline"] == "2026-04-05"
    assert old["rows"][0]["warning"] == "past"
    assert "Unconfirmed" in old["banner"]
    assert connected_person({"note": "connected person: Alex Sample"}) == "Alex Sample"


def test_miscellaneous_losses_stay_in_four_buckets_and_the_allowance_is_not_elected() -> None:
    board = miscellaneous_ledger(
        [
            {"year": 2026, "bucket": "futures", "receipts": "0", "expenses": "0", "loss": "50"},
            {"year": 2026, "bucket": "staking", "receipts": "80", "expenses": "10", "loss": "0"},
            {"year": 2026, "bucket": "derivatives", "receipts": "0", "expenses": "0", "loss": "5"},
            {"year": 2026, "bucket": "other", "receipts": "20", "expenses": "0", "loss": "0"},
            {"year": 2027, "bucket": "futures", "receipts": "40", "expenses": "0", "loss": "0"},
        ],
        Decimal(1000),
    )
    first = {item["bucket"]: item for item in board["rows"][0]["buckets"]}
    assert list(first) == ["futures", "derivatives", "staking", "other"]
    assert first["futures"]["carried"] == "50.00"
    assert first["futures"]["offsets_capital_gains"] == "no"
    assert first["futures"]["capital_offset"] == "0.00"
    assert first["staking"]["used"] == "0.00"
    assert first["derivatives"]["carried"] == "5.00"
    assert first["futures"]["accountant"] == "ACCOUNTANT"
    assert first["futures"]["confirmed"] == "no"
    allowance = board["rows"][0]["allowance"]
    assert allowance["gross_receipts"] == "100.00"
    assert allowance["uses_gross_receipts"] is True
    assert allowance["within_allowance"] is True
    assert allowance["elected"] is False
    second = {item["bucket"]: item for item in board["rows"][1]["buckets"]}
    assert second["futures"]["used"] == "40.00"
    assert second["futures"]["carried"] == "10.00"
    assert second["staking"]["carried"] == "0.00"
    gross = miscellaneous_ledger(
        [{"year": 2026, "bucket": "other", "receipts": "1500", "expenses": "1400", "loss": "0"}],
        Decimal(1000),
    )
    test = gross["rows"][0]["allowance"]
    assert test["gross_receipts"] == "1500.00"
    assert test["within_allowance"] is False
    assert test["elected"] is False
    assert board["offsets_capital_gains"] is False
    assert bucket_for({"type": "Margin-Loss", "note": "perpetual"}) == "futures"
    assert bucket_for({"type": "Trade", "note": "option"}) == "derivatives"
    figure = allowance_for(2026)
    assert figure["amount"] == "1000.00"
    assert figure["source"] == "year configuration"
