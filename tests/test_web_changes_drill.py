# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tests for the web changes, drill-down and search term helpers."""

from __future__ import annotations

from typing import Any, Dict, List

from bittytax.web.changes import (
    events_since,
    figure_changes,
    latest_snapshot,
    local_to_utc,
    year_changes,
)
from bittytax.web.drill import asset_rows, by_asset, by_rule, check_total, rule_of
from bittytax.web.search_terms import matches, terms

SNAPSHOTS: List[Dict[str, Any]] = [
    {
        "tax_year": 2026,
        "status": "done",
        "marked_at": "2026-04-10T10:00:00",
        "figures": {"Gain": "100.00", "Proceeds": "1,000.00"},
    },
    {
        "tax_year": 2026,
        "status": "pending",
        "marked_at": "2026-05-01T10:00:00",
        "figures": {"Gain": "999.00"},
    },
    {
        "tax_year": 2026,
        "status": "done",
        "marked_at": "2026-12-05T12:00:00",
        "figures": {"Gain": "120.00", "Proceeds": "1,200.00"},
    },
]

EVENTS: List[Dict[str, str]] = [
    {"at": "2026-12-04T09:30:00Z", "kind": "import", "summary": "old import", "who": "alice"},
    {"at": "2026-12-05T09:30:00Z", "kind": "import", "summary": "newer import", "who": "bob"},
    {"at": "2026-12-06T18:00:00Z", "kind": "price", "summary": "price update", "who": "carol"},
]

ROWS: List[Dict[str, str]] = [
    {
        "date": "2026-02-01",
        "asset": "BTC",
        "quantity": "0.5",
        "proceeds": "1,000.00",
        "cost": "£900.00",
        "gain": "100.00",
        "matching_rule": "Same day",
    },
    {
        "date": "2026-01-15",
        "asset": "ETH",
        "quantity": "2",
        "proceeds": "2,000",
        "cost": "2,500",
        "gain": "-500",
        "disposal_type": "Section 104 pool",
    },
    {
        "date": "2026-03-01",
        "asset": "BTC",
        "quantity": "0.1",
        "proceeds": "",
        "cost": "",
        "gain": "",
        "disposal_type": "Bed and breakfast",
    },
]


def test_latest_snapshot_prefers_last_done() -> None:
    snap = latest_snapshot(SNAPSHOTS, 2026)
    assert snap is not None
    assert snap["marked_at"] == "2026-12-05T12:00:00"


def test_latest_snapshot_none_for_other_year() -> None:
    assert latest_snapshot(SNAPSHOTS, 2025) is None


def test_figure_changes_reports_difference() -> None:
    before = {"Gain": "100", "Proceeds": "1,000.00"}
    now = {"Gain": "150.5", "Proceeds": "1,000.00", "Notes": "added"}
    assert figure_changes(before, now) == [
        {"figure": "Gain", "before": "100", "now": "150.5", "difference": "50.50"},
        {"figure": "Notes", "before": "", "now": "added", "difference": ""},
    ]


def test_figure_changes_text_compare_when_unparseable() -> None:
    assert figure_changes({"Pool": "n/a"}, {"Pool": "n/b"}) == [
        {"figure": "Pool", "before": "n/a", "now": "n/b", "difference": ""}
    ]


def test_events_since_excludes_earlier_and_orders_newest_first() -> None:
    rows = events_since(EVENTS, "2026-12-05T00:00:00Z")
    assert [row["at"] for row in rows] == ["2026-12-06T18:00:00Z", "2026-12-05T09:30:00Z"]
    assert rows[0]["summary"] == "price update"
    assert rows[0]["who"] == "carol"


def test_events_since_limit() -> None:
    assert len(events_since(EVENTS, "", limit=1)) == 1


def test_local_to_utc_summer_and_winter() -> None:
    assert local_to_utc("2026-07-01T10:00:00") == "2026-07-01T09:00:00Z"
    assert local_to_utc("2026-01-15T10:00:00") == "2026-01-15T10:00:00Z"


def test_year_changes_status_changed() -> None:
    result = year_changes(2026, SNAPSHOTS, {"Gain": "150.00", "Proceeds": "1,200.00"}, EVENTS)
    assert result["status"] == "changed"
    assert result["snapshot"]["marked_at"] == "2026-12-05T12:00:00"
    assert result["figures"][0]["difference"] == "30.00"
    assert [event["at"] for event in result["events"]] == ["2026-12-06T18:00:00Z"]


def test_year_changes_status_unchanged() -> None:
    result = year_changes(2026, SNAPSHOTS, {"Gain": "120.00", "Proceeds": "1,200.00"}, EVENTS)
    assert result["status"] == "unchanged"
    assert not result["figures"]


def test_year_changes_status_no_snapshot() -> None:
    result = year_changes(2025, SNAPSHOTS, {"Gain": "1.00"}, EVENTS)
    assert result["status"] == "no snapshot"
    assert result["snapshot"] is None
    assert not result["figures"]
    assert len(result["events"]) == 3


def test_year_changes_status_not_calculated() -> None:
    result = year_changes(2026, SNAPSHOTS, None, EVENTS)
    assert result["status"] == "not calculated"
    assert not result["figures"]


def test_rule_of() -> None:
    assert rule_of(ROWS[0]) == "Same day"
    assert rule_of(ROWS[1]) == "Section 104 pool"
    assert rule_of({"date": "2026-01-01", "asset": "BTC"}) == "Unknown"


def test_by_asset_sums_and_losses_positive() -> None:
    result = by_asset(ROWS)
    assert [entry["asset"] for entry in result] == ["BTC", "ETH"]
    btc = result[0]
    assert btc["count"] == 2
    assert btc["proceeds"] == "1000.00"
    assert btc["cost"] == "900.00"
    assert btc["gain"] == "100.00"
    assert btc["gains"] == "100.00"
    assert btc["losses"] == "0.00"
    assert btc["rules"] == ["Bed and breakfast", "Same day"]
    eth = result[1]
    assert eth["losses"] == "500.00"
    assert eth["gains"] == "0.00"


def test_asset_rows_sorted_with_rule() -> None:
    rows = asset_rows(ROWS, "BTC")
    assert [row["date"] for row in rows] == ["2026-02-01", "2026-03-01"]
    assert rows[0]["rule"] == "Same day"
    assert rows[1]["rule"] == "Bed and breakfast"


def test_by_rule() -> None:
    result = by_rule(ROWS)
    assert [entry["rule"] for entry in result] == [
        "Bed and breakfast",
        "Same day",
        "Section 104 pool",
    ]
    assert result[1]["gain"] == "100.00"
    assert result[2]["gain"] == "-500.00"


def test_check_total_difference() -> None:
    result = check_total(ROWS, "£-400.00")
    assert result["sum"] == "-400.00"
    assert result["expected"] == "£-400.00"
    assert result["difference"] == "0.00"
    assert check_total(ROWS, "nonsense")["difference"] == ""


def test_terms_keeps_quoted_phrase() -> None:
    assert terms('buy "two words" Now') == ["buy", "two words", "now"]


def test_matches_requires_all_terms() -> None:
    assert matches("Buy BTC two words today", '"two words" btc')
    assert not matches("Buy BTC today", "btc eth")


def test_matches_empty_query() -> None:
    assert matches("anything at all", "")
