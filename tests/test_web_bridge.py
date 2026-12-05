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
from bittytax.web.bridge_config import lines_for
from bittytax.web.report_files import tile_gifts
from bittytax.web.rules import load_rules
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
        {
            "type": "_Needs-Review",
            "sell_asset": "SAMPLE",
            "sell_quantity": "4",
            "sell_value": "90.00",
            "note": "Koinly tag: Swap",
            "date": "2025-07-08",
            "id": "r1",
        },
        {
            "type": "_Needs-Review",
            "sell_asset": "OTHER",
            "sell_quantity": "7",
            "sell_value": "0",
            "note": "",
            "date": "2025-07-09",
            "id": "r2",
        },
        {
            "type": "_Needs-Review",
            "sell_asset": "SAMPLE",
            "sell_quantity": "2",
            "sell_value": "40.00",
            "note": "",
            "tag": "Sample tag",
            "date": "2025-07-10",
            "id": "r3",
        },
        {
            "type": "_Needs-Review",
            "sell_asset": "OTHER",
            "sell_quantity": "1",
            "sell_value": "30.00",
            "note": "",
            "date": "2026-04-05",
            "timestamp": "2026-04-05T23:30:00 UTC",
            "id": "r4",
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
            },
            "d-stakes": {
                "effects": {"income": "-5.00", "capital_gains": "3.00"},
                "status": "confirmed: false",
                "who": "Tilly",
                "source": "sample",
            },
            "d-cookie-lockups": {
                "effects": {"capital_gains": "2.00", "income": "1.00"},
                "status": "confirmed: false",
                "who": "Tilly",
                "source": "sample",
            },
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


def test_section_c_shows_both_sets_and_why_they_differ(tmp_path: Path, sample: None) -> None:
    del sample
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    primary = _line(model, "c-primary")
    queue = _line(model, "c-queue")
    assert primary["title"] == "Rows with no confirmed tag and a value"
    assert queue["title"] == "Needs-your-tag queue"
    assert primary["count"] == "2"
    assert primary["value"] == "\u00a3130.00"
    assert [row["asset"] for row in primary["rows"]] == ["SAMPLE", "SAMPLE"]
    assert primary["rows"][0]["cause"] == "Koinly tag: Swap"
    assert "OTHER" not in [row["asset"] for row in primary["rows"]]
    assert model["review"]["zero_count"] == "1"
    assert model["review"]["run_equivalent"] == "3"
    assert queue["count"] == "5"
    assert queue["value"] == "\u00a3245.00"
    assert queue["rows"] == []
    assert primary["effect"] == queue["effect"] == "\u2014"
    difference = model["review"]["difference"]
    assert difference.startswith("Primary minus queue: -3 rows.")
    assert "1 primary row(s) are not in the queue" in difference
    assert "2 queue row(s) are untagged Withdrawal rows" in difference
    assert "2 queue row(s) have no value or fall on the other side" in difference


def test_no_difference_line_when_the_sets_match() -> None:
    rows = [
        {
            "type": "_Needs-Review",
            "sell_asset": "SAMPLE",
            "sell_value": "5.00",
            "timestamp": "2025-07-01T10:00:00 UTC",
            "id": "x1",
        }
    ]
    split = bridge.review_split(rows, rows, set(), 2026)
    assert len(split["primary"]) == len(split["queue"]) == 1
    assert split["difference"] == ""


