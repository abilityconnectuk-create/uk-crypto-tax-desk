# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Loss harvesting is a read-only simulator. It places no orders."""

from __future__ import annotations

import threading
from datetime import date
from decimal import Decimal
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from bittytax.web.harvest import harvest_view
from bittytax.web.server import bind_server
from bittytax.web.store import Desk

_HEADER = (
    "Date,Type,Tag,Sending Wallet,Sent Amount,Sent Currency,Sent Cost Basis,"
    "Receiving Wallet,Received Amount,Received Currency,Received Cost Basis,"
    "Fee Amount,Fee Currency,Gain (GBP),Net Value (GBP),Fee Value (GBP),"
    "TxSrc,TxDest,TxHash,Description\n"
)
_ROWS = """\
2026-01-15 12:00:00,exchange,,Wallet A,1000,GBP,,Wallet A,1,BTC,,,,,1000,,,,harvest-jan,Bought
2026-03-01 12:00:00,crypto_deposit,,,,,,Wallet A,1,ETH,,,,,50,,,,harvest-eth,Deposit
2026-04-01 12:00:00,exchange,,Wallet B,200,GBP,,Wallet B,0.1,BTC,,,,,200,,,,harvest-same,Same day
2026-04-20 12:00:00,exchange,,Wallet C,300,GBP,,Wallet C,0.2,WBTC,,,,,300,,,,harvest-wrap,Wrapped
2026-05-02 12:00:00,exchange,,Wallet A,10,GBP,,Wallet A,0.01,BTC,,,,,10,,,,harvest-late,Too late
"""


def test_a_sale_matches_same_day_then_the_thirty_day_window(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.import_bytes("harvest.csv", (_HEADER + _ROWS).encode("utf-8"))
    (desk.root / "current-prices.json").write_text(
        '{"BTC": {"price": "50000", "source": "sample"}}\n',
        encoding="utf-8",
    )
    view = harvest_view(desk, date(2026, 4, 1), {"BTC": "0.15"}, date(2026, 4, 1))
    joined = " ".join(view["warnings"])
    assert "section 105" in joined
    assert "section 106A" in joined
    assert "all wallets" in joined
    assert "5 April" in joined
    assert "spouse" in joined
    assert "Section 58" in joined
    assert "section 16A" in joined
    assert "own pool" in joined
    assert "annual exempt amount" in joined
    assert "four years" in joined
    assert "Futures losses do not offset capital gains." in joined
    assert "ring-fenced" in joined
    assert "places no orders" in joined
    assert view["deadline"] == "2030-04-05"
    assert view["allowance"] == "3000"
    assert view["read_only"] is True
    btc = next(row for row in view["rows"] if row["asset"] == "BTC")
    assert btc["variant_warning"] is True
    assert Decimal(btc["balance"]) == Decimal("1.1")
    assert Decimal(btc["matched_quantity"]) == Decimal("0.15")
    assert Decimal(btc["pool_quantity"]) == Decimal(0)
    same = next(match for match in btc["matches"] if "105" in match["rule"])
    assert same["wallet"] == "Wallet B"
    assert Decimal(same["taken"]) == Decimal("0.1")
    wrapped = next(match for match in btc["matches"] if match["asset"] == "WBTC")
    assert "106A" in wrapped["rule"]
    assert wrapped["wallet"] == "Wallet C"
    assert Decimal(wrapped["taken"]) == Decimal("0.05")
    assert "crosses 5 April" in wrapped["note"]
    assert "same token" in wrapped["note"]
    dates = " ".join(match["date"] for match in btc["matches"])
    assert "2026-01-15" not in dates
    assert "2026-05-02" not in dates
    eth = next(row for row in view["rows"] if row["asset"] == "ETH")
    assert eth["price"] == "No price"
    assert eth["gain"] == "No price"
    names = sorted(path.name for path in tmp_path.rglob("*") if path.is_file())
    assert not any("order" in name.casefold() for name in names)


def test_the_harvest_page_has_no_order_form(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.import_bytes("harvest.csv", (_HEADER + _ROWS).encode("utf-8"))
    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        with urlopen(
            f"http://127.0.0.1:{port}/harvest?on=2026-04-01&amount_BTC=0.15", timeout=60
        ) as response:
            page = response.read().decode()
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
    assert 'method="get"' in page
    assert "places no orders" in page
    assert "Amount to sell" in page
    assert "Wallet B" in page
    assert "section 106A" in page
    assert "Recalculate" in page
    assert 'method="post"' not in page
