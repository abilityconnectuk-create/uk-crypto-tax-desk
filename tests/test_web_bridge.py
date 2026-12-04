# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""The desk-to-Koinly bridge page. Made-up sample data only."""

from __future__ import annotations

import json
import threading
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List
from urllib.request import urlopen

import pytest

from bittytax.web import bridge
from bittytax.web.report_files import tile_gifts
from bittytax.web.server import bind_server

_PERIOD = {"kind": "tax", "year": 2026, "start": date(2025, 4, 6), "end": date(2026, 4, 5)}


def _rows() -> List[Dict[str, str]]:
    base = {"wallet": "Sample", "timestamp": "2025-07-01T10:00:00"}
    rows = [
        {
            "type": "Gift-Received",
            "buy_asset": "SAMPLE-LP",
            "buy_quantity": "2",
            "buy_value": "300.00",
            "note": "Koinly tag: Liquidity in",
            "date": "2025-07-01",
        },
        {
            "type": "Gift-Received",
            "buy_asset": "SAMPLE-LP",
            "buy_quantity": "1",
            "buy_value": "200.00",
            "note": "Koinly tag: Liquidity in",
            "date": "2025-07-02",
        },
        {
            "type": "Spend",
            "sell_asset": "SAMPLE",
            "sell_quantity": "5",
            "sell_value": "120.00",
            "note": "Koinly tag: Liquidity out",
            "date": "2025-07-03",
        },
        {
            "type": "Gift-Received",
            "buy_asset": "DUST",
            "buy_quantity": "9",
            "buy_value": "0",
            "note": "",
            "date": "2025-07-04",
        },
        {
            "type": "Withdrawal",
            "sell_asset": "SAMPLE",
            "sell_quantity": "1",
            "sell_value": "50.00",
            "note": "",
            "date": "2025-07-05",
            "id": "w1",
        },
        {
            "type": "Withdrawal",
            "sell_asset": "OTHER",
            "sell_quantity": "3",
            "sell_value": "75.00",
            "note": "Koinly tag: Reward",
            "date": "2025-07-06",
            "id": "w2",
        },
        {
            "type": "Gift-Sent",
            "sell_asset": "SAMPLE",
            "sell_quantity": "1",
            "sell_value": "10.00",
            "note": "",
            "date": "2025-07-07",
        },
    ]
    return [{**base, **row} for row in rows]


def _bundle() -> Dict[str, Any]:
    return {
        "start": _PERIOD["start"],
        "end": _PERIOD["end"],
        "year": 2026,
        "disposals": [
            {
                "date_iso": "2025-08-01",
                "asset": "SAMPLE",
                "gain": "40",
                "cost": "60",
                "fees": "1.00",
                "proceeds": "101",
            }
        ],
        "income_rows": [],
        "rows": _rows(),
        "pools": {},
        "all_rows": [],
    }


@pytest.fixture(name="sample")
def _sample(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bridge, "load_bundle", lambda *args, **kwargs: _bundle())
    monkeypatch.setattr(bridge, "paired_ids", lambda desk: set())


def _reference() -> Dict[str, Any]:
    return {
        "2025-26": {
            "koinly_usd": {
                "capital_gains": "100.00",
                "income": "0",
                "costs": "10.00",
                "other_gains": "0",
                "gifts": "0",
            },
            "net_usd": "100.00",
            "gbp_per_usd": "0.80",
            "rate_label": "sample rate",
        }
    }


def _whatif() -> Dict[str, Any]:
    return {
        "2025-26": {
            "d-lp": {
                "effect_gbp": "-12.00",
                "tile": "capital_gains",
                "row_count": 3,
                "status": "confirmed: false",
                "who": "Tilly",
                "source": "sample",
            }
        }
    }


def _line(model: Dict[str, Any], line_id: str) -> Dict[str, Any]:
    for section in model["sections"]:
        for line in section["lines"]:
            if line["id"] == line_id:
                return line
    raise AssertionError(line_id)


def test_year_labels_parse_both_ways() -> None:
    assert bridge.parse_year("2025-26") == 2026
    assert bridge.parse_year("2026") == 2026
    assert bridge.parse_year("2025-27") is None
    assert bridge.year_label(2026) == "2025-26"


