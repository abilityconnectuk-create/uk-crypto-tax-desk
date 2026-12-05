# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tax estimate on the Koinly-matching figures, with the rules-file rates (made-up figures)."""

from __future__ import annotations

from decimal import Decimal

from bittytax.web.mirror_estimate import LABEL, estimate


def test_a_year_with_no_split_uses_the_net_gain_and_both_rates() -> None:
    found = estimate(2026, [("2025-05-01", Decimal("5000")), ("2025-06-01", Decimal("-1000"))])
    assert found["label"] == LABEL
    assert found["after"] is None
    before = found["before"]
    assert before["taxable_gain"] == "1000.00"
    assert before["allowance_used"] == "3000.00"
    assert (before["basic_rate"], before["higher_rate"]) == ("18%", "24%")
    assert (before["cgt_basic"], before["cgt_higher"]) == ("180.00", "240.00")


def test_net_given_by_the_tiles_wins_over_the_rows() -> None:
    found = estimate(2026, [("2025-05-01", Decimal("1"))], net=Decimal("4500"))
    assert found["before"]["taxable_gain"] == "1500.00"


def test_a_loss_year_has_nothing_taxable() -> None:
    found = estimate(2026, [("2025-05-01", Decimal("-989"))])
    assert found["before"]["taxable_gain"] == "0.00"
    assert found["before"]["cgt_higher"] == "0.00"


def test_split_year_sets_losses_and_allowance_against_the_later_rates_first() -> None:
    gains = [
        ("2024-06-01", Decimal("4000")),
        ("2024-11-01", Decimal("2000")),
        ("2024-12-01", Decimal("-500")),
    ]
    found = estimate(2025, gains)
    assert found["split_label"] == "30 October 2024"
    after = found["after"]
    assert after["taxable_gain"] == "0.00"
    assert after["allowance_used"] == "1500.00"
    assert (after["basic_rate"], after["higher_rate"]) == ("18%", "24%")
    before = found["before"]
    assert before["allowance_used"] == "1500.00"
    assert before["taxable_gain"] == "2500.00"
    assert (before["basic_rate"], before["higher_rate"]) == ("10%", "20%")
    assert before["cgt_basic"] == "250.00"


def test_an_undated_adjustment_in_a_split_year_is_not_guessed() -> None:
    found = estimate(2025, [("2024-06-01", Decimal("10"))], undated=["Sample retag"])
    assert "before" not in found
    assert "Sample retag" in found["unavailable"]


def test_a_year_without_rates_gives_no_estimate() -> None:
    assert not estimate(2099, [("2098-05-01", Decimal("10"))])
