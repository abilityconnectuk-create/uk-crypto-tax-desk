# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Section 104 quantities replayed from the transactions.

Same-day and 30-day matching are not applied here. Those rules look at
acquisitions the pool replay cannot see, and the harvesting page lists them.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set

from ..config import config
from .report_io import pence

_PENCE = Decimal("0.01")
_PREFIXES = ("BRIDGED", "AXL", "W")
_NFT = re.compile(r"\bnfts?\b", re.IGNORECASE)


def fiat_codes() -> Set[str]:
    """Local currency and the calculator's fiat list."""
    found = {str(item).upper() for item in config.fiat_list}
    found.add(str(config.ccy or "GBP").upper())
    found.add("GBP")
    return found


def is_nft(asset: str, note: str = "") -> bool:
    """True for a token id, a name containing NFT, or a note that says NFT."""
    if "#" in asset or "nft" in asset.casefold():
        return True
    return _NFT.search(note) is not None


def nft_names(rows: Sequence[Mapping[str, Any]]) -> Set[str]:
    """Assets that appear on an NFT row."""
    found = set()
    for row in rows:
        note = str(row.get("note") or "")
        for key in ("buy_asset", "sell_asset"):
            asset = str(row.get(key) or "")
            if asset and is_nft(asset, note):
                found.add(asset)
    return found


def collection_name(asset: str) -> str:
    """The text before a token number. ``SampleCats #1`` is ``SampleCats``."""
    text = asset.strip()
    if "#" in text:
        head = text.split("#", 1)[0].strip()
        return head or text
    return text


def stem(asset: str) -> str:
    """Strip one unclear wrap or bridge prefix. ``WBTC`` and ``BTC`` share ``BTC``."""
    name = "".join(char for char in asset.upper() if char.isalnum())
    for prefix in _PREFIXES:
        if name.startswith(prefix) and len(name) - len(prefix) >= 2:
            return name[len(prefix) :]
    return name


def variants(asset: str, names: Sequence[str]) -> List[str]:
    """Other tokens that look like wraps or bridges of ``asset``. The pools stay separate."""
    mine = stem(asset)
    found = []
    for other in names:
        if other == asset:
            continue
        if stem(other) == mine or stem(other) == asset.upper() or mine == other.upper():
            found.append(other)
    return found


def pools_as_at(
    rows: Sequence[Mapping[str, Any]], day: Optional[date]
) -> Dict[str, Dict[str, Decimal]]:
    """Quantity and allowable cost per asset, for every wallet, up to ``day``.

    ``day`` ``None`` uses every row. A transfer of the same asset does not change the pool.
    A disposal removes the average cost. The result drops empty pools.
    """
    fiat = fiat_codes()
    state: Dict[str, Dict[str, Decimal]] = {}
    ordered = sorted(
        rows, key=lambda row: (str(row.get("timestamp") or ""), str(row.get("id") or ""))
    )
    for row in ordered:
        when = _day(row)
        if day is not None and (when is None or when > day):
            continue
        _apply(state, row, fiat)
    kept = {}
    for asset, slot in state.items():
        if asset.upper() in fiat or slot["quantity"] <= 0:
            continue
        kept[asset] = {"quantity": slot["quantity"], "cost": slot["cost"]}
    return kept


def holding_row(asset: str, quantity: Decimal, cost: Decimal, price: str) -> Dict[str, str]:
    """One holdings line. An unknown price leaves the value blank."""
    value = ""
    gain = ""
    if price:
        amount = (quantity * to_decimal(price)).quantize(_PENCE)
        value = f"{amount}"
        gain = f"{(amount - cost).quantize(_PENCE)}"
    return {
        "asset": asset,
        "quantity": quantity_text(quantity),
        "cost": pence(cost),
        "price": price,
        "value": value,
        "unrealised": gain,
        "bar": "0",
        "day_pct": "",
        "day_label": "No price",
        "day_way": "flat",
        "week_pct": "",
        "week_label": "No price",
        "week_way": "flat",
    }


def apply_market(
    rows: Sequence[Mapping[str, Any]], spot: Mapping[str, Mapping[str, str]]
) -> List[Dict[str, str]]:
    """Overlay a cached current price. Rows with no current price keep the value they had."""
    priced = []
    for row in rows:
        item = {str(key): "" if value is None else str(value) for key, value in row.items()}
        quote = spot.get(item.get("asset", "")) or {}
        if quote.get("price"):
            quantity = to_decimal(item.get("quantity"))
            cost = to_decimal(item.get("cost"))
            amount = (quantity * to_decimal(quote["price"])).quantize(_PENCE)
            item["price"] = str(quote["price"])
            item["value"] = f"{amount}"
            item["unrealised"] = f"{(amount - cost).quantize(_PENCE)}"
        day = _percent(str(quote.get("price") or ""), str(quote.get("price_24h") or ""))
        week = _percent(str(quote.get("price") or ""), str(quote.get("price_7d") or ""))
        item.update(_move("day", day))
        item.update(_move("week", week))
        priced.append(item)
    return priced


