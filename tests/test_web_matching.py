# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Own-wallet pairs use the calculator's withdrawal and deposit types."""

from __future__ import annotations

import csv
import io
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from bittytax.web.matching import (
    decide,
    match_view,
    needs_tag,
    out_and_back_pairs,
    propose,
    save_settings,
)
from bittytax.web.server import bind_server
from bittytax.web.store import Desk

_HEADER = [
    "Date",
    "Type",
    "Tag",
    "Sending Wallet",
    "Sent Amount",
    "Sent Currency",
    "Sent Cost Basis",
    "Receiving Wallet",
    "Received Amount",
    "Received Currency",
    "Received Cost Basis",
    "Fee Amount",
    "Fee Currency",
    "Gain (GBP)",
    "Net Value (GBP)",
    "Fee Value (GBP)",
    "TxSrc",
    "TxDest",
    "TxHash",
    "Description",
]


def _csv(rows: list) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(_HEADER)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")


def _line(
    when: str,
    kind: str,
    tag: str,
    wallet: str,
    amount: str,
    asset: str,
    value: str,
    note: str,
    side: str,
    tx_hash: str = "",
) -> list:
    sent = ["", "", ""]
    received = ["", "", ""]
    if side == "out":
        sent = [wallet, amount, asset]
    else:
        received = [wallet, amount, asset]
    return [
        when,
        kind,
        tag,
        sent[0],
        sent[1],
        sent[2],
        "",
        received[0],
        received[1],
        received[2],
        "",
        "",
        "",
        "",
        value,
        "",
        "",
        "",
        tx_hash,
        note,
    ]


