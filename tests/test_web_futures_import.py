# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tests for the futures CSV importer (made-up data only)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from bittytax.web.errors import DeskError
from bittytax.web.futures_import import main, parse, to_adjustment


def _aster_csv() -> str:
    return (
        "time,type,asset,amount,transaction id,symbol\n"
        "2025-06-30 23:30:00,realized_pnl,USDC,10.5,tx1,BTC-PERP\n"
        "2025-01-15 23:30:00,funding_fee,USDC,-1.25,tx2,ETH-PERP\n"
        "2025-03,realized_pnl,USDC,5,tx3,BTC-PERP\n"
        "2025-03-31,realized_pnl,USDC,7,tx4,BTC-PERP\n"
        "2025-06-30 23:30:00,realized_pnl,USDC,10.5,tx1,BTC-PERP\n"
        "2025-06-30 12:00:00,transfer,USDC,100,tx5,BTC-PERP\n"
        "2025-06-30 12:00:00,mystery,USDC,1,tx6,BTC-PERP\n"
    )


def _pacifica_csv() -> str:
    return (
        "timestamp,event,asset,pnl,id,market\n"
        "1751326200000,trade,USDC,3.0,p1,SOL-PERP\n"
        "1751326200000,trade,USDC,3.0,p1,SOL-PERP\n"
        "2025-01-15T23:30:00Z,funding,USDC,-0.5,p2,SOL-PERP\n"
    )


def _variational_csv() -> str:
    return (
        "timestamp,type,asset,amount,id,instrument\n"
        "2025-06-30T23:30:00+00:00,commission,USDC,0.75,v1,BTC\n"
        "2025-01-15 23:30,fee,USDC,0.25,v2,ETH\n"
    )


def test_aster_dates_and_issues() -> None:
    parsed = parse("aster", _aster_csv())
    dates = {row["txid"]: row["date"] for row in parsed["rows"]}
    assert dates["tx1"] == "2025-07-01"
    assert dates["tx2"] == "2025-01-15"
    assert parsed["duplicates"] == 1
    assert parsed["skipped"] == 1
    assert parsed["unknown_kind"] == [{"row": 7, "kind": "mystery"}]
    reasons = {entry["row"] for entry in parsed["needs_date"]}
    assert reasons == {3, 4}


def test_pacifica_epoch_millis_and_dedupe() -> None:
    parsed = parse("pacifica", _pacifica_csv())
    assert len(parsed["rows"]) == 2
    assert parsed["duplicates"] == 1
    first = parsed["rows"][0]
    assert first["time_utc"].startswith("2025-06-30T23:30:00")
    assert first["date"] == "2025-07-01"
    assert parsed["rows"][1]["date"] == "2025-01-15"


def test_variational_kinds() -> None:
    parsed = parse("variational", _variational_csv())
    kinds = {row["txid"]: row["kind"] for row in parsed["rows"]}
    assert kinds == {"v1": "commission", "v2": "commission"}
    assert parsed["rows"][0]["date"] == "2025-07-01"
    assert parsed["rows"][1]["date"] == "2025-01-15"


def test_unknown_venue() -> None:
    with pytest.raises(DeskError) as excinfo:
        parse("nowhere", "a,b\n1,2\n")
    assert "aster" in str(excinfo.value)


def test_missing_amount_column() -> None:
    text = "time,type,transaction id\n2025-01-15 12:00:00,pnl,tx1\n"
    with pytest.raises(DeskError) as excinfo:
        parse("aster", text)
    assert "Confirm the headers" in str(excinfo.value)


def test_bad_amount() -> None:
    text = "time,type,amount,transaction id\n2025-01-15 12:00:00,pnl,abc,tx1\n"
    parsed = parse("aster", text)
    assert parsed["bad_amount"] == [{"row": 1}]
    assert not parsed["rows"]


def test_no_id_counted() -> None:
    text = "time,type,amount\n2025-01-15 12:00:00,pnl,1\n"
    parsed = parse("aster", text)
    assert parsed["no_id"] == 1
    assert len(parsed["rows"]) == 1


def test_to_adjustment_sums_and_requires_tiles() -> None:
    parsed = parse("aster", _aster_csv())
    adjustment = to_adjustment(parsed, "Futures", ["futures"], "aster.csv")
    total = sum((Decimal(row["usd"]) for row in adjustment["rows"]), Decimal(0))
    assert total == Decimal(adjustment["usd"])
    assert adjustment["draft"] is True
    assert adjustment["rows"] == sorted(adjustment["rows"], key=lambda r: r["date"])

    with pytest.raises(DeskError):
        to_adjustment(parsed, "Futures", [], "aster.csv")


def test_main_refuses_live_file(tmp_path: Path) -> None:
    csv_path = tmp_path / "aster.csv"
    csv_path.write_text(_aster_csv(), encoding="utf-8")
    out = tmp_path / "adjustments.json"
    code = main(
        [
            "aster",
            str(csv_path),
            "--label",
            "Futures",
            "--tiles",
            "futures",
            "--out",
            str(out),
        ]
    )
    assert code == 2
    assert not out.exists()


def test_main_returns_one_on_needs_date(tmp_path: Path) -> None:
    csv_path = tmp_path / "aster.csv"
    csv_path.write_text(_aster_csv(), encoding="utf-8")
    out = tmp_path / "draft.json"
    code = main(
        [
            "aster",
            str(csv_path),
            "--label",
            "Futures",
            "--tiles",
            "futures",
            "--out",
            str(out),
        ]
    )
    assert code == 1
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["adjustment"]["draft"] is True
    assert payload["needs_date"]
    assert "counts" in payload


def test_draft_passes_the_mirror_row_sum_check() -> None:
    # pylint: disable=import-outside-toplevel
    from bittytax.web.koinly_mirror import rows_problem

    text = "time,type,amount,transaction id\n2025-05-01 10:00:00,REALIZED_PNL,10.5,a\n"
    text += "2025-05-01 12:00:00,FUNDING_FEE,-0.25,b\n2025-05-02 09:00:00,COMMISSION,-1,c\n"
    item = to_adjustment(parse("aster", text), "Sample", ["capital_gains"], "made up")
    assert item["rows"] == [
        {"date": "2025-05-01", "usd": "10.25"},
        {"date": "2025-05-02", "usd": "-1"},
    ]
    assert not rows_problem([item])