def top_movers(
    rows: Sequence[Mapping[str, str]], limit: int = 5
) -> Dict[str, List[Dict[str, str]]]:
    """The largest 24 hour and 7 day moves, by the absolute percent."""
    return {"day": _top(rows, "day", limit), "week": _top(rows, "week", limit)}


def list_assets(rows: Sequence[Mapping[str, Any]]) -> List[str]:
    """Crypto assets named on the rows. Fiat is left out."""
    fiat = fiat_codes()
    found: List[str] = []
    for row in rows:
        for key in ("buy_asset", "sell_asset", "fee_asset"):
            asset = str(row.get(key) or "").strip()
            if asset and asset.upper() not in fiat and asset not in found:
                found.append(asset)
    return found


def _top(rows: Sequence[Mapping[str, str]], field: str, limit: int) -> List[Dict[str, str]]:
    chosen = [row for row in rows if str(row.get(f"{field}_pct") or "")]
    chosen.sort(key=lambda row: abs(to_decimal(row.get(f"{field}_pct"))), reverse=True)
    packed = []
    for row in chosen[:limit]:
        packed.append(
            {
                "asset": str(row.get("asset") or ""),
                "percent": str(row.get(f"{field}_label") or ""),
                "way": str(row.get(f"{field}_way") or "flat"),
            }
        )
    return packed


def _move(field: str, percent: str) -> Dict[str, str]:
    if not percent:
        return {f"{field}_pct": "", f"{field}_label": "No price", f"{field}_way": "flat"}
    amount = to_decimal(percent)
    if amount > 0:
        way = "up"
        label = f"+{percent}%"
    elif amount < 0:
        way = "down"
        label = f"{percent}%"
    else:
        way = "flat"
        label = f"{percent}%"
    return {f"{field}_pct": percent, f"{field}_label": label, f"{field}_way": way}


def _apply(state: Dict[str, Dict[str, Decimal]], row: Mapping[str, Any], fiat: Set[str]) -> None:
    buy = str(row.get("buy_asset") or "")
    sell = str(row.get("sell_asset") or "")
    if buy and sell and buy.upper() == sell.upper():
        return
    if buy and buy.upper() not in fiat:
        slot = state.setdefault(buy, {"quantity": Decimal(0), "cost": Decimal(0)})
        slot["quantity"] += to_decimal(row.get("buy_quantity"))
        slot["cost"] += to_decimal(row.get("buy_value")) + to_decimal(row.get("fee_value"))
    if sell and sell.upper() not in fiat:
        _remove(state, sell, to_decimal(row.get("sell_quantity")))


def _remove(state: Dict[str, Dict[str, Decimal]], asset: str, quantity: Decimal) -> None:
    slot = state.setdefault(asset, {"quantity": Decimal(0), "cost": Decimal(0)})
    if slot["quantity"] > 0 and quantity > 0:
        removed = slot["cost"] * min(quantity, slot["quantity"]) / slot["quantity"]
        slot["cost"] -= removed
    slot["quantity"] -= quantity
    if slot["quantity"] <= 0:
        slot["quantity"] = Decimal(0)
        slot["cost"] = Decimal(0)


def _percent(now: str, then: str) -> str:
    if not now or not then:
        return ""
    old = to_decimal(then)
    if old == 0:
        return ""
    change = (to_decimal(now) - old) / old * Decimal(100)
    return f"{change.quantize(Decimal('0.1'))}"


def _day(row: Mapping[str, Any]) -> Optional[date]:
    text = str(row.get("date") or row.get("timestamp") or "")[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def quantity_text(value: Decimal) -> str:
    text = f"{value.normalize()}"
    if "e" in text.casefold():
        return f"{value}"
    return text


def to_decimal(value: object) -> Decimal:
    text = str(value or "").strip().replace(",", "").replace("£", "")
    if not text:
        return Decimal(0)
    try:
        return Decimal(text)
    except InvalidOperation:
        return Decimal(0)


def as_date(value: str) -> Optional[date]:
    """A calendar day, or ``None`` when the text is not one."""
    if len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