def test_high_confidence_pairs_become_transfers_and_can_be_unmatched(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    payload = _csv(
        [
            _line(
                "2025-07-01 10:00:00",
                "crypto_withdrawal",
                "Gift",
                "Wallet Alpha",
                "1",
                "ETH",
                "2000",
                "sample-out",
                "out",
            ),
            _line(
                "2025-07-01 11:00:00",
                "crypto_deposit",
                "",
                "Wallet Beta",
                "1",
                "ETH",
                "2000",
                "sample-in",
                "in",
            ),
            _line(
                "2025-08-01 10:00:00",
                "crypto_withdrawal",
                "Gift",
                "Wallet Alpha",
                "2",
                "ETH",
                "3000",
                "sample-late-out",
                "out",
            ),
            _line(
                "2025-08-02 22:00:00",
                "crypto_deposit",
                "",
                "Wallet Beta",
                "2",
                "ETH",
                "3000",
                "sample-late-in",
                "in",
            ),
        ]
    )
    desk.import_bytes("pairs.csv", payload)
    view = match_view(desk)
    assert len(view["matched"]) == 1
    assert view["suggested"]
    assert view["suggested"][0]["score"] < view["settings"]["auto_score"]
    matched = view["matched"][0]
    out_row = desk.transaction(matched["out_id"])
    in_row = desk.transaction(matched["in_id"])
    assert out_row["type"] == "Withdrawal"
    assert in_row["type"] == "Deposit"
    assert out_row["tag"] == "own_wallet_transfer"
    before = desk.report(2026)["summary"]["disposals"]
    decide(desk, matched["out_id"], matched["in_id"], "unmatch", "sam")
    restored = desk.transaction(matched["out_id"])
    assert restored["type"] == "Gift-Sent"
    after = desk.report(2026)["summary"]["disposals"]
    assert int(after) == int(before) + 1
    log = (desk.root / "events.jsonl").read_text(encoding="utf-8")
    assert "match-auto" in log
    assert "match-unmatch" in log


def test_fee_tolerance_and_same_wallet_are_respected(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    save_settings(desk.root, {"window_hours": "48", "fee_percent": "2", "auto_score": "80"})
    payload = _csv(
        [
            _line(
                "2025-07-03 10:00:00",
                "crypto_withdrawal",
                "",
                "Wallet Alpha",
                "1",
                "BTC",
                "1000",
                "fee-out",
                "out",
            ),
            _line(
                "2025-07-03 12:00:00",
                "crypto_deposit",
                "",
                "Wallet Beta",
                "0.99",
                "BTC",
                "1000",
                "fee-in",
                "in",
            ),
            _line(
                "2025-07-04 10:00:00",
                "crypto_withdrawal",
                "",
                "Wallet Alpha",
                "5",
                "BTC",
                "5000",
                "same-out",
                "out",
            ),
            _line(
                "2025-07-04 11:00:00",
                "crypto_deposit",
                "",
                "Wallet Alpha",
                "5",
                "BTC",
                "5000",
                "same-in",
                "in",
            ),
        ]
    )
    desk.import_bytes("fees.csv", payload)
    rows = desk.all_rows()
    pairs = propose(rows, {"window_hours": 48, "fee_percent": "2", "fee_abs": "0"})
    assets = {item["asset"] for item in pairs}
    assert "BTC" in assets
    assert all(item["out_wallet"] != item["in_wallet"] for item in pairs)


def test_accept_and_reject_are_on_the_page(tmp_path: Path) -> None:
    httpd: ThreadingHTTPServer = bind_server(tmp_path, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = int(httpd.server_address[1])
    try:
        with urlopen(f"http://127.0.0.1:{port}/matches", timeout=30) as response:
            page = response.read().decode("utf-8")
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
    assert "Suggested matches" in page
    assert "Accept" in page
    assert "Reject" in page
    assert "Unmatch" in page
    assert "not a new tax rule" in page


_HASH_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
_HASH_B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


def test_matching_hash_raises_the_score_and_a_mismatch_is_refused(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    payload = _csv(
        [
            _line(
                "2025-07-01 10:00:00",
                "crypto_withdrawal",
                "",
                "Wallet Alpha",
                "1",
                "ETH",
                "100",
                "sample out",
                "out",
                _HASH_A,
            ),
            _line(
                "2025-07-01 10:05:00",
                "crypto_deposit",
                "",
                "Wallet Beta",
                "1",
                "ETH",
                "100",
                "sample in",
                "in",
                _HASH_A,
            ),
        ]
    )
    desk.import_bytes("pairs.csv", payload)
    matched = propose(
        desk.all_rows(),
        {
            "window_hours": 48,
            "fee_percent": "2",
            "fee_abs": "0",
            "auto_score": 80,
            "suggest_score": 50,
        },
    )
    assert len(matched) == 1
    assert matched[0]["score"] >= 80
    assert "same transaction hash" in matched[0]["reason"]

    clash = _csv(
        [
            _line(
                "2025-07-01 10:00:00",
                "crypto_withdrawal",
                "",
                "Wallet Alpha",
                "1",
                "ETH",
                "100",
                "sample out",
                "out",
                _HASH_A,
            ),
            _line(
                "2025-07-01 10:05:00",
                "crypto_deposit",
                "",
                "Wallet Beta",
                "1",
                "ETH",
                "100",
                "sample in",
                "in",
                _HASH_B,
            ),
        ]
    )
    other = Desk(tmp_path / "mismatch")
    other.import_bytes("pairs.csv", clash)
    found = propose(
        other.all_rows(),
        {
            "window_hours": 48,
            "fee_percent": "2",
            "fee_abs": "0",
            "auto_score": 80,
            "suggest_score": 50,
        },
    )
    assert not found


def test_untagged_withdrawal_is_queued_for_a_tag(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    payload = _csv(
        [
            _line(
                "2025-07-01 10:00:00",
                "crypto_withdrawal",
                "",
                "Wallet Alpha",
                "1",
                "ETH",
                "100",
                "unpaired sample",
                "out",
            )
        ]
    )
    desk.import_bytes("lone.csv", payload)
    imported = desk.all_rows()
    assert imported[0]["type"] == "_Needs-Review"
    rows = needs_tag(imported, set())
    assert rows
    assert rows[0]["asset"] == "ETH"
    assert "provisional" in rows[0]["detail"].casefold()
    untagged = needs_tag(
        [
            {
                "id": "w1",
                "type": "Withdrawal",
                "tag": "",
                "sell_asset": "ETH",
                "date": "2025-07-01",
            }
        ],
        set(),
    )
    assert len(untagged) == 1
    tagged = needs_tag(
        [
            {
                "id": "1",
                "type": "Withdrawal",
                "tag": "own_wallet_transfer",
                "sell_asset": "ETH",
                "date": "2025-07-01",
            }
        ],
        set(),
    )
    assert not tagged


def test_out_and_back_pair_is_for_review_only() -> None:
    rows = [
        {
            "id": "o1",
            "type": "Withdrawal",
            "tag": "",
            "wallet": "Sample wallet",
            "sell_asset": "TOKEN",
            "sell_quantity": "100",
            "date": "2025-02-01",
            "recipient": "Counterparty A",
        },
        {
            "id": "o2",
            "type": "Withdrawal",
            "tag": "",
            "wallet": "Sample wallet",
            "sell_asset": "TOKEN",
            "sell_quantity": "200",
            "date": "2025-02-02",
            "recipient": "Counterparty A",
        },
        {
            "id": "i1",
            "type": "Deposit",
            "tag": "Staking-Reward",
            "wallet": "Sample wallet",
            "buy_asset": "TOKEN",
            "buy_quantity": "300",
            "date": "2025-03-01",
            "sender": "Counterparty A",
        },
    ]
    original_tag = rows[2]["tag"]
    pairs = out_and_back_pairs(rows)
    assert len(pairs) == 1
    item = pairs[0]
    assert item["asset"] == "TOKEN"
    assert item["quantity"] == "300"
    assert item["review_only"] is True
    assert item["wallet"] == "Sample wallet"
    assert item["counterparty"] == "Counterparty A"
    assert "unchanged" in item["detail"].casefold()
    assert {leg["id"] for leg in item["legs"]} == {"o1", "o2", "i1"}
    assert any(leg["tag"] == "Staking-Reward" for leg in item["legs"])
    assert rows[2]["tag"] == original_tag == "Staking-Reward"
    # A late return, more than 45 days after the withdrawal, is not linked.
    late = [
        {
            "id": "o3",
            "type": "Withdrawal",
            "wallet": "Sample wallet",
            "sell_asset": "TOKEN",
            "sell_quantity": "40",
            "date": "2025-01-01",
            "recipient": "Counterparty B",
        },
        {
            "id": "i2",
            "type": "Deposit",
            "tag": "Staking-Reward",
            "wallet": "Sample wallet",
            "buy_asset": "TOKEN",
            "buy_quantity": "40",
            "date": "2025-02-20",
            "sender": "Counterparty B",
        },
    ]
    assert not out_and_back_pairs(late)
