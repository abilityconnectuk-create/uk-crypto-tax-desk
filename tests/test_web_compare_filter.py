# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Filters for the Koinly comparison page."""

from __future__ import annotations

from typing import Any, Dict, List

from bittytax.web.reports_http import compare_url, filter_sections, normalise_show


def _row(row_id: str, status: str, reason: str = "", accepted: bool = False) -> Dict[str, Any]:
    return {
        "id": row_id,
        "status": status,
        "reason": reason,
        "accepted": accepted,
    }


def _board() -> Dict[str, Any]:
    gains = [
        _row("g1", "matched"),
        _row("g2", "difference"),
        _row("g3", "difference", reason="Fee treated differently"),
        _row("g4", "desk-only", accepted=True),
        _row("g5", "koinly-only"),
    ]
    income = [_row("i1", "matched"), _row("i2", "matched")]
    totals = [_row("box1", "matched"), _row("box2", "difference")]
    return {
        "totals": totals,
        "sections": [
            {"title": "Capital gains", "rows": gains},
            {"title": "Income", "rows": income},
        ],
    }


def _ids(section: Any) -> List[str]:
    return [row["id"] for row in section.rows]


def test_all_shows_every_row() -> None:
    gains, income = filter_sections(_board(), "all")
    assert _ids(gains) == ["g1", "g2", "g3", "g4", "g5"]
    assert _ids(income) == ["i1", "i2"]


def test_default_is_all() -> None:
    assert normalise_show("") == "all"
    assert normalise_show(None) == "all"
    gains, _income = filter_sections(_board(), "")
    assert len(gains.rows) == 5


def test_unknown_show_falls_back_to_all() -> None:
    assert normalise_show("everything") == "all"
    gains, income = filter_sections(_board(), "everything")
    assert len(gains.rows) == 5
    assert len(income.rows) == 2


def test_unmatched_hides_matched_rows() -> None:
    gains, income = filter_sections(_board(), "unmatched")
    assert _ids(gains) == ["g2", "g3", "g4", "g5"]
    assert income.rows == []


def test_unexplained_keeps_only_blocking_rows() -> None:
    gains, income = filter_sections(_board(), "unexplained")
    assert _ids(gains) == ["g2", "g5"]
    assert income.rows == []


def test_counts_use_unfiltered_section() -> None:
    for show in ("all", "unmatched", "unexplained"):
        gains, income = filter_sections(_board(), show)
        assert gains.heading == "Capital gains (4 unmatched of 5)"
        assert income.heading == "Income (0 unmatched of 2)"


def test_totals_are_not_filtered() -> None:
    board = _board()
    filter_sections(board, "unexplained")
    assert [row["id"] for row in board["totals"]] == ["box1", "box2"]


def test_board_is_not_mutated() -> None:
    board = _board()
    filter_sections(board, "unmatched")
    assert len(board["sections"][0]["rows"]) == 5


def test_no_board_gives_no_sections() -> None:
    assert not filter_sections(None, "unmatched")


def test_compare_url_keeps_show() -> None:
    assert compare_url(2026) == "/reports/compare?tax_year=2026"
    assert compare_url(2026, "unmatched") == "/reports/compare?tax_year=2026&show=unmatched"
    assert compare_url(2026, "bogus") == "/reports/compare?tax_year=2026"
