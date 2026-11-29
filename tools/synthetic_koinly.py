# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Made-up Koinly transaction history files for speed tests.

Every wallet name, hash and amount is invented. Nothing here is a real
address, key or tax return.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Sequence, Tuple

HEADER: Tuple[str, ...] = (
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
)

# Five UK tax years, 6 April 2021 through 5 April 2026.
START = datetime(2021, 4, 6, 8, 0, 0)
END = datetime(2026, 4, 5, 18, 0, 0)
ASSETS: Tuple[str, ...] = ("BTC", "ETH", "SOL", "ADA", "DOT", "ATOM", "LINK", "AVAX")
WALLETS: Tuple[str, ...] = (
    "North Exchange",
    "East Wallet",
    "West Wallet",
    "South Cold",
)
_BASE: Dict[str, Decimal] = {
    "BTC": Decimal("20000"),
    "ETH": Decimal("1500"),
    "SOL": Decimal("80"),
    "ADA": Decimal("1.2"),
    "DOT": Decimal("18"),
    "ATOM": Decimal("12"),
    "LINK": Decimal("15"),
    "AVAX": Decimal("25"),
}
_ROW = Tuple[str, ...]


def koinly_files(row_count: int = 100_000, file_count: int = 5) -> List[Tuple[str, bytes]]:
    """Return ``file_count`` CSV payloads whose rows add up to ``row_count``."""
    if row_count < file_count or file_count < 1:
        raise ValueError("Ask for at least one row in each file.")
    rows = build_rows(row_count)
    return list(chunk_files(rows, file_count))


