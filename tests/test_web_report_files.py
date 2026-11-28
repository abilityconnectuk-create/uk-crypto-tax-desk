# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Each downloadable report. Sample figures only."""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

from openpyxl import load_workbook

from bittytax.web.report_files import build_table, pdf_lines, render_csv, render_download

_PERIOD = {
    "start": date(2025, 4, 6),
    "end": date(2026, 4, 5),
    "year": 2026,
}


def _bundle() -> dict:
    rows = [
        {
            "type": "Buy",
            "date": "2025-05-01",
            "buy_asset": "ETH",
            "buy_quantity": "2",
            "buy_value": "80",
            "sell_asset": "",
            "wallet": "Sample wallet",
            "note": "",
            "tag": "",
        },
        {
            "type": "Sell",
            "date": "2025-06-01",
            "sell_asset": "ETH",
            "sell_quantity": "1",
            "sell_value": "50",
            "buy_asset": "",
            "wallet": "Sample wallet",
            "fee_value": "1",
            "note": "",
            "tag": "",
        },
        {
            "type": "Margin-Gain",
            "date": "2025-07-01",
            "buy_value": "15",
            "note": "futures",
            "wallet": "Sample wallet",
        },
        {
            "type": "Gift",
            "date": "2025-08-01",
            "sell_asset": "ETH",
            "sell_quantity": "0.1",
            "sell_value": "6",
            "note": "gift to a friend",
            "wallet": "Sample wallet",
        },
        {
            "type": "Lost",
            "date": "2025-08-02",
            "sell_asset": "DUST",
            "sell_value": "3",
            "note": "lost tokens",
            "wallet": "Sample wallet",
        },
        {
            "type": "Staking",
            "date": "2025-09-01",
            "buy_asset": "ETH",
            "buy_value": "2",
            "note": "staking reward",
            "tag": "staking",
            "wallet": "Sample wallet",
        },
    ]
    return {
        **_PERIOD,
        "rows": rows,
        "all_rows": rows,
        "disposals": [
            {
                "date_iso": "2025-06-01",
                "date": "2025-06-01",
                "asset": "ETH",
                "quantity": "1",
                "proceeds": "50",
                "cost": "40",
                "fees": "1",
                "gain": "9",
                "disposal_type": "Same day",
                "matching_rule": "same day",
            },
            {
                "date_iso": "2025-06-20",
                "asset": "BTC",
                "quantity": "1",
                "proceeds": "20",
                "cost": "18",
                "fees": "0",
                "gain": "2",
                "disposal_type": "Bed and breakfast",
                "matching_rule": "next 30 days",
            },
            {
                "date_iso": "2025-11-01",
                "asset": "SOL",
                "quantity": "3",
                "proceeds": "30",
                "cost": "12",
                "fees": "0",
                "gain": "18",
                "disposal_type": "Section 104",
                "matching_rule": "section 104 pool",
            },
        ],
        "income_rows": [
            {
                "date": "2025-09-01",
                "asset": "ETH",
                "income_type": "staking",
                "amount": "2.00",
                "fees": "0",
                "note": "staking reward",
                "tag": "staking",
            }
        ],
        "pools": {
            "start_as_of": "2025-04-05",
            "end_as_of": "2026-04-05",
            "start": [{"asset": "ETH", "quantity": "1", "cost": "40", "fees": "1"}],
            "end": [{"asset": "ETH", "quantity": "2", "cost": "70", "fees": "2"}],
        },
    }


def test_capital_gains_names_the_matching_rule_and_the_sa108_boxes() -> None:
    text = render_csv("capital-gains", _bundle())
    assert "\r" not in text
    assert "Unconfirmed" in text
    assert "same-day" in text
    assert "30-day" in text
    assert "s104" in text
    assert "13.1" in text
    assert "13.4" in text
    assert "futures" not in text.casefold()
    assert "DUST" not in text


def test_income_other_gains_gifts_and_holdings() -> None:
    income = render_csv("income", _bundle())
    assert "staking" in income
    assert "17" in income
    assert "21" in income
    assert "Allowance elected: no" in income
    other = render_csv("other-gains", _bundle())
    assert "futures" in other
    assert "Kept separate from capital gains." in other
    assert ",no," in other
    gifts = render_csv("gifts", _bundle())
    assert "lost" in gifts
    assert "not a disposal" in gifts
    lost = [line for line in gifts.splitlines() if "DUST" in line][0]
    assert ",no," in lost or lost.endswith("no,Lost and stolen tokens are not a disposal.")
    assert "gift" in gifts
    holdings = render_csv("holdings", _bundle())
    assert "beginning" in holdings
    assert "end" in holdings
    assert "71.00" in holdings or "72.00" in holdings
    assert "section 104" in holdings.casefold() or "Section 104" in holdings


def test_optional_reports_and_the_enquiry_record(tmp_path: Path) -> None:
    bundle = _bundle()
    for slug in ("expenses", "highest-balance", "buy-sell", "ledger-balance"):
        text = render_csv(slug, bundle)
        assert "Unconfirmed" in text
        assert text.splitlines()[1]
    expenses = render_csv("expenses", bundle)
    assert "1" in expenses
    trades = render_csv("buy-sell", bundle)
    assert "buy" in trades
    assert "sell" in trades
    body = render_download("transactions", "csv", bundle, tmp_path)
    assert b"\r" not in body
    saved = (tmp_path / "enquiry-record" / "2026-transactions.csv").read_bytes()
    assert saved == body
    sheet = render_download("capital-gains", "xlsx", bundle)
    book = load_workbook(io.BytesIO(sheet))
    assert book.active["A1"].value == "note"
    assert "Unconfirmed" in str(book.active["B1"].value)
    pdf = render_download("hmrc-summary", "pdf", bundle)
    assert pdf.startswith(b"%PDF")
    wallets = render_download("wallet-balances", "pdf", bundle)
    assert wallets.startswith(b"%PDF")
    complete = pdf_lines("complete", bundle)
    assert any("Unconfirmed" in line for line in complete)
    assert any("Kept separate from capital gains." in line for line in complete)
    table = build_table("holdings", bundle)
    costs = [row[-1] for row in table["rows"] if row[0] == "end"]
    assert costs == ["72.00"]