def test_notes_file_overrides_wording_but_not_the_verdict(tmp_path: Path, sample: None) -> None:
    del sample
    before = _line(bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD), "b-alt")
    assert before["detail"] == "Differences in how the desk and Koinly price ALT."
    assert before["refs"] == []
    ref = (
        "CRYPTO22150 for the swap as an exchange at market value;"
        " no manual page for valuation yet"
    )
    notes = {
        "2025-26": {
            "b-alt": {
                "text": "Made-up sample wording.",
                "hmrc_ref": ref,
                "status": "confirmed: false",
                "who": "Sample person",
                "verdict": "ignored",
            }
        },
        "d-eesee": {"text": "Applies to every year."},
    }
    (tmp_path / "bridge-notes.json").write_text(json.dumps(notes), encoding="utf-8")
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    line = _line(model, "b-alt")
    assert line["detail"] == "Made-up sample wording."
    assert line["refs"] == [ref]
    assert line["status"] == "confirmed: false"
    assert line["who"] == "Sample person"
    assert line["verdict"] == ""
    assert _line(model, "d-eesee")["detail"] == "Applies to every year."
    assert not model["problems"]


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
    assert _line(model, "e-futures")["status"] == "Mark to decide"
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
    assert model["remainder"]["ready"] is True
    assert model["remainder"]["rows"][0]["value"] == "\u00a340.00"
    assert model["remainder"]["effects"]["lines"] == []
    (tmp_path / "bridge-whatif.json").write_text(json.dumps(_whatif()), encoding="utf-8")
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    assert _line(model, "d-lp")["effect"] == "Capital gains: -\u00a312.00"
    assert _line(model, "d-stakes")["effect"] == "Capital gains: \u00a33.00; Income: -\u00a35.00"
    remainder = model["remainder"]
    assert remainder["rows"][0]["value"] == "\u00a340.00"
    assert remainder["pending"] >= 1
    effects = remainder["effects"]
    assert [line["title"] for line in effects["lines"]] == [
        _line(model, "d-stakes")["title"],
        "Cookie lock-ups outside the campaign",
        _line(model, "d-lp")["title"],
    ]
    lockups = _line(model, "d-cookie-lockups")
    assert lockups["section"] == "D"
    assert lockups["effect"] == "Capital gains: \u00a32.00; Income: \u00a31.00"
    assert lockups["status"] == "confirmed: false"
    assert effects["sum"][:2] == ["-\u00a37.00", "-\u00a34.00"]
    capital, income = effects["ruled"][:2]
    assert (capital["value"], capital["remainder"], capital["sum"]) == (
        "\u00a347.00",
        "\u00a340.00",
        "-\u00a37.00",
    )
    assert income["value"] == "\u00a34.00"


def test_futures_venues_line_shows_parts_and_counts_once_in_other_gains(
    tmp_path: Path, sample: None
) -> None:
    del sample
    (tmp_path / "bridge-reference.json").write_text(json.dumps(_reference()), encoding="utf-8")
    whatif = {
        "2025-26": {
            "e-futures-venues": {
                "effects": {"other_gains": "-6.00"},
                "parts": [
                    {"label": "Venue A", "effect_gbp": "-10.00"},
                    {"label": "Venue B", "effect_gbp": "4.00"},
                    {"label": "Broken", "effect_gbp": "x"},
                ],
                "status": "confirmed: false",
                "who": "Tilly",
                "source": "sample",
            }
        }
    }
    (tmp_path / "bridge-whatif.json").write_text(json.dumps(whatif), encoding="utf-8")
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    line = _line(model, "e-futures-venues")
    assert line["section"] == "E"
    assert line["effect"] == "Other gains (futures, derivatives etc): -\u00a36.00"
    assert line["parts"] == [
        {"label": "Venue A", "value": "-\u00a310.00"},
        {"label": "Venue B", "value": "\u00a34.00"},
    ]
    assert _line(model, "e-futures")["effect"] == "\u00a3 effect: not yet run"
    effects = model["remainder"]["effects"]
    assert effects["sum"] == ["\u00a30.00", "\u00a30.00", "\u00a30.00", "-\u00a36.00", "\u00a30.00"]
    other = effects["ruled"][3]
    assert other["remainder"] == "\u00a30.00"
    assert other["value"] == "\u00a36.00"


