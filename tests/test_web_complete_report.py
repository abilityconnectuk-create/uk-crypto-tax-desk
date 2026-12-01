# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Koinly-style complete tax report, built from existing desk figures."""

from __future__ import annotations

from datetime import date

from bittytax.web.report_files import (
    complete_lines,
    complete_report,
    formats_for,
    pdf_lines,
    render_csv,
)

_PERIOD = {
    "start": date(2025, 4, 6),
    "end": date(2026, 4, 5),
    "year": 2026,
}


def _bundle() -> dict:
    rows = [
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
            "end_as_of": "2026-04-05",
            "end": [{"asset": "ETH", "quantity": "2", "cost": "70", "fees": "2"}],
        },
        "valuation_method": "Bank of England daily rate. Sample statement only.",
    }


def test_complete_report_follows_koinly_section_order() -> None:
    bundle = _bundle()
    report = complete_report(bundle)
    headings = [
        "SA108 boxes",
        "TR3 income",
        "Capital gains disposals by asset",
        "Income by type",
        "Other gains",
        "End-of-year holdings",
        "Valuation method",
    ]
    lines = complete_lines(bundle)
    joined = "\n".join(lines)
    positions = [lines.index(name) for name in headings]
    assert positions == sorted(positions)
    assert "Unconfirmed" in joined
    assert "Kept separate from capital gains." in joined
    assert "These figures are not SA108 crypto boxes." in joined
    eth = report["disposals_by_asset"][0]
    assert eth["asset"] == "ETH"
    assert eth["rows"][0]["date"] == "2025-06-01"
    assert eth["rows"][0]["proceeds"] == "50.00"
    assert eth["rows"][0]["cost"] == "40.00"
    assert eth["rows"][0]["gain"] == "9.00"
    assert report["tr3"][0]["box"] == "17"
    assert report["tr3"][0]["amount"] == "2.00"
    assert report["tr3"][1]["box"] == "18"
    assert report["tr3"][2]["box"] == "21"
    assert "Allowance elected: no" in report["allowance_note"]
    types = [group["type"] for group in report["income_by_type"]]
    assert types
    assert report["other_gains"]
    assert report["holdings_end"][0]["asset"] == "ETH"
    assert report["holdings_end"][0]["section_104_cost"] == "72.00"
    assert report["holdings_as_of"] == "2026-04-05"
    assert report["valuation_method"] == "Bank of England daily rate. Sample statement only."
    # Beginning balances stay off this report.
    assert "beginning" not in joined.casefold()
    pdf = pdf_lines("complete", bundle)
    assert pdf[0:3]  # unconfirmed notes come first
    assert any("Unconfirmed" in line for line in pdf)
    assert any("Kept separate from capital gains." in line for line in pdf)
    assert formats_for("complete") == ("pdf", "csv")
    csv_text = render_csv("complete", bundle)
    assert "\r" not in csv_text
    assert "Unconfirmed" in csv_text
    assert "SA108" in csv_text
    assert "TR3" in csv_text
    assert "72.00" in csv_text
    assert "Bank of England daily rate" in csv_text