def build_rows(row_count: int) -> List[List[str]]:
    """Deterministic Koinly rows: trades, wallet transfers, income and fees."""
    if row_count < 1:
        raise ValueError("Ask for at least one row.")
    span = int((END - START).total_seconds())
    rows: List[List[str]] = []
    cursor = 0
    while len(rows) < row_count:
        # Space by rows written, so a transfer's extra line does not end the span early.
        when = START + timedelta(seconds=(len(rows) * span) // max(row_count, 1))
        kind = cursor % 20
        if kind < 9:
            rows.append(_trade(cursor, when))
        elif kind < 15:
            rows.extend(_transfer(cursor, when))
        elif kind < 18:
            rows.append(_income(cursor, when))
        else:
            rows.append(_fee(cursor, when))
        cursor += 1
    return rows[:row_count]


def chunk_files(rows: Sequence[Sequence[str]], file_count: int) -> List[Tuple[str, bytes]]:
    """Split ``rows`` into ``file_count`` named CSV payloads."""
    total = len(rows)
    files = []
    for index in range(file_count):
        begin = index * total // file_count
        end = (index + 1) * total // file_count
        name = f"synthetic-koinly-{index + 1}.csv"
        files.append((name, render(rows[begin:end])))
    return files


def koinly_report_files(row_count: int = 100_000) -> Dict[int, Dict[str, bytes]]:
    """Capital gains, income and other gains CSVs for the tax years in ``row_count`` rows.

    The figures are made up. They are not a tax return.
    """
    return reports_for_rows(build_rows(row_count))


def reports_for_rows(rows: Sequence[Sequence[str]]) -> Dict[int, Dict[str, bytes]]:
    """Group made-up transaction rows into Koinly report exports, one year at a time."""
    grouped: Dict[int, Dict[str, List[List[str]]]] = {}
    for row in rows:
        when = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
        year = tax_year_ending(when)
        bucket = grouped.setdefault(year, {"capital_gains": [], "income": [], "other_gains": []})
        _add_report_row(bucket, row, when)
    packed: Dict[int, Dict[str, bytes]] = {}
    for year, bucket in sorted(grouped.items()):
        if not any(bucket.values()):
            continue
        packed[year] = {
            "capital_gains": _csv(
                (
                    "Date",
                    "Asset",
                    "Quantity",
                    "Cost (USD)",
                    "Proceeds (USD)",
                    "Gain (USD)",
                    "Description",
                ),
                bucket["capital_gains"],
            ),
            "income": _csv(
                ("Date", "Asset", "Tag", "Amount (USD)", "Description"),
                bucket["income"],
            ),
            "other_gains": _csv(
                ("Date", "Asset", "Type", "Gain (USD)", "Description"),
                bucket["other_gains"],
            ),
        }
    return packed


def tax_year_ending(when: datetime) -> int:
    """UK tax year number, the year in which 5 April falls."""
    if (when.month, when.day) >= (4, 6):
        return when.year + 1
    return when.year


def render(rows: Sequence[Sequence[str]]) -> bytes:
    """Encode rows as a Koinly CSV. Line endings stay as line feeds."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HEADER)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")


def _trade(index: int, when: datetime) -> List[str]:
    sold = ASSETS[index % len(ASSETS)]
    bought = ASSETS[(index + 3) % len(ASSETS)]
    wallet = WALLETS[index % len(WALLETS)]
    sent = _quantity(index, 1)
    received = _quantity(index, 2)
    fee = (sent * Decimal("0.001")).quantize(Decimal("0.00000001"))
    return _line(
        when,
        "exchange",
        "",
        wallet,
        sent,
        sold,
        wallet,
        received,
        bought,
        fee,
        sold,
        _pounds(sold, sent, when),
        _pounds(sold, fee, when),
        index,
        "sample trade",
    )


def _transfer(index: int, when: datetime) -> List[List[str]]:
    """A send and, usually, a receive in another made-up wallet."""
    asset = ASSETS[index % len(ASSETS)]
    amount = _quantity(index, 4)
    origin = WALLETS[index % len(WALLETS)]
    destination = WALLETS[(index + 1) % len(WALLETS)]
    later = when + timedelta(minutes=30)
    if index % 13 == 0:
        destination = origin
    elif index % 11 == 0:
        later = when + timedelta(hours=40)
    elif index % 7 == 0:
        later = when + timedelta(days=5)
    sent = _line(
        when,
        "crypto_withdrawal",
        "",
        origin,
        amount,
        asset,
        "",
        Decimal(0),
        "",
        Decimal(0),
        "",
        _pounds(asset, amount, when),
        "",
        index,
        "sample send",
    )
    if index % 17 == 0:
        return [sent]
    received = _line(
        later,
        "crypto_deposit",
        "",
        "",
        Decimal(0),
        "",
        destination,
        amount,
        asset,
        Decimal(0),
        "",
        _pounds(asset, amount, later),
        "",
        index + 1,
        "sample receive",
    )
    return [sent, received]


def _income(index: int, when: datetime) -> List[str]:
    asset = ASSETS[index % len(ASSETS)]
    amount = _quantity(index, 3)
    wallet = WALLETS[(index + 2) % len(WALLETS)]
    return _line(
        when,
        "crypto_deposit",
        "Reward",
        "",
        Decimal(0),
        "",
        wallet,
        amount,
        asset,
        Decimal(0),
        "",
        _pounds(asset, amount, when),
        "",
        index,
        "sample income",
    )


def _fee(index: int, when: datetime) -> List[str]:
    asset = ASSETS[index % len(ASSETS)]
    amount = _quantity(index, 5)
    wallet = WALLETS[index % len(WALLETS)]
    return _line(
        when,
        "crypto_withdrawal",
        "Cost",
        wallet,
        amount,
        asset,
        "",
        Decimal(0),
        "",
        Decimal(0),
        "",
        _pounds(asset, amount, when),
        "",
        index,
        "sample fee",
    )


def _line(  # pylint: disable=too-many-arguments
    when: datetime,
    kind: str,
    tag: str,
    send_wallet: str,
    sent: Decimal,
    sent_asset: str,
    receive_wallet: str,
    received: Decimal,
    received_asset: str,
    fee: Decimal,
    fee_asset: str,
    net: str,
    fee_value: str,
    index: int,
    note: str,
) -> List[str]:
    return [
        when.strftime("%Y-%m-%d %H:%M:%S"),
        kind,
        tag,
        send_wallet,
        _amount(sent),
        sent_asset,
        "",
        receive_wallet,
        _amount(received),
        received_asset,
        "",
        _amount(fee),
        fee_asset,
        "",
        net,
        fee_value,
        "",
        "",
        f"sample-{index:08d}",
        note,
    ]


def _quantity(index: int, scale: int) -> Decimal:
    units = Decimal(1 + ((index * scale) % 50))
    return (units / Decimal(100)).quantize(Decimal("0.00000001"))


def _amount(value: Decimal) -> str:
    if value == 0:
        return ""
    return f"{value:.8f}".rstrip("0").rstrip(".")


def _add_report_row(bucket: Dict[str, List[List[str]]], row: Sequence[str], when: datetime) -> None:
    """Turn one transaction into a report line. Fees stay out of the three exports."""
    kind = row[1]
    tag = row[2]
    day = when.date().isoformat()
    if kind == "exchange":
        asset = row[5]
        quantity = row[4]
        proceeds = row[14] or "0.00"
        gain = _gain_text(proceeds)
        bucket["capital_gains"].append(
            [day, asset, quantity, "0.00", proceeds, gain, "sample trade"]
        )
        ident = row[18].rsplit("-", 1)[-1]
        if ident.isdigit() and int(ident) % 25 == 0:
            bucket["other_gains"].append([day, asset, "futures", gain, "futures sample"])
        return
    if tag == "Reward":
        amount = row[14] or "1.00"
        bucket["income"].append([day, row[9], "staking", amount, "sample income"])


def _gain_text(proceeds: str) -> str:
    try:
        amount = Decimal(proceeds)
    except InvalidOperation:
        return "0.00"
    return f"{(amount / Decimal(5)):.2f}"


def _csv(header: Sequence[str], rows: Sequence[Sequence[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")


def _pounds(asset: str, quantity: Decimal, when: datetime) -> str:
    if not asset or quantity == 0:
        return ""
    day = (when - START).days
    swing = Decimal((day % 90) - 45) / Decimal(200)
    price = _BASE[asset] * (Decimal(1) + swing)
    return f"{(quantity * price):.2f}"
