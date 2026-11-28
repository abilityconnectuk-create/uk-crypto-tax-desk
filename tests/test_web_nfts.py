# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""NFTs are grouped by collection. An unknown price stays No price."""

from __future__ import annotations

import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from bittytax.web.nfts import nft_view
from bittytax.web.server import bind_server
from bittytax.web.store import Desk

_HEADER = (
    "Date,Type,Tag,Sending Wallet,Sent Amount,Sent Currency,Sent Cost Basis,"
    "Receiving Wallet,Received Amount,Received Currency,Received Cost Basis,"
    "Fee Amount,Fee Currency,Gain (GBP),Net Value (GBP),Fee Value (GBP),"
    "TxSrc,TxDest,TxHash,Description\n"
)
_ROWS = """\
2025-06-01 12:00:00,crypto_deposit,,,,,,Wallet A,1,SampleCats #1,,,,,100,,,,nft-1,SampleCats NFT
2025-06-02 12:00:00,crypto_deposit,,,,,,Wallet A,1,SampleCats #2,,,,,80,,,,nft-2,SampleCats NFT
2025-06-03 12:00:00,crypto_deposit,,,,,,Wallet A,1,OtherArt #9,,,,,40,,,,nft-3,Another NFT
"""


def test_collections_and_the_all_list(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.import_bytes("nfts.csv", (_HEADER + _ROWS).encode("utf-8"))
    names = {str(row.get("buy_asset") or "") for row in desk.all_rows()}
    first = next(name for name in names if "SampleCats #1" in name)
    second = next(name for name in names if "SampleCats #2" in name)
    (desk.root / "current-prices.json").write_text(
        json.dumps(
            {first: {"price": "5", "source": "sample"}, second: {"price": "9", "source": "sample"}}
        )
        + "\n",
        encoding="utf-8",
    )
    view = nft_view(desk)
    cats = next(row for row in view["collections"] if row["collection"] == "SampleCats")
    assert cats["count"] == "2"
    assert cats["floor"] == "5"
    assert cats["value"] == "14.00"
    assert cats["cost"] == "180.00"
    assert cats["gain"] == "-166.00"
    other = next(row for row in view["collections"] if row["collection"] == "OtherArt")
    assert other["floor"] == "No price"
    assert other["value"] == "No price"
    assert other["gain"] == "No price"
    assert other["cost"] == "40.00"
    listed = next(row for row in view["tokens"] if "OtherArt" in row["asset"])
    assert listed["price"] == "No price"
    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        with urlopen(f"http://127.0.0.1:{port}/nfts", timeout=60) as response:
            page = response.read().decode()
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
    assert "All NFTs" in page
    assert "No price" in page
    assert "SampleCats" in page
    assert "Floor price" in page
