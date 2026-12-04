# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""The tax report page: years, snapshots, tiles, chart and the checklist."""

from __future__ import annotations

import os
import re
import threading
from datetime import date, datetime
from decimal import Decimal
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Dict
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest

from bittytax.web import report_files
from bittytax.web.errors import DeskError
from bittytax.web.report_files import bundle_figures, tile_costs, tile_gifts
from bittytax.web.reports_desk import (
    filing_deadline,
    mark_done,
    month_chart,
    page_model,
    resolve_period,
    tax_years,
)
from bittytax.web.server import bind_server
from bittytax.web.store import Desk

_TODAY = date(2026, 11, 28)
_CSRF = re.compile(r'name="csrf-token" content="([^"]*)"')


def test_years_run_from_2019_20_and_the_current_year_is_ongoing() -> None:
    rows = tax_years(_TODAY)
    assert rows[0]["label"] == "2019/20"
    assert rows[0]["ongoing"] is False
    assert rows[-1]["label"] == "2026/27"
    assert rows[-1]["ongoing"] is True
    assert rows[-1]["option"] == "2026/27 (Ongoing)"
    period = resolve_period(_TODAY, "2027")
    assert period["ongoing"] is True
    assert period["start"] == date(2026, 4, 6)
    assert period["end"] == date(2027, 4, 5)
    custom = resolve_period(_TODAY, "", "custom", "2025-06-01", "2025-06-30")
    assert custom["kind"] == "custom"
    assert custom["label"] == "2025-06-01 to 2025-06-30"
    with pytest.raises(DeskError, match="2019/20"):
        resolve_period(_TODAY, "2019")