def test_lp_rows_are_listed_by_direction_and_type_but_not_in_the_gifts_tile(
    tmp_path: Path, sample: None
) -> None:
    del sample
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    lp = _line(model, "d-lp")
    assert lp["count"] == "3"
    assert lp["refs"] == ["CRYPTO22150"]
    assert lp["groups"] == [
        {
            "direction": "Liquidity in",
            "type": "Gift-Received",
            "count": "2",
            "value": "\u00a3500.00",
        },
        {"direction": "Liquidity out", "type": "Spend", "count": "1", "value": "\u00a3120.00"},
    ]
    assert [row["quantity"] for row in lp["rows"]] == ["2", "1", "5"]
    gifts = tile_gifts(_bundle())
    assert gifts["total"] == "10.00"
    assert all(row["asset"] != "SAMPLE-LP" for row in gifts["rows"])
    assert _line(model, "d-zero-gift-received")["count"] == "1"
    assert _line(model, "d-zero-gift-received")["effect"] == "\u2014"


def test_untagged_rows_are_count_and_value_only(tmp_path: Path, sample: None) -> None:
    del sample
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    untagged = _line(model, "c-untagged")
    assert untagged["count"] == "2"
    assert untagged["value"] == "\u00a3125.00"
    assert [row["asset"] for row in untagged["rows"]] == ["OTHER", "SAMPLE"]
    assert untagged["rows"][0]["cause"] == "Koinly tag: Reward"
    assert untagged["rows"][1]["cause"] == "Imported as Withdrawal, not paired with a deposit"
    assert untagged["effect"] == "\u2014"


def test_without_the_optional_files_nothing_is_invented(tmp_path: Path, sample: None) -> None:
    del sample
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    assert not model["reference"]["loaded"]
    assert model["remainder"]["ready"] is False
    assert model["remainder"]["text"] == "cannot be calculated yet"
    assert all(row["koinly_usd"] == "" for row in model["tiles"])
    assert _line(model, "d-lp")["effect"] == "\u00a3 effect: not yet run"
    assert _line(model, "d-lp")["status"] == "confirmed: false"
    assert _line(model, "d-lp")["who"] == "Tilly"
    assert _line(model, "e-futures")["status"] == "accountant to confirm"
    assert all(line["verdict"] == "" for s in model["sections"] for line in s["lines"])
    assert _line(model, "d-eesee")["refs"] == []


def test_with_the_files_koinly_is_dollars_plus_one_indicative_rate(
    tmp_path: Path, sample: None
) -> None:
    del sample
    (tmp_path / "bridge-reference.json").write_text(json.dumps(_reference()), encoding="utf-8")
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    capital = model["tiles"][0]
    assert capital["desk"] == "\u00a340.00"
    assert capital["koinly_usd"] == "US$100.00"
    assert capital["koinly_gbp"] == "\u00a380.00"
    assert capital["difference"] == "\u00a340.00"
    assert model["remainder"]["text"] == "cannot be calculated yet"
    (tmp_path / "bridge-whatif.json").write_text(json.dumps(_whatif()), encoding="utf-8")
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    assert _line(model, "d-lp")["effect"] == "-\u00a312.00"
    assert model["remainder"]["ready"] is True
    assert model["remainder"]["rows"][0]["value"] == "\u00a352.00"
    assert model["remainder"]["pending"] >= 1


def _get(url: str) -> str:
    with urlopen(url, timeout=120) as response:
        return response.read().decode("utf-8")


def test_the_page_renders_with_and_without_the_files(tmp_path: Path, sample: None) -> None:
    del sample
    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{int(httpd.server_address[1])}"
    try:
        bare = _get(base + "/reports/bridge?year=2025-26")
        (tmp_path / "bridge-reference.json").write_text(json.dumps(_reference()), encoding="utf-8")
        (tmp_path / "bridge-whatif.json").write_text(json.dumps(_whatif()), encoding="utf-8")
        loaded = _get(base + "/reports/bridge?tax_year=2026")
        reports = _get(base + "/reports?tax_year=2026")
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
    assert "Reconcile with Koinly" in bare
    assert "Koinly reference not loaded" in bare
    assert "US$" not in bare
    assert "cannot be calculated yet" in bare
    assert "LP add/remove, CRYPTO22150" in bare
    assert "Liquidity in, typed Gift-Received: 2 rows, \u00a3500.00" in bare
    assert '<td class="br-verdict"></td>' in bare
    assert "<form" not in bare.split('<main id="content">')[1].split("</main>")[0]
    assert "US$100.00" in loaded
    assert "indicative, not tax" in loaded
    assert "-\u00a312.00" in loaded
    assert 'href="/reports/bridge?tax_year=2026"' in reports
