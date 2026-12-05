"""Tests for :class:`bittytax.web.row_index.RowIndex`."""

import random
from typing import Any, Dict, List, Optional, Set, Tuple

from bittytax.web.health import _first_match
from bittytax.web.row_index import RowIndex


def _make_rows(
    rng: random.Random,
) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    """Generate 300 made-up rows over 10 days with 6 assets and mixed types."""
    days = [f"2024-01-{number:02d}" for number in range(1, 11)]
    asset_pool = ["BTC", "ETH", "ADA", "SOL", "XRP", "GBP"]
    type_pool = ["Buy", "Sell", "Deposit", "Withdrawal", "Fee", ""]
    rows = []
    for _ in range(300):
        day = rng.choice(days)
        row = {}  # type: Dict[str, Any]
        if rng.random() < 0.9:
            row["date"] = day
        if rng.random() < 0.9:
            # Sometimes the timestamp day differs from the date day.
            timestamp_day = day if rng.random() < 0.7 else rng.choice(days)
            row["timestamp"] = f"{timestamp_day}T{rng.randrange(24):02d}:{rng.randrange(60):02d}"
        if rng.random() < 0.9:
            row["type"] = rng.choice(type_pool)
        if rng.random() < 0.5:
            row["assets"] = rng.sample(asset_pool, rng.randrange(3))
        for field in ("buy_asset", "sell_asset", "fee_asset"):
            roll = rng.random()
            if roll < 0.6:
                row[field] = rng.choice(asset_pool)
            elif roll < 0.75:
                row[field] = ""
        rows.append(row)
    return rows, days, asset_pool


def test_first_in_order_wins() -> None:
    """The earliest matching row in the original order is returned."""
    rows = [
        {"date": "2024-01-05", "type": "Buy", "buy_asset": "BTC"},
        {
            "date": "2024-01-05",
            "timestamp": "2024-01-05T10:00:00",
            "type": "Buy",
            "buy_asset": "BTC",
        },
        {"timestamp": "2024-01-05T12:00:00", "buy_asset": "ETH"},
    ]
    index = RowIndex(rows)
    assert index.first_match("2024-01-05", "BTC") is rows[0]
    assert index.first_match("2024-01-05", "ETH") is rows[2]
    assert index.first_match("2024-01-05", "") is rows[0]
    assert index.first_match("2024-01-05", "") is _first_match(rows, "2024-01-05", "")


def test_date_and_timestamp_days_are_indexed_separately() -> None:
    """A row is found via its date day and via its timestamp day."""
    rows: List[Dict[str, Any]] = [
        {
            "date": "2024-01-04",
            "timestamp": "2024-01-06T09:00:00",
            "type": "Deposit",
            "assets": ["ETH"],
        },
        {
            "timestamp": "2024-01-06T15:00:00",
            "type": "Withdrawal",
            "sell_asset": "ETH",
        },
    ]
    index = RowIndex(rows)
    assert index.first_match("2024-01-04", "ETH") is rows[0]
    assert index.first_match("2024-01-06", "ETH") is rows[0]
    assert index.first_match("2024-01-06", "ETH", {"Withdrawal"}) is rows[1]
    assert index.first_match("2024-01-06", "ETH", {"Withdrawal"}) is _first_match(
        rows, "2024-01-06", "ETH", {"Withdrawal"}
    )


def test_randomised_equivalence() -> None:
    """RowIndex.first_match returns exactly what _first_match returns."""
    rng = random.Random(7)
    rows, days, asset_pool = _make_rows(rng)
    whens = ["", "2024-01", "2024", "2024-01-0"] + days + [day + "T12:00" for day in days]
    queries = [
        ("", "", None),
        ("2024-01", "", None),
        (days[4], "", None),
        (days[4], "", {"Withdrawal"}),
        (days[4] + "T12:00", "", None),
    ]  # type: List[Tuple[str, str, Optional[Set[str]]]]
    while len(queries) < 500:
        queries.append(
            (
                rng.choice(whens),
                rng.choice(asset_pool + ["", "XYZ"]),
                rng.choice([None, {"Withdrawal"}, {"Buy", "Deposit"}]),
            )
        )
    for when, asset, types in queries:
        assert RowIndex(rows).first_match(when, asset, types) is _first_match(
            rows, when, asset, types
        )
