# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tests for SA108 Real Time Transaction and loss box inputs. Made-up numbers throughout."""

import os
import stat
from pathlib import Path

import pytest

from bittytax.web import box_inputs
from bittytax.web.box_inputs import loss_boxes, rtt_boxes, save_rtt
from bittytax.web.errors import DeskError
from bittytax.web.losses import save_claim, save_opening


@pytest.fixture
def decided(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fake rules confirming loss carry-forward, with a £3,000 allowance."""
    monkeypatch.setattr(
        box_inputs, "load_rules", lambda year: {"loss_carry_forward": {"confirmed": True}}
    )
    monkeypatch.setattr(
        box_inputs, "parameter", lambda year, name: "3000" if name == "annual_exempt_amount" else ""
    )


def test_rtt_no_entry(tmp_path: Path) -> None:
    boxes = rtt_boxes(tmp_path, 2027)
    assert boxes["13.7"]["value"] == ""
    assert boxes["13.8"]["value"] == ""
    assert "Awaiting Mark's entry" in boxes["13.7"]["note"]


def test_rtt_filed_no(tmp_path: Path) -> None:
    save_rtt(tmp_path, "2027", "no")
    boxes = rtt_boxes(tmp_path, 2027)
    assert boxes["13.7"]["value"] == ""
    assert boxes["13.8"]["value"] == ""
    assert boxes["13.7"]["note"] == "No Real Time Transaction return filed (entered by Mark)."


def test_rtt_filed_yes(tmp_path: Path) -> None:
    save_rtt(tmp_path, "2027", "yes", "-120.5", "")
    boxes = rtt_boxes(tmp_path, 2027)
    assert boxes["13.7"]["value"] == "-120.50"
    assert boxes["13.8"]["value"] == "0.00"
    assert boxes["13.8"]["note"] == "From the Real Time Transaction return Mark entered."


def test_rtt_invalid_filed(tmp_path: Path) -> None:
    with pytest.raises(DeskError):
        save_rtt(tmp_path, "2027", "maybe")


def test_rtt_keeps_other_year(tmp_path: Path) -> None:
    save_rtt(tmp_path, "2026", "yes", "80", "16")
    save_rtt(tmp_path, "2027", "no")
    assert rtt_boxes(tmp_path, 2026)["13.7"]["value"] == "80.00"
    assert rtt_boxes(tmp_path, 2027)["13.7"]["value"] == ""


@pytest.mark.skipif(os.name == "nt", reason="POSIX file permissions")
def test_rtt_file_mode(tmp_path: Path) -> None:
    save_rtt(tmp_path, "2027", "no")
    mode = stat.S_IMODE(os.stat(tmp_path / "rtt-returns.json").st_mode)
    assert mode == 0o600


def test_loss_not_decided(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(box_inputs, "load_rules", lambda year: {})
    boxes = loss_boxes(tmp_path, 2027, "5000", "500")
    assert boxes["45"]["value"] == ""
    assert boxes["47"]["value"] == ""
    assert "Awaiting Mark's decision" in boxes["45"]["note"]


@pytest.mark.usefixtures("decided")
def test_loss_awaiting_claim(tmp_path: Path) -> None:
    save_opening(tmp_path, "2027", "989")
    boxes = loss_boxes(tmp_path, 2027, "5000", "500")
    assert boxes["45"]["value"] == ""
    assert boxes["47"]["value"] == ""
    assert "2025-26" in boxes["45"]["note"]
    assert "Awaiting the loss claim" in boxes["45"]["note"]


@pytest.mark.usefixtures("decided")
def test_loss_claimed(tmp_path: Path) -> None:
    save_opening(tmp_path, "2027", "989")
    save_claim(tmp_path, "2026", "claimed")
    boxes = loss_boxes(tmp_path, 2027, "5000", "500")
    assert boxes["45"]["value"] == "989.00"
    assert boxes["47"]["value"] == "0.00"
    assert boxes["45"]["note"] == "From the loss ledger and Mark's confirmed decision."


@pytest.mark.usefixtures("decided")
def test_loss_year_no_brought(tmp_path: Path) -> None:
    boxes = loss_boxes(tmp_path, 2027, "0", "700")
    assert boxes["45"]["value"] == "0.00"
    assert boxes["47"]["value"] == "700.00"


@pytest.mark.usefixtures("decided")
def test_loss_bad_numbers_treated_as_zero(tmp_path: Path) -> None:
    boxes = loss_boxes(tmp_path, 2027, "not a number", "700")
    assert boxes["45"]["value"] == "0.00"
    assert boxes["47"]["value"] == "700.00"


def test_engine_year_boxes_wait_for_mark(tmp_path: Path) -> None:
    from bittytax.web.sa108 import sa108_view  # pylint: disable=import-outside-toplevel

    view = sa108_view(
        {"summary": {}, "disposals": []},
        2027,
        {"brought_used": "5.00", "carried": "7.00"},
        root=tmp_path,
    )
    assert view is not None
    boxes = {box["box"]: box for box in view["boxes"]}
    assert boxes["45"]["value"] == "" and "Awaiting Mark's decision" in boxes["45"]["note"]
    assert boxes["47"]["value"] == ""
    assert "Awaiting Mark's entry" in boxes["13.7"]["note"]
    save_rtt(tmp_path, "2027", "yes", "-40", "0")
    view = sa108_view({"summary": {}, "disposals": []}, 2027, root=tmp_path)
    assert view is not None
    assert {box["box"]: box["value"] for box in view["boxes"]}["13.7"] == "-40.00"


def test_mirror_year_boxes_and_pdf_lines(tmp_path: Path) -> None:
    # pylint: disable=import-outside-toplevel
    from test_web_koinly_reports import _mirror

    from bittytax.web.koinly_reports import apply_boxes, hmrc_lines

    save_rtt(tmp_path, "2025", "no")
    mirror = _mirror(tmp_path)
    view = {"boxes": [{"box": number, "value": "x", "note": ""} for number in BOXES]}
    apply_boxes(view, mirror)
    boxes = {box["box"]: box for box in view["boxes"]}
    assert boxes["13.7"]["note"].startswith("No Real Time Transaction return filed")
    assert boxes["45"]["value"] == "" and "Awaiting Mark's decision" in boxes["45"]["note"]
    assert boxes["53"]["value"] == ""
    lines = hmrc_lines(mirror, [])
    assert any(line.startswith("SA108 box 47: Awaiting Mark's decision") for line in lines)


BOXES = ("13.4", "13.7", "13.8", "45", "47", "53")


def test_losses_page_saves_a_real_time_transaction_entry(tmp_path: Path) -> None:
    # pylint: disable=import-outside-toplevel
    import threading

    from test_web_desk import _Browser

    from bittytax.web.box_inputs import load_rtt
    from bittytax.web.server import bind_server

    httpd = bind_server(tmp_path, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    browser = _Browser(f"http://127.0.0.1:{int(httpd.server_address[1])}")
    try:
        assert "Real Time Transaction return" in browser.get("/losses")
        browser.post_form(
            "/losses",
            {"rtt": "1", "rtt_year": "2027", "rtt_filed": "yes", "rtt_result": "12"},
        )
        assert load_rtt(tmp_path)["2027"]["result"] == "12.00"
        assert "2027: filed yes" in browser.get("/losses")
    finally:
        httpd.shutdown()
        httpd.server_close()