def test_legacy_single_effect_without_a_tile_is_listed_but_not_summed() -> None:
    assert bridge.effects_of({"effect_gbp": "-2.50"}) == {"": bridge.Decimal("-2.50")}
    assert bridge.effects_of({"effect_gbp": "1", "tile": "income"}) == {
        "income": bridge.Decimal("1")
    }
    assert bridge.effects_of({"effects": {"income": "x", "nonsense": "4"}}) == {}
    line = {"title": "Sample", "effect_map": {"": bridge.Decimal("-2.50")}}
    block = bridge.effects_block([line], {"capital_gains": bridge.Decimal("10")})
    assert block["unassigned"] == "-\u00a32.50"
    assert block["sum"][0] == "\u00a30.00"


def test_costs_difference_is_split_by_the_three_fee_sublines(tmp_path: Path, sample: None) -> None:
    del sample
    (tmp_path / "bridge-reference.json").write_text(json.dumps(_reference()), encoding="utf-8")
    model = bridge.bridge_model(SimpleNamespace(root=tmp_path), _PERIOD)
    assert [part["title"] for part in model["cost_parts"]] == [
        "Fees on disposals",
        "Network fees on transfers",
        "Income and futures expenses",
    ]
    assert model["cost_parts"][0]["desk"] == "\u00a31.00"
    costs = model["remainder"]["rows"][2]
    assert costs["value"] == "\u00a37.00"
    split = model["remainder"]["costs_split"]
    assert split[0]["without"] == "\u00a38.00"
    assert split[1]["without"] == "\u00a37.00"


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
    assert "Rows with no confirmed tag and a value" in bare
    assert "Needs-your-tag queue" in bare
    assert "Primary minus queue: -3 rows." in bare
    assert "with them the count is 3" in bare
    assert "<form" not in bare.split('<main id="content">')[1].split("</main>")[0]
    assert "US$100.00" in loaded
    assert "indicative, not tax" in loaded
    assert "-\u00a312.00" in loaded
    assert "Effect of rulings, live desk to ruled desk" in loaded
    assert "Improvements on Koinly, for Mark to decide:" in loaded
    assert "Koinly minus ruled desk" in loaded
    assert "Remainder without it" in loaded
    assert 'href="/reports/bridge?tax_year=2026"' in reports


def test_box_17_improvement_line_is_for_the_mirror_years_only() -> None:
    for year in (2025, 2026):
        ids = [line["id"] for line in lines_for(year)]
        assert "d-other-gains-box-17" in ids
    assert "d-other-gains-box-17" not in [line["id"] for line in lines_for(2027)]
    found = next(line for line in lines_for(2025) if line["id"] == "d-other-gains-box-17")
    assert "SA100 box 17" in found["detail"]
    assert found["status"] == "Decided by Mark, 5 Dec 2026: keep Koinly"
    assert found["who"] == "Mark"
    assert "Mark to decide" not in found["status"]


def test_box_17_decision_recorded_for_the_mirror_years_only() -> None:
    for year in (2025, 2026):
        futures = (load_rules(year) or {})["desk_review"]["futures"]
        decision = futures["koinly_basis_decision"]
        assert decision["decided_by"] == "Mark"
        assert decision["decided"].startswith("2026-12-05 08:59")
        assert "Follow Koinly" in decision["words"]
    later = (load_rules(2027) or {})["desk_review"]["futures"]
    assert "koinly_basis_decision" not in later


def test_buyback_line_is_decided_for_the_mirror_years_only() -> None:
    for year in (2025, 2026):
        found = next(line for line in lines_for(year) if line["id"] == "d-buyback-cost-rate")
        assert found["status"] == "Decided by Mark, 5 Dec 2026: applied"
        decision = (load_rules(year) or {})["desk_review"]["buyback_cost_rate"]
        assert decision["decided_by"] == "Mark"
        assert decision["decided"].startswith("2026-12-05 09:00")
        assert "buy-back date rate" in decision["words"]
    assert "d-buyback-cost-rate" not in [line["id"] for line in lines_for(2027)]
    assert "buyback_cost_rate" not in (load_rules(2027) or {})["desk_review"]
