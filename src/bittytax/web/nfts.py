# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""NFTs grouped by collection. An unknown price is shown as No price, not a guess."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Mapping, Sequence

from .position_book import (
    collection_name,
    nft_names,
    pools_as_at,
    quantity_text,
    to_decimal,
)
from .prices import latest_unit_prices
from .report_io import pence
from .spot_prices import load_current

_MISSING = "No price"


def nft_view(desk: Any) -> Dict[str, Any]:
    """Collections, and every NFT. Floor, value and gain stay blank when the price is unknown."""
    rows = list(desk.all_rows())
    names = nft_names(rows)
    pools = pools_as_at(rows, None)
    prices = _prices(desk)
    tokens = []
    for asset in sorted(names):
        slot = pools.get(asset)
        if slot is None or slot["quantity"] <= 0:
            continue
        tokens.append(_token(asset, slot["quantity"], slot["cost"], prices.get(asset, "")))
    return {
        "collections": _collections(tokens),
        "tokens": tokens,
        "banner": "AWAITING TAX REVIEW",
        "note": (
            "Each NFT keeps its own cost. A collection floor is the lowest cached unit price. "
            "Where no price is cached, the page says No price."
        ),
    }


def _token(asset: str, quantity: Decimal, cost: Decimal, price: str) -> Dict[str, str]:
    collection = collection_name(asset)
    if not price:
        return {
            "asset": asset,
            "collection": collection,
            "quantity": quantity_text(quantity),
            "count": quantity_text(quantity),
            "price": _MISSING,
            "floor": _MISSING,
            "value": _MISSING,
            "cost": pence(cost),
            "gain": _MISSING,
            "priced": "",
        }
    amount = (quantity * to_decimal(price)).quantize(Decimal("0.01"))
    return {
        "asset": asset,
        "collection": collection,
        "quantity": quantity_text(quantity),
        "count": quantity_text(quantity),
        "price": price,
        "floor": price,
        "value": f"{amount}",
        "cost": pence(cost),
        "gain": f"{(amount - cost).quantize(Decimal('0.01'))}",
        "priced": "yes",
    }


def _collections(tokens: Sequence[Mapping[str, str]]) -> List[Dict[str, str]]:
    groups: Dict[str, List[Mapping[str, str]]] = {}
    for token in tokens:
        groups.setdefault(str(token["collection"]), []).append(token)
    packed = []
    for name in sorted(groups):
        members = groups[name]
        priced = [item for item in members if item.get("priced")]
        cost = sum((to_decimal(item["cost"]) for item in members), Decimal(0))
        count = sum((to_decimal(item["quantity"]) for item in members), Decimal(0))
        if not priced:
            value = _MISSING
            floor = _MISSING
            gain = _MISSING
        else:
            floors = [to_decimal(item["price"]) for item in priced]
            worth = sum((to_decimal(item["value"]) for item in priced), Decimal(0))
            floor = f"{min(floors)}"
            value = f"{worth.quantize(Decimal('0.01'))}"
            gain = (
                f"{(worth - cost).quantize(Decimal('0.01'))}"
                if len(priced) == len(members)
                else _MISSING
            )
        packed.append(
            {
                "collection": name,
                "count": quantity_text(count),
                "floor": floor,
                "value": value,
                "cost": pence(cost),
                "gain": gain,
            }
        )
    return packed


def _prices(desk: Any) -> Dict[str, str]:
    found = dict(latest_unit_prices(desk))
    for asset, entry in load_current(desk.root).items():
        if entry.get("price"):
            found[asset] = entry["price"]
    return found