def test_mark_as_done_snapshots_the_figures(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    period = resolve_period(_TODAY, "2027")
    model = page_model(desk, period, _TODAY)
    assert model["status"] == "In progress"
    assert model["checklist"]["status"]
    assert model["deadline"] == "31 January 2028"
    assert "Unconfirmed" in model["banner"]
    assert (
        "View" not in model["transactions_href"] or "tax_quick=2027" in model["transactions_href"]
    )
    saved = mark_done(desk.root, period, model["figures"], datetime(2026, 11, 28, 19, 0, 0))
    assert saved["marked_at"] == "2026-11-28T19:00:00"
    if os.name == "posix":
        assert os.stat(tmp_path / "report-snapshots.json").st_mode & 0o777 == 0o600
    again = page_model(desk, period, _TODAY)
    assert again["status"] == "Done"
    assert again["snapshots"][0]["figures"]["capital_gains"] == "0.00"
    changed = dict(model["figures"])
    changed["capital_gains"] = "1.00"
    mark_done(desk.root, period, changed, datetime(2026, 11, 28, 20, 0, 0))
    moved = page_model(desk, period, _TODAY)
    assert moved["status"] == "In progress"


def test_tiles_keep_other_gains_apart_and_the_chart_is_monthly() -> None:
    bundle = {
        "start": date(2025, 4, 6),
        "end": date(2026, 4, 5),
        "year": 2026,
        "disposals": [
            {
                "date_iso": "2025-06-02",
                "asset": "ETH",
                "gain": "40.00",
                "cost": "10",
                "fees": "0",
                "proceeds": "50",
            },
            {
                "date_iso": "2025-08-02",
                "asset": "BTC",
                "gain": "-5.00",
                "cost": "8",
                "fees": "0",
                "proceeds": "3",
            },
        ],
        "income_rows": [],
        "rows": [
            {
                "type": "Margin-Gain",
                "date": "2025-07-01",
                "buy_value": "12",
                "note": "futures",
                "wallet": "Sample",
            },
            {
                "type": "Lost",
                "date": "2025-07-02",
                "sell_asset": "DUST",
                "sell_value": "4",
                "note": "lost tokens",
                "wallet": "Sample",
            },
        ],
        "pools": {},
        "all_rows": [],
    }
    figures = bundle_figures(bundle)
    assert figures["capital_gains"] == "35.00"
    assert figures["other_gains"] == "12.00"
    assert figures["gifts"] == "4.00"
    assert Decimal(figures["capital_gains"]) != Decimal(figures["other_gains"])
    chart = month_chart([("2025-06", Decimal("40")), ("2025-07", Decimal("-5"))])
    assert "Capital gains by month" in chart
    assert "month-bar loss" in chart
    assert filing_deadline(2026) == "31 January 2027"


def test_the_costs_tile_is_fees_only_and_cost_basis_has_its_own_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(report_files, "_income_lines", lambda bundle: [{"expenses": "1.50"}])
    monkeypatch.setattr(
        report_files,
        "futures_report",
        lambda *args, **kwargs: {"trading_fees": "3.00", "funding_fees": "2.00", "rows": []},
    )
    bundle = {
        "start": date(2025, 4, 6),
        "end": date(2026, 4, 5),
        "year": 2026,
        "disposals": [
            {
                "date_iso": "2025-06-02",
                "asset": "SAMPLE",
                "gain": "20",
                "cost": "100",
                "fees": "2.50",
            }
        ],
        "income_rows": [],
        "rows": [
            {"type": "Withdrawal", "date": "2025-06-03", "fee_value": "0.75", "wallet": "Sample"},
            {"type": "Trade", "date": "2025-06-02", "fee_value": "9.00", "wallet": "Sample"},
        ],
        "pools": {},
        "all_rows": [],
    }
    tile = tile_costs(bundle)
    assert tile == {
        "fees": "9.75",
        "disposal_fees": "2.50",
        "transfer_fees": "0.75",
        "income_futures": "6.50",
        "disposal_costs": "100.00",
    }
    assert bundle_figures(bundle)["costs"] == "109.00"


def test_the_gifts_tile_counts_outgoing_rows_and_never_gifts_received() -> None:
    def row(kind: str, value: str, **extra: str) -> Dict[str, str]:
        base = {"type": kind, "date": "2025-07-01", "wallet": "Sample"}
        base.update(extra)
        if "buy_value" not in extra:
            base.update({"sell_asset": "SAMPLE", "sell_value": value})
        return base

    bundle = {
        "start": date(2025, 4, 6),
        "end": date(2026, 4, 5),
        "year": 2026,
        "disposals": [],
        "income_rows": [],
        "rows": [
            row("Gift-Sent", "10.00"),
            row("Donation", "5.00"),
            row("Charity-Sent", "2.00"),
            row("Lost", "3.00"),
            row("Stolen", "4.00"),
            row("Gift-Sent", "0"),
            row("Gift-Received", "", buy_asset="SAMPLE", buy_value="50.00"),
            row(
                "Gift-Received",
                "",
                buy_asset="SAMPLE-LP",
                buy_value="70.00",
                note="Koinly tag: Liquidity in",
            ),
        ],
        "pools": {},
        "all_rows": [],
    }
    tile = tile_gifts(bundle)
    assert tile["total"] == "24.00"
    assert tile["count"] == 6
    assert sorted({line["kind"] for line in tile["rows"]}) == ["donation", "gift", "lost", "stolen"]
    assert all(line["asset"] == "SAMPLE" for line in tile["rows"])
    assert tile["rows"][5]["value"] == "0.00"
    assert bundle_figures(bundle)["gifts"] == "142.00"


def test_the_reports_page_checklist_and_download(tmp_path: Path) -> None:
    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = int(httpd.server_address[1])
    browser = _Client(f"http://127.0.0.1:{port}")
    try:
        page = browser.get("/reports?tax_year=2027")
        browser.post(
            "/reports/done",
            {"tax_year": "2027", "period": "tax", "start": "2026-04-06", "end": "2027-04-05"},
        )
        done = browser.get("/reports?tax_year=2027")
        downloaded = browser.get_bytes("/reports/files/capital-gains.csv?tax_year=2026")
        complete_page = browser.get("/reports/complete?tax_year=2026")
        complete_csv = browser.get_bytes("/reports/files/complete.csv?tax_year=2026")
        ledgers = browser.get("/reports/ledgers?tax_year=2026")
        home = browser.get("/?tax_year=2026")
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
    assert "Complete Tax Report" in page
    assert "SA108 boxes" in complete_page
    assert "TR3 income" in complete_page
    assert "Capital gains disposals by asset" in complete_page
    assert "Income by type" in complete_page
    assert "Other gains" in complete_page
    assert "Kept separate from capital gains." in complete_page
    assert "End-of-year holdings" in complete_page
    assert "Valuation method" in complete_page
    assert "Unconfirmed" in complete_page
    assert b"\r" not in complete_csv
    assert b"Unconfirmed" in complete_csv
    assert b"SA108" in complete_csv
    assert "2026-27 tax year (Ongoing)" in page
    assert page.count("<h1") == 1
    assert '<p class="ty-banner-unconfirmed" title="Unconfirmed' in page
    assert 'class="ty-year-menu"' in page
    assert 'href="/reports?tax_year=2026"' in page
    assert 'class="year-chip"' not in page
    assert 'class="year-chip"' in home
    assert 'aria-label="Tax year 2025/26"' in home
    assert 'href="/?tax_year=2025"' in home
    assert "Mark as done" in page
    assert "Ready to file" in page
    assert "Capital gains" in page
    assert "Other gains" in page
    assert "Costs &amp; expenses" in page
    assert "Gifts, donations &amp; lost assets" in page
    assert "View transactions" in page
    assert "Previous reports" in page
    assert "31 Jan 2028" in page
    assert "Allowable cost of disposals (s104 / matched)" in page
    assert "Fees and allowable expenses only" in page
    assert "Network fees on transfers (disposal of fee token)" in page
    assert "Already counted in gains as a small disposal; shown here for comparison" in page
    assert "Gifts received are acquisitions and are not counted." in page
    assert 'href="#ty-gift-rows"' in page
    assert "No gifts sent, donations or lost or stolen assets in this period." in page
    assert "2026-27 tax year" in page
    assert "Your figures" in page
    assert "Checklist" in page
    assert "More pages" in page
    assert "Desk settings" in page
    assert "Unconfirmed" in page
    assert "Done" in done
    assert b"\r" not in downloaded
    assert b"Unconfirmed" in downloaded
    assert b"same-day" in downloaded
    assert "ACCOUNTANT" in ledgers
    assert "whole section 104 pool" in ledgers
    assert "not elected" in ledgers


class _Client:
    """Sends the session cookie and the form token."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.cookie = ""
        self.csrf = ""

    def get(self, path: str) -> str:
        return self._open(Request(self.base + path)).decode("utf-8")

    def get_bytes(self, path: str) -> bytes:
        return self._open(Request(self.base + path))

    def post(self, path: str, fields: Dict[str, str]) -> str:
        payload = dict(fields)
        payload["csrf"] = self.csrf
        body = urlencode(payload).encode("utf-8")
        request = Request(self.base + path, data=body, method="POST")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        return self._open(request).decode("utf-8")

    def _open(self, request: Request) -> bytes:
        if self.cookie:
            request.add_header("Cookie", self.cookie)
        with urlopen(request, timeout=120) as response:
            raw = response.headers.get("Set-Cookie")
            if raw:
                self.cookie = raw.split(";", 1)[0]
            body = response.read()
        if not self.csrf:
            found = _CSRF.search(body.decode("utf-8", errors="replace"))
            if found:
                self.csrf = found.group(1)
        return body
